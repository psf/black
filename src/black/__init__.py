import io
import json
import math
import os
import platform
import re
import sys
import tokenize
import traceback
from collections.abc import (
    Collection,
    Generator,
    MutableMapping,
    Sequence,
)
from contextlib import nullcontext
from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from json.decoder import JSONDecodeError
from pathlib import Path
from re import Pattern
from typing import Any, Final

import click
from click.core import ParameterSource
from mypy_extensions import mypyc_attr
from pathspec import GitIgnoreSpec
from pathspec.patterns.gitignore import GitIgnorePatternError

import black.cache as cache_module
from _black_version import version as __version__
from black.cache import Cache, FileData, get_cache_dir
from black.comments import normalize_fmt_off
from black.const import (
    DEFAULT_EXCLUDES,
    DEFAULT_INCLUDES,
    DEFAULT_LINE_LENGTH,
    STDIN_PLACEHOLDER,
)
from black.files import (
    _resolve_or_absolute,
    best_effort_relative_path,
    find_project_root,
    find_pyproject_toml,
    find_user_pyproject_toml,
    gen_python_files,
    get_gitignore,
    is_filesystem_root,
    parse_pyproject_toml,
    path_is_excluded,
    resolves_outside_root_or_cannot_stat,
    wrap_stream_for_windows,
)
from black.handle_ipynb_magics import (
    PYTHON_CELL_MAGICS,
    jupyter_dependencies_are_installed,
    mask_cell,
    put_trailing_semicolon_back,
    remove_trailing_semicolon,
    unmask_cell,
    validate_cell,
)
from black.linegen import LN, LineGenerator, transform_line
from black.lines import EmptyLineTracker, LinesBlock
from black.mode import (
    FUTURE_FLAG_TO_FEATURE,
    UNSTABLE_FEATURES,
    VERSION_TO_FEATURES,
    Feature,
)
from black.mode import Mode as Mode  # re-exported
from black.mode import Preview, TargetVersion, supports_feature
from black.nodes import STARS, is_simple_decorator_expression, syms
from black.output import color_diff, diff, dump_to_file, err, ipynb_diff, out
from black.parsing import (  # noqa F401
    ASTSafetyError,
    InvalidInput,
    SourceASTParseError,
    lib2to3_parse,
    parse_ast,
    stringify_ast,
)
from black.ranges import (
    adjusted_lines,
    convert_unchanged_lines,
    parse_line_ranges,
    sanitized_lines,
)
from black.report import Changed, NothingChanged, Report
from blib2to3 import pygram
from blib2to3.pgen2 import token
from blib2to3.pytree import Leaf, Node

COMPILED = Path(__file__).suffix in (".pyd", ".so")

# types
FileContent = str
Encoding = str
NewLine = str


class WriteBack(Enum):
    NO = 0
    YES = 1
    DIFF = 2
    CHECK = 3
    COLOR_DIFF = 4

    @classmethod
    def from_configuration(
        cls, *, check: bool, diff: bool, color: bool = False
    ) -> "WriteBack":
        if check and not diff:
            return cls.CHECK

        if diff and color:
            return cls.COLOR_DIFF

        return cls.DIFF if diff else cls.YES


# Legacy name, left for integrations.
FileMode = Mode


def read_pyproject_toml(
    ctx: click.Context, param: click.Parameter | None, value: str | None
) -> str | None:
    """Inject Black configuration from "pyproject.toml" into defaults in `ctx`.

    Returns the path to a successfully found and read configuration file, None
    otherwise.
    """
    if not value:
        value = find_pyproject_toml(
            ctx.params.get("src", ()), ctx.params.get("stdin_filename", None)
        )
        if value is None:
            return None

    try:
        config = parse_pyproject_toml(value)
    except (OSError, ValueError) as e:
        raise click.FileError(
            filename=value, hint=f"Error reading configuration file: {e}"
        ) from None

    if not config:
        return None
    spellcheck_pyproject_toml_keys(ctx, list(config), value)

    target_version = config.get("target_version")
    if target_version is not None and not isinstance(target_version, list):
        raise click.BadOptionUsage(
            "target-version", "Config key target-version must be a list"
        )

    exclude = config.get("exclude")
    if exclude is not None and not isinstance(exclude, str):
        raise click.BadOptionUsage("exclude", "Config key exclude must be a string")

    include = config.get("include")
    if include is not None and not isinstance(include, str):
        raise click.BadOptionUsage("include", "Config key include must be a string")

    extend_exclude = config.get("extend_exclude")
    if extend_exclude is not None and not isinstance(extend_exclude, str):
        raise click.BadOptionUsage(
            "extend-exclude", "Config key extend-exclude must be a string"
        )

    force_exclude = config.get("force_exclude")
    if force_exclude is not None and not isinstance(force_exclude, str):
        raise click.BadOptionUsage(
            "force-exclude", "Config key force-exclude must be a string"
        )

    line_ranges = config.get("line_ranges")
    if line_ranges is not None:
        raise click.BadOptionUsage(
            "line-ranges", "Cannot use line-ranges in the pyproject.toml file."
        )

    if config.get("code") is not None:
        raise click.BadOptionUsage(
            "code", "Cannot use code in the pyproject.toml file."
        )

    if config.get("src") is not None:
        raise click.BadOptionUsage("src", "Cannot use src in the pyproject.toml file.")

    # Sanitize the values to be Click friendly. For more information please see:
    # https://github.com/psf/black/issues/1458
    # https://github.com/pallets/click/issues/1567
    config = {
        k: str(v) if not isinstance(v, (list, dict)) else v for k, v in config.items()
    }

    default_map: dict[str, Any] = {}
    if ctx.default_map:
        default_map.update(ctx.default_map)
    default_map.update(config)

    ctx.default_map = default_map
    return value


def spellcheck_pyproject_toml_keys(
    ctx: click.Context, config_keys: list[str], config_file_path: str
) -> None:
    invalid_keys: list[str] = []
    available_config_options = {param.name for param in ctx.command.params}
    invalid_keys = [key for key in config_keys if key not in available_config_options]
    if invalid_keys:
        keys_str = ", ".join(map(repr, invalid_keys))
        out(
            f"Invalid config keys detected: {keys_str} (in {config_file_path})",
            fg="red",
        )


def target_version_option_callback(
    c: click.Context, p: click.Option | click.Parameter, v: tuple[str, ...]
) -> list[TargetVersion]:
    """Compute the target versions from a --target-version flag.

    This is its own function because mypy couldn't infer the type correctly
    when it was a lambda, causing mypyc trouble.
    """
    return [TargetVersion[val.upper()] for val in v]


def _target_versions_exceed_runtime(
    target_versions: set[TargetVersion],
) -> bool:
    """Check if ALL target versions exceed the runtime Python version.

    If any target version is at or below the runtime version, the AST
    safety check can succeed for that version's features, so the warning
    would be spurious.
    """
    if not target_versions:
        return False
    min_target_minor = min(tv.value for tv in target_versions)
    return min_target_minor > sys.version_info[1]


def _version_mismatch_message(target_versions: set[TargetVersion]) -> str:
    max_target = max(target_versions, key=lambda tv: tv.value)
    runtime = f"{sys.version_info[0]}.{sys.version_info[1]}"
    return (
        f"Python {runtime} cannot parse code formatted for"
        f" {max_target.pretty()}. To fix this: run Black with"
        f" {max_target.pretty()}, set --target-version to"
        f" py3{sys.version_info[1]}, or use --fast to skip the safety"
        " check."
    )


def enable_unstable_feature_callback(
    c: click.Context, p: click.Option | click.Parameter, v: tuple[str | None, ...]
) -> list[Preview]:
    """Compute the features from an --enable-unstable-feature flag."""
    return [Preview[val] for val in v if val]


def re_compile_maybe_verbose(regex: str) -> Pattern[str]:
    """Compile a regular expression string in `regex`.

    If it contains newlines, use verbose mode.
    """
    if "\n" in regex:
        regex = "(?x)" + regex
    compiled: Pattern[str] = re.compile(regex)
    return compiled


def validate_regex(
    ctx: click.Context,
    param: click.Parameter,
    value: str | None,
) -> Pattern[str] | None:
    try:
        return re_compile_maybe_verbose(value) if value is not None else None
    except re.error as e:
        raise click.BadParameter(f"Not a valid regular expression: {e}") from None


class LenientChoice(click.Choice):  # type: ignore[type-arg]
    """
    Silently ignores invalid parameters while passing through valid ones. Allows the
    schema to only list UNSTABLE_FEATURES, while the CLI still accepts any Feature.
    """

    def convert(
        self, value: Any, param: click.Parameter | None, ctx: click.Context | None
    ) -> Any:
        try:
            return super().convert(value, param, ctx)
        except click.BadParameter:
            return None


@click.command(
    context_settings={"help_option_names": ["-h", "--help"]},
    # While Click does set this field automatically using the docstring, mypyc
    # (annoyingly) strips 'em so we need to set it here too.
    help="The uncompromising code formatter.",
)
@click.option("-c", "--code", type=str, help="Format the code passed in as a string.")
@click.option(
    "-l",
    "--line-length",
    type=click.IntRange(min=1),
    default=DEFAULT_LINE_LENGTH,
    help="How many characters per line to allow.",
    show_default=True,
)
@click.option(
    "-t",
    "--target-version",
    type=click.Choice([v.name.lower() for v in TargetVersion]),
    callback=target_version_option_callback,
    multiple=True,
    help=(
        "Python versions that should be supported by Black's output. You should"
        " include all versions that your code supports. By default, Black will infer"
        " target versions from the project metadata in pyproject.toml. If this does"
        " not yield conclusive results, Black will use per-file auto-detection."
    ),
)
@click.option(
    "--pyi",
    is_flag=True,
    help=(
        "Format all input files like typing stubs regardless of file extension. This"
        " is useful when piping source on standard input."
    ),
)
@click.option(
    "--ipynb",
    is_flag=True,
    help=(
        "Format all input files like Jupyter Notebooks regardless of file extension."
        " This is useful when piping source on standard input."
    ),
)
@click.option(
    "--python-cell-magics",
    multiple=True,
    help=(
        "When processing Jupyter Notebooks, add the given magic to the list"
        f" of known python-magics ({', '.join(sorted(PYTHON_CELL_MAGICS))})."
        " Useful for formatting cells with custom python magics."
    ),
    default=[],
)
@click.option(
    "-x",
    "--skip-source-first-line",
    is_flag=True,
    help="Skip the first line of the source code.",
)
@click.option(
    "-S",
    "--skip-string-normalization",
    is_flag=True,
    help="Don't normalize string quotes or prefixes.",
)
@click.option(
    "-C",
    "--skip-magic-trailing-comma",
    is_flag=True,
    help="Don't use trailing commas as a reason to split lines.",
)
@click.option(
    "--preview",
    is_flag=True,
    help=(
        "Enable potentially disruptive style changes that may be added to Black's main"
        " functionality in the next major release."
    ),
)
@click.option(
    "--unstable",
    is_flag=True,
    help=(
        "Enable potentially disruptive style changes that have known bugs or are not"
        " currently expected to make it into the stable style Black's next major"
        " release. Implies --preview."
    ),
)
@click.option(
    "--enable-unstable-feature",
    type=LenientChoice([v.name for v in Preview if v in UNSTABLE_FEATURES]),
    callback=enable_unstable_feature_callback,
    multiple=True,
    help=(
        "Enable specific features included in the `--unstable` style. Requires"
        " `--preview`. No compatibility guarantees are provided on the behavior"
        " or existence of any unstable features."
    ),
)
@click.option(
    "--check",
    is_flag=True,
    help=(
        "Don't write the files back, just return the status. Return code 0 means"
        " nothing would change. Return code 1 means some files would be reformatted."
        " Return code 123 means there was an internal error."
    ),
)
@click.option(
    "--diff",
    is_flag=True,
    help=(
        "Don't write the files back, just output a diff to indicate what changes"
        " Black would've made. They are printed to stdout so capturing them is simple."
    ),
)
@click.option(
    "--color/--no-color",
    is_flag=True,
    help="Show (or do not show) colored diff. Only applies when --diff is given.",
)
@click.option(
    "--line-ranges",
    multiple=True,
    metavar="START-END",
    help=(
        "When specified, Black will try its best to only format these lines. This"
        " option can be specified multiple times, and a union of the lines will be"
        " formatted. Each range must be specified as two integers connected by a `-`:"
        " `<START>-<END>`. The `<START>` and `<END>` integer indices are 1-based and"
        " inclusive on both ends."
    ),
    default=(),
)
@click.option(
    "--fast/--safe",
    is_flag=True,
    help=(
        "By default, Black performs an AST safety check after formatting your code."
        " The --fast flag turns off this check and the --safe flag explicitly enables"
        " it. [default: --safe]"
    ),
)
@click.option(
    "--required-version",
    type=str,
    help=(
        "Require a specific version of Black to be running. This is useful for"
        " ensuring that all contributors to your project are using the same"
        " version, because different versions of Black may format code a little"
        " differently. This option can be set in a configuration file for consistent"
        " results across environments."
    ),
)
@click.option(
    "--exclude",
    type=str,
    callback=validate_regex,
    help=(
        "A regular expression that matches files and directories that should be"
        " excluded on recursive searches. An empty value means no paths are excluded."
        " Use forward slashes for directories on all platforms (Windows, too)."
        " By default, Black also ignores all paths listed in .gitignore. Changing this"
        f" value will override all default exclusions. [default: {DEFAULT_EXCLUDES}]"
    ),
    show_default=False,
)
@click.option(
    "--extend-exclude",
    type=str,
    callback=validate_regex,
    help=(
        "Like --exclude, but adds additional files and directories on top of the"
        " default values instead of overriding them."
    ),
)
@click.option(
    "--force-exclude",
    type=str,
    callback=validate_regex,
    help=(
        "Like --exclude, but files and directories matching this regex will be excluded"
        " even when they are passed explicitly as arguments. This is useful when"
        " invoking Black programmatically on changed files, such as in a pre-commit"
        " hook or editor plugin."
    ),
)
@click.option(
    "--stdin-filename",
    type=str,
    is_eager=True,
    help=(
        "The name of the file when passing it through stdin. Useful to make sure Black"
        " will respect the --force-exclude option on some editors that rely on using"
        " stdin."
    ),
)
@click.option(
    "--include",
    type=str,
    default=DEFAULT_INCLUDES,
    callback=validate_regex,
    help=(
        "A regular expression that selects files during recursive searches."
        " Black applies it after exclusions from .gitignore and command line options."
        " An empty value matches all remaining files. Use forward slashes for paths"
        " on all platforms (Windows, too)."
    ),
    show_default=True,
)
@click.option(
    "--show-files",
    is_flag=True,
    help=(
        "Don't format anything, just print the files Black would format, one per"
        " line, after applying the inclusion and exclusion rules."
    ),
)
@click.option(
    "-W",
    "--workers",
    type=click.IntRange(min=1),
    default=None,
    help=(
        "When Black formats multiple files, it may use a process pool to speed up"
        " formatting. This option controls the number of parallel workers. This can"
        " also be specified via the BLACK_NUM_WORKERS environment variable. Defaults"
        " to the number of CPUs in the system."
    ),
)
@click.option(
    "-q",
    "--quiet",
    is_flag=True,
    help=(
        "Stop emitting all non-critical output. Error messages will still be emitted"
        " (which can be silenced by 2>/dev/null)."
    ),
)
@click.option(
    "-v",
    "--verbose",
    is_flag=True,
    help=(
        "Emit messages about files that were not changed or were ignored due to"
        " exclusion patterns. If Black is using a configuration file, a message"
        " detailing which one it is using will be emitted."
    ),
)
@click.version_option(
    version=__version__,
    message=(
        f"%(prog)s, %(version)s (compiled: {'yes' if COMPILED else 'no'})\n"
        f"Python ({platform.python_implementation()}) {platform.python_version()}"
    ),
)
@click.argument(
    "src",
    nargs=-1,
    type=click.Path(
        exists=True, file_okay=True, dir_okay=True, readable=True, allow_dash=True
    ),
    is_eager=True,
    metavar="SRC ...",
)
@click.option(
    "--config",
    type=click.Path(
        exists=True,
        file_okay=True,
        dir_okay=False,
        readable=True,
        allow_dash=False,
        path_type=str,
    ),
    is_eager=True,
    callback=read_pyproject_toml,
    help="Read configuration options from a configuration file.",
)
@click.option(
    "--cache-dir",
    type=click.Path(file_okay=False, path_type=Path),
    help="Store the cache in this directory. Takes precedence over BLACK_CACHE_DIR.",
)
@click.option(
    "--no-cache",
    is_flag=True,
    help=(
        "Skip reading and writing the cache, forcing Black to reformat all"
        " included files. Overrides --cache-dir."
    ),
)
@click.option(
    "--ignore-fmt-comments",
    is_flag=True,
    help="Don't respect `# fmt: on/off/skip` comments.",
)
@click.pass_context
def main(
    ctx: click.Context,
    code: str | None,
    line_length: int,
    target_version: list[TargetVersion],
    check: bool,
    diff: bool,
    line_ranges: Sequence[str],
    color: bool,
    fast: bool,
    pyi: bool,
    ipynb: bool,
    python_cell_magics: Sequence[str],
    skip_source_first_line: bool,
    skip_string_normalization: bool,
    skip_magic_trailing_comma: bool,
    preview: bool,
    unstable: bool,
    enable_unstable_feature: list[Preview],
    quiet: bool,
    verbose: bool,
    required_version: str | None,
    include: Pattern[str],
    exclude: Pattern[str] | None,
    extend_exclude: Pattern[str] | None,
    force_exclude: Pattern[str] | None,
    stdin_filename: str | None,
    show_files: bool,
    workers: int | None,
    src: tuple[str, ...],
    config: str | None,
    cache_dir: Path | None,
    no_cache: bool,
    ignore_fmt_comments: bool,
) -> None:
    """The uncompromising code formatter."""
    ctx.ensure_object(dict)

    assert sys.version_info >= (3, 11), "Black requires Python 3.11+"
    if sys.version_info[:3] == (3, 12, 5):
        out(
            "Python 3.12.5 has a memory safety issue that can cause Black's "
            "AST safety checks to fail. "
            "Please upgrade to Python 3.12.6 or downgrade to Python 3.12.4"
        )
        ctx.exit(1)

    if src and code is not None:
        out(
            main.get_usage(ctx)
            + "\n\n'SRC' and 'code' cannot be passed simultaneously."
        )
        ctx.exit(1)
    if not src and code is None:
        out(main.get_usage(ctx) + "\n\nOne of 'SRC' or 'code' is required.")
        ctx.exit(1)
    if show_files and code is not None:
        out(main.get_usage(ctx) + "\n\n'--show-files' cannot be used with 'code'.")
        ctx.exit(1)

    # It doesn't do anything if --unstable is also passed, so just allow it.
    if enable_unstable_feature and not (preview or unstable):
        out(
            main.get_usage(ctx)
            + "\n\n'--enable-unstable-feature' requires '--preview'."
        )
        ctx.exit(1)

    root, method = (
        find_project_root(src, stdin_filename) if code is None else (None, None)
    )
    ctx.obj["root"] = root

    if code is None:
        for source in src:
            if source != "-" and is_filesystem_root(Path(source)):
                err(
                    "Warning: formatting the filesystem root can affect files "
                    "outside your project."
                )
                break

    if (
        code is None
        and root is None
        and not quiet
        and ctx.get_parameter_source("config") != ParameterSource.COMMANDLINE
    ):
        err(
            "No project root could be identified: the given sources share no"
            " common parent directory (for example, they are on different"
            " drives). Black will use its default configuration. Pass"
            " --config to select a configuration file or --quiet to silence"
            " this warning."
        )

    if verbose:
        if root:
            out(
                f"Identified `{root}` as project root containing a {method}.",
                fg="blue",
            )

        if config:
            config_source = ctx.get_parameter_source("config")
            user_level_config = str(find_user_pyproject_toml())
            if config == user_level_config:
                out(
                    "Using configuration from user-level config at "
                    f"'{user_level_config}'.",
                    fg="blue",
                )
            elif config_source in (
                ParameterSource.DEFAULT,
                ParameterSource.DEFAULT_MAP,
            ):
                out("Using configuration from project root.", fg="blue")
            else:
                out(f"Using configuration in '{config}'.", fg="blue")
            if ctx.default_map:
                for param, value in ctx.default_map.items():
                    out(f"{param}: {value}")

    error_msg = "Oh no! 💥 💔 💥"
    if (
        required_version
        and required_version != __version__
        and required_version != __version__.split(".")[0]
    ):
        err(
            f"{error_msg} The required version `{required_version}` does not match"
            f" the running version `{__version__}`!"
        )
        ctx.exit(1)
    if ipynb and pyi:
        err("Cannot pass both `pyi` and `ipynb` flags!")
        ctx.exit(1)

    write_back = WriteBack.from_configuration(check=check, diff=diff, color=color)
    if cache_dir is None:
        cache_dir = cache_module.CACHE_DIR
    else:
        if (
            not cache_dir.is_absolute()
            and ctx.get_parameter_source("cache_dir") == ParameterSource.DEFAULT_MAP
            and config is not None
        ):
            cache_dir = _resolve_or_absolute(Path(config)).parent / cache_dir
        cache_dir = get_cache_dir(cache_dir)
    if not no_cache:
        try:
            cache_dir.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            no_cache = True
            if verbose:
                out(
                    f"Unable to use cache directory `{cache_dir}`: {e}. "
                    "Disabling the cache.",
                    fg="blue",
                )
    if not no_cache:
        pygram.initialize(cache_dir)
    if target_version:
        versions = set(target_version)
    else:
        # We'll autodetect later.
        versions = set()
    mode = Mode(
        target_versions=versions,
        line_length=line_length,
        is_pyi=pyi,
        is_ipynb=ipynb,
        skip_source_first_line=skip_source_first_line,
        string_normalization=not skip_string_normalization,
        magic_trailing_comma=not skip_magic_trailing_comma,
        preview=preview,
        unstable=unstable,
        python_cell_magics=set(python_cell_magics),
        enabled_features=set(enable_unstable_feature),
        ignore_fmt_comments=ignore_fmt_comments,
    )

    if not fast and _target_versions_exceed_runtime(versions):
        err(
            f"Warning: {_version_mismatch_message(versions)} Black's safety"
            " check verifies equivalence by parsing the AST, which fails"
            " when the running Python is older than the target version.",
            fg="yellow",
        )

    lines: list[tuple[int, int]] = []
    if line_ranges:
        if ipynb:
            err("Cannot use --line-ranges with ipynb files.")
            ctx.exit(1)

        try:
            lines = parse_line_ranges(line_ranges)
        except ValueError as e:
            err(str(e))
            ctx.exit(1)

    if code is not None:
        # Run in quiet mode by default with -c; the extra output isn't useful.
        # You can still pass -v to get verbose output.
        quiet = True

    report = Report(check=check, diff=diff, quiet=quiet, verbose=verbose)

    if code is not None:
        reformat_code(
            content=code,
            fast=fast,
            write_back=write_back,
            mode=mode,
            report=report,
            lines=lines,
        )
    else:
        try:
            sources = get_sources(
                root=root,
                src=src,
                quiet=quiet,
                verbose=verbose,
                include=include,
                exclude=exclude,
                extend_exclude=extend_exclude,
                force_exclude=force_exclude,
                report=report,
                stdin_filename=stdin_filename,
            )
        except (GitIgnorePatternError, UnicodeDecodeError):
            ctx.exit(1)

        if lines and len(sources) > 1:
            err("Cannot use --line-ranges to format multiple files.")
            ctx.exit(1)

        if show_files:
            names = (
                str(path).removeprefix(STDIN_PLACEHOLDER) for path in sorted(sources)
            )
            # Like --diff, write the names in the filesystem encoding. Redirected
            # output may use one that can't represent them, like cp1252 on Windows.
            _write_to_stdout(
                "".join(f"{name}\n" for name in names),
                encoding=sys.getfilesystemencoding(),
                newline=os.linesep,
            )
            ctx.exit(0)

        if "-" in src:
            stdin_path = _stdin_path(stdin_filename)
            if stdin_path not in sources:
                if write_back is WriteBack.YES:
                    _echo_stdin_unchanged()
            elif len(sources) > 1:
                # Workers can only read files. Format stdin in the parent process.
                sources.remove(stdin_path)
                reformat_one(stdin_path, fast, write_back, mode, report)

        if not sources:
            if verbose or not quiet:
                out("No Python files are present to be formatted. Nothing to do 😴")
            if "GITHUB_OUTPUT" in os.environ:
                report.write_github_outputs(Path(os.environ["GITHUB_OUTPUT"]))
            ctx.exit(0)

        if len(sources) == 1:
            src_path = sources.pop()
            # Notebooks can also be picked by their extension (incl. through
            # --stdin-filename), not only by the --ipynb flag checked above.
            if lines and src_path.suffix == ".ipynb":
                err("Cannot use --line-ranges with ipynb files.")
                ctx.exit(1)
            reformat_one(
                src=src_path,
                fast=fast,
                write_back=write_back,
                mode=mode,
                report=report,
                lines=lines,
                no_cache=no_cache,
                cache_dir=cache_dir,
            )
        else:
            from black.concurrency import reformat_many

            reformat_many(
                sources=sources,
                fast=fast,
                write_back=write_back,
                mode=mode,
                report=report,
                workers=workers,
                no_cache=no_cache,
                cache_dir=cache_dir,
            )

    if verbose or not quiet:
        if code is None and (verbose or report.change_count or report.failure_count):
            out()
        out(error_msg if report.return_code else "All done! ✨ 🍰 ✨")
        if code is None:
            click.echo(str(report), err=True)
    if "GITHUB_OUTPUT" in os.environ:
        report.write_github_outputs(Path(os.environ["GITHUB_OUTPUT"]))
    ctx.exit(report.return_code)


def _stdin_path(stdin_filename: str | None) -> Path:
    if stdin_filename:
        return Path(f"{STDIN_PLACEHOLDER}{Path(stdin_filename)}")
    return Path("-")


def get_sources(
    *,
    root: Path | None,
    src: tuple[str, ...],
    quiet: bool,
    verbose: bool,
    include: Pattern[str],
    exclude: Pattern[str] | None,
    extend_exclude: Pattern[str] | None,
    force_exclude: Pattern[str] | None,
    report: "Report",
    stdin_filename: str | None,
) -> set[Path]:
    """Compute the set of files to be formatted."""
    sources: set[Path] = set()
    absolute_aliases: set[Path] = set()

    assert (
        root is None or root.is_absolute()
    ), f"INTERNAL ERROR: `root` must be absolute but is {root}"
    using_default_exclude = exclude is None
    exclude = re_compile_maybe_verbose(DEFAULT_EXCLUDES) if exclude is None else exclude
    gitignore: dict[Path, GitIgnoreSpec] | None = None

    for s in src:
        if s == "-" and stdin_filename:
            path = Path(stdin_filename)
            if path_is_excluded(stdin_filename, force_exclude):
                report.path_ignored(
                    path,
                    "--stdin-filename matches the --force-exclude regular expression",
                )
                continue
            is_stdin = True
        else:
            path = Path(s)
            is_stdin = False

        # When the sources share no common parent, there is no project root.
        # Fall back to a per-source root so that exclusion, symlink, and
        # gitignore handling still work for each source independently.
        if root is None:
            resolved_path = _resolve_or_absolute(path)
            src_root = resolved_path if path.is_dir() else resolved_path.parent
        else:
            src_root = root

        # Compare the logic here to the logic in `gen_python_files`.
        if is_stdin or path.is_file():
            if resolves_outside_root_or_cannot_stat(path, src_root, report):
                if verbose:
                    out(f'Skipping invalid source: "{path}"', fg="red")
                continue

            root_relative_path = best_effort_relative_path(path, src_root).as_posix()
            root_relative_path = "/" + root_relative_path

            # Hard-exclude any files that matches the `--force-exclude` regex.
            if path_is_excluded(root_relative_path, force_exclude):
                report.path_ignored(
                    path, "matches the --force-exclude regular expression"
                )
                continue

            if is_stdin:
                path = _stdin_path(stdin_filename)

            if path.suffix == ".ipynb" and not jupyter_dependencies_are_installed(
                warn=verbose or not quiet
            ):
                continue

            if verbose:
                out(f'Found input source: "{path}"', fg="blue")
            sources.add(path)
            if not is_stdin and not path.is_absolute():
                absolute_aliases.add(path.absolute())
        elif path.is_dir():
            path = src_root / best_effort_relative_path(path, src_root)
            if path != src_root:
                # Hard-exclude a directory matching the `--force-exclude` regex, as
                # `gen_python_files` does for directories it discovers.
                root_relative_path = "/" + path.relative_to(src_root).as_posix() + "/"
                if path_is_excluded(root_relative_path, force_exclude):
                    report.path_ignored(
                        path, "matches the --force-exclude regular expression"
                    )
                    continue

            if verbose:
                out(f'Found input source directory: "{path}"', fg="blue")

            if using_default_exclude:
                gitignore = {
                    src_root: get_gitignore(root),
                    path: get_gitignore(path),
                }
            sources.update(
                gen_python_files(
                    path.iterdir(),
                    src_root,
                    include,
                    exclude,
                    extend_exclude,
                    force_exclude,
                    report,
                    gitignore,
                    verbose=verbose,
                    quiet=quiet,
                )
            )
        elif s == "-":
            if verbose:
                out("Found input source stdin", fg="blue")
            sources.add(path)
        else:
            err(f"invalid path: {s}")

    # A directory listed after a relative file can add its absolute path.
    sources.difference_update(absolute_aliases)
    return sources


def reformat_code(
    content: str,
    fast: bool,
    write_back: WriteBack,
    mode: Mode,
    report: Report,
    *,
    lines: Collection[tuple[int, int]] = (),
) -> None:
    """
    Reformat and print out `content` without spawning child processes.
    Similar to `reformat_one`, but for string content.

    `fast`, `write_back`, and `mode` options are passed to
    :func:`format_file_in_place` or :func:`format_stdin_to_stdout`.
    """
    path = Path("<string>")
    try:
        changed = Changed.NO
        if format_stdin_to_stdout(
            content=content, fast=fast, write_back=write_back, mode=mode, lines=lines
        ):
            changed = Changed.YES
        report.done(path, changed)
    except Exception as exc:
        if report.verbose:
            traceback.print_exc()
        report.failed(path, exc, line_offset=int(mode.skip_source_first_line))


# diff-shades depends on being to monkeypatch this function to operate. I know it's
# not ideal, but this shouldn't cause any issues ... hopefully. ~ichard26
@mypyc_attr(patchable=True)
def reformat_one(
    src: Path,
    fast: bool,
    write_back: WriteBack,
    mode: Mode,
    report: "Report",
    *,
    lines: Collection[tuple[int, int]] = (),
    no_cache: bool = False,
    cache_dir: Path | None = None,
) -> None:
    """Reformat a single file under `src` without spawning child processes.

    `fast`, `write_back`, and `mode` options are passed to
    :func:`format_file_in_place` or :func:`format_stdin_to_stdout`.
    """
    try:
        changed = Changed.NO

        if str(src) == "-":
            is_stdin = True
        elif str(src).startswith(STDIN_PLACEHOLDER):
            is_stdin = True
            # Use the original name again in case we want to print something
            # to the user
            src = Path(str(src)[len(STDIN_PLACEHOLDER) :])
        else:
            is_stdin = False

        if is_stdin:
            if src.suffix == ".pyi":
                mode = replace(mode, is_pyi=True)
            elif src.suffix == ".ipynb":
                mode = replace(mode, is_ipynb=True)
            if format_stdin_to_stdout(
                fast=fast, write_back=write_back, mode=mode, lines=lines
            ):
                changed = Changed.YES
        else:
            if no_cache:
                cache = None
            elif cache_dir is None:
                cache = Cache.read(mode)
            else:
                cache = Cache.read(mode, cache_dir)
            if cache is not None and not cache.is_changed(src):
                changed = Changed.CACHED
            else:
                was_changed, file_data = _format_file_in_place(
                    src, fast=fast, write_back=write_back, mode=mode, lines=lines
                )
                if was_changed:
                    changed = Changed.YES
                # Formatting only some lines doesn't make the whole file formatted, and
                # the cache key doesn't include the line ranges, so don't record it.
                if cache is not None and file_data is not None and not lines:
                    cache.record(src, file_data)
                    cache.write()
        report.done(src, changed)
    except Exception as exc:
        if report.verbose:
            traceback.print_exc()
        report.failed(src, exc, line_offset=int(mode.skip_source_first_line))


def _decode_source(
    src: bytes, mode: Mode
) -> tuple[bytes, FileContent, Encoding, NewLine]:
    header = b""
    # The first line of a notebook is JSON, not source code.
    if mode.skip_source_first_line and not mode.is_ipynb:
        # Split before detecting the source encoding. Binary readline() misses bare CR.
        match = re.search(rb"\r\n|[\r\n]", src)
        end = match.end() if match else len(src)
        header, src = src[:end], src[end:]
    return header, *decode_bytes(src, mode)


def format_file_in_place(
    src: Path,
    fast: bool,
    mode: Mode,
    write_back: WriteBack = WriteBack.NO,
    lock: Any = None,  # multiprocessing.Manager().Lock() is some crazy proxy
    *,
    lines: Collection[tuple[int, int]] = (),
) -> bool:
    """Format file under `src` path. Return True if changed.

    If `write_back` is DIFF, write a diff to stdout. If it is YES, write reformatted
    code to the file.
    `mode` and `fast` options are passed to :func:`format_file_contents`.
    """
    changed, _ = _format_file_in_place(src, fast, mode, write_back, lock, lines=lines)
    return changed


def _format_file_in_place(
    src: Path,
    fast: bool,
    mode: Mode,
    write_back: WriteBack = WriteBack.NO,
    lock: Any = None,
    *,
    lines: Collection[tuple[int, int]] = (),
) -> tuple[bool, FileData | None]:
    """Implement :func:`format_file_in_place`, also returning data for the cache.

    The data describes the bytes that were read or written here, since the file on disk
    can change at any time. It is None if the file still needs formatting.
    """
    if src.suffix == ".pyi":
        mode = replace(mode, is_pyi=True)
    elif src.suffix == ".ipynb":
        mode = replace(mode, is_ipynb=True)

    # Get this before reading, so that a later edit has a different mtime.
    src_mtime = src.stat().st_mtime
    src_bytes = src.read_bytes()
    header, src_contents, encoding, newline = _decode_source(src_bytes, mode)
    try:
        dst_contents = format_file_contents(
            src_contents, fast=fast, mode=mode, lines=lines
        )
    except NothingChanged:
        return False, Cache.get_file_data(src_mtime, src_bytes)
    except JSONDecodeError:
        raise ValueError(
            f"File '{src}' cannot be parsed as valid Jupyter notebook."
        ) from None
    src_contents, dst_contents, newline = _prepend_header(
        header.decode(encoding), src_contents, dst_contents, newline
    )

    if write_back == WriteBack.YES:
        dst_bytes = dst_contents.replace("\n", newline).encode(encoding)
        with open(src, "wb") as f:
            f.write(dst_bytes)
            f.flush()
            dst_mtime = os.fstat(f.fileno()).st_mtime
        return True, Cache.get_file_data(dst_mtime, dst_bytes)

    if write_back in (WriteBack.DIFF, WriteBack.COLOR_DIFF):
        then = datetime.fromtimestamp(src_mtime, timezone.utc)
        now = datetime.now(timezone.utc)
        bom, encoding = _separate_bom(encoding)
        name = str(src)
        if (
            encoding != sys.getfilesystemencoding()
            and getattr(sys.stdout, "buffer", None) is not None
        ):
            # Pass the filename bytes through the source codec unchanged so
            # patch can find the file even if its name isn't in that encoding.
            name = os.fsencode(src).decode("ascii", errors="surrogateescape")
        src_name = f"{name}\t{then}"
        dst_name = f"{name}\t{now}"
        if mode.is_ipynb:
            diff_contents = ipynb_diff(src_contents, dst_contents, src_name, dst_name)
            # Cell line endings are independent of the surrounding JSON's newlines.
            newline = "\n"
        else:
            src_contents, dst_contents, newline = _diff_line_endings(
                bom + src_contents,
                bom + dst_contents,
                src_bytes,
                encoding,
                newline,
            )
            diff_contents = diff(src_contents, dst_contents, src_name, dst_name)

        if write_back == WriteBack.COLOR_DIFF:
            diff_contents = color_diff(diff_contents)

        with lock or nullcontext():
            _write_to_stdout(
                diff_contents,
                encoding=encoding,
                newline=newline,
                wrap_for_windows=True,
            )

    return True, None


def format_stdin_to_stdout(
    fast: bool,
    *,
    content: str | None = None,
    write_back: WriteBack = WriteBack.NO,
    mode: Mode,
    lines: Collection[tuple[int, int]] = (),
) -> bool:
    """Format file on stdin. Return True if changed.

    If content is None, it's read from sys.stdin.

    If `write_back` is YES, write reformatted code back to stdout. If it is DIFF,
    write a diff to stdout. The `mode` argument is passed to
    :func:`format_file_contents`.
    """
    then = datetime.now(timezone.utc)

    if content is None and getattr(sys.stdin, "buffer", None) is None:
        content = sys.stdin.read()

    header_str = ""
    src_bytes = None
    if content is None:
        src_bytes = sys.stdin.buffer.read()
        try:
            header, src, encoding, newline = _decode_source(src_bytes, mode)
            header_str = header.decode(encoding)
        except (SyntaxError, UnicodeError, LookupError):
            # A filter must return the input even if decoding fails before formatting.
            if write_back == WriteBack.YES:
                _echo_stdin_unchanged(src_bytes)
            raise
    else:
        src, encoding, newline = content, "utf-8", "\n"
        if mode.skip_source_first_line and not mode.is_ipynb:
            stream = io.StringIO(content, newline="")
            header_str = stream.readline()
            src = stream.read()

    dst = src
    try:
        dst = format_file_contents(src, fast=fast, mode=mode, lines=lines)
        return True

    except NothingChanged:
        return False

    finally:
        src, dst, newline = _prepend_header(header_str, src, dst, newline)
        if write_back == WriteBack.YES:
            # Make sure there's a newline after the content. `_write_to_stdout()`
            # translates "\n" into `newline` itself, so append a bare "\n" here;
            # appending `newline` would write e.g. "\r\r\n" for CRLF input.
            if dst and dst[-1] != "\n" and dst[-1] != "\r":
                dst += "\n"
            _write_to_stdout(dst, encoding=encoding, newline=newline)
        elif write_back in (WriteBack.DIFF, WriteBack.COLOR_DIFF) and src != dst:
            now = datetime.now(timezone.utc)
            src_name = f"STDIN\t{then}"
            dst_name = f"STDOUT\t{now}"
            bom, encoding = _separate_bom(encoding)
            if mode.is_ipynb:
                d = ipynb_diff(src, dst, src_name, dst_name)
                newline = "\n"
            else:
                src, dst, newline = _diff_line_endings(
                    bom + src,
                    bom + dst,
                    src_bytes,
                    encoding,
                    newline,
                )
                d = diff(src, dst, src_name, dst_name)
            if write_back == WriteBack.COLOR_DIFF:
                d = color_diff(d)
            _write_to_stdout(
                d,
                encoding=encoding,
                newline=newline,
                wrap_for_windows=write_back == WriteBack.COLOR_DIFF,
            )


def _prepend_header(
    header: str, src: str, dst: str, newline: str
) -> tuple[str, str, str]:
    """Keep the skipped line's own terminator when writing the formatted body."""
    if not header:
        return src, dst, newline
    if newline != "\n" and header.endswith(newline):
        # The writer will restore the original line ending.
        header = header[: -len(newline)] + "\n"
    elif newline == "\r\n":
        # Translate only the body so an LF shebang stays executable on Unix.
        src = src.replace("\n", newline)
        dst = dst.replace("\n", newline)
        newline = "\n"
    return header + src, header + dst, newline


def _diff_line_endings(
    src: str, dst: str, original: bytes | None, encoding: str, newline: str
) -> tuple[str, str, str]:
    """Restore CRLF in the source lines, leaving the patch itself LF-terminated."""
    # diff() treats a bare CR as a line break but needs LF to mark a complete
    # line. Keep the existing universal-newline handling for such files.
    if original is None or b"\r\n" not in original or re.search(rb"\r(?!\n)", original):
        return src, dst, newline
    # Translating the whole patch adds a CR to an unterminated final line.
    return original.decode(encoding), dst.replace("\n", newline), "\n"


def _separate_bom(encoding: str) -> tuple[str, str]:
    """Return the byte order mark that `encoding` adds and the encoding without it.

    In a diff, the mark belongs to the first line of the source. Encoding the diff as
    "utf-8-sig" would put it before the "---" header, which `git apply` rejects.
    """
    if encoding == "utf-8-sig":
        return "\ufeff", "utf-8"
    return "", encoding


def _write_to_stdout(
    content: str, *, encoding: str, newline: str, wrap_for_windows: bool = False
) -> None:
    """Write `content` to stdout with the given encoding and newline translation.

    `sys.stdout` isn't required to expose the underlying binary `buffer` (for
    example ipykernel's `OutStream` in Jupyter doesn't). In that case the stream
    only accepts text, so the newline translation that `io.TextIOWrapper` would do
    is applied here and the encoding is left to the stream itself.
    """
    buffer = getattr(sys.stdout, "buffer", None)
    if buffer is None:
        if newline != "\n":
            content = content.replace("\n", newline)
        stream = wrap_stream_for_windows(sys.stdout) if wrap_for_windows else sys.stdout
        stream.write(content)
        return

    f = io.TextIOWrapper(
        buffer,
        encoding=encoding,
        errors="surrogateescape",
        newline=newline,
        write_through=True,
    )
    wrapped = wrap_stream_for_windows(f) if wrap_for_windows else f
    wrapped.write(content)
    f.detach()


def _echo_stdin_unchanged(data: bytes | None = None) -> None:
    """Copy stdin to stdout byte for byte, using any data already read.

    Going through the text streams instead would fail on input that isn't in their
    encoding (e.g. a latin-1 file) and, on Windows, turn LF line endings into CRLF.
    """
    in_buffer = getattr(sys.stdin, "buffer", None)
    out_buffer = getattr(sys.stdout, "buffer", None)
    if in_buffer is None or out_buffer is None:
        text = (
            sys.stdin.read()
            if data is None
            else data.decode("utf-8", errors="surrogateescape")
        )
        sys.stdout.write(text)
        return

    out_buffer.write(in_buffer.read() if data is None else data)
    out_buffer.flush()


def check_stability_and_equivalence(
    src_contents: str,
    dst_contents: str,
    *,
    mode: Mode,
    lines: Collection[tuple[int, int]] = (),
    is_stable: bool = False,
) -> None:
    """Perform stability and equivalence checks.

    Raise AssertionError if source and destination contents are not
    equivalent, or if a second pass of the formatter would format the
    content differently. `is_stable` indicates that a previous formatting pass
    has already returned the destination unchanged; equivalence is still checked.
    """
    try:
        assert_equivalent(src_contents, dst_contents)
    except SourceASTParseError:
        raise
    except ASTSafetyError:
        if _target_versions_exceed_runtime(mode.target_versions):
            raise ASTSafetyError(
                "failed to verify equivalence of the formatted output:"
                f" {_version_mismatch_message(mode.target_versions)}"
            ) from None
        raise
    if not is_stable:
        assert_stable(src_contents, dst_contents, mode=mode, lines=lines)


def format_file_contents(
    src_contents: str,
    *,
    fast: bool,
    mode: Mode,
    lines: Collection[tuple[int, int]] = (),
) -> FileContent:
    """Reformat contents of a file and return new contents.

    If `fast` is False, additionally confirm equivalence and stability, reusing
    the second formatting pass's stability check when possible.
    `mode` is passed to :func:`format_str`.
    """
    is_stable = False
    if mode.is_ipynb:
        dst_contents = format_ipynb_string(src_contents, fast=fast, mode=mode)
    else:
        dst_contents, is_stable = _format_str_with_stability(
            src_contents, mode=mode, lines=lines
        )
    if src_contents == dst_contents:
        raise NothingChanged

    if not fast and not mode.is_ipynb:
        # Jupyter notebooks will already have been checked above.
        check_stability_and_equivalence(
            src_contents, dst_contents, mode=mode, lines=lines, is_stable=is_stable
        )
    return dst_contents


def format_cell(src: str, *, fast: bool, mode: Mode) -> str:
    """Format code in given cell of Jupyter notebook.

    General idea is:

      - if cell has trailing semicolon, remove it;
      - if cell has IPython magics, mask them;
      - format cell;
      - reinstate IPython magics;
      - reinstate trailing semicolon (if originally present);
      - strip trailing newlines.

    Cells with syntax errors will not be processed, as they
    could potentially be automagics or multi-line magics, which
    are currently not supported.
    """
    validate_cell(src, mode)
    try:
        src_without_trailing_semicolon, has_trailing_semicolon = (
            remove_trailing_semicolon(src)
        )
        masked_src, replacements = mask_cell(src_without_trailing_semicolon)
    except ModuleNotFoundError as exc:
        if exc.name not in {"tokenize_rt", "IPython"}:
            raise
        raise ModuleNotFoundError(
            'Missing Jupyter dependencies. Run `pip install "black[jupyter]"`.',
            name=exc.name,
        ) from None
    except (SyntaxError, tokenize.TokenError, UnicodeEncodeError):
        # A lone surrogate in the JSON source cannot be tokenized or parsed as UTF-8.
        raise NothingChanged from None
    # Format the cell like a file, which ends with a newline. Otherwise the first
    # pass always changes the cell, so formatted cells are formatted twice.
    if not masked_src.endswith("\n"):
        masked_src += "\n"
    masked_dst = format_str(masked_src, mode=mode)
    # An unchanged cell needs no checks, as in format_file_contents().
    if not fast and masked_dst != masked_src:
        check_stability_and_equivalence(masked_src, masked_dst, mode=mode)
    dst_without_trailing_semicolon = unmask_cell(masked_dst, replacements)
    try:
        dst = put_trailing_semicolon_back(
            dst_without_trailing_semicolon, has_trailing_semicolon
        )
    except tokenize.TokenError:
        # Python 3.11 sees the `;` in `!find . -exec rm {} \;` as a trailing semicolon
        raise NothingChanged from None
    dst = dst.rstrip("\r\n")
    if dst == src:
        raise NothingChanged from None
    return dst


def validate_metadata(nb: MutableMapping[str, Any]) -> None:
    """If notebook is marked as non-Python, don't format it.

    All notebook metadata fields are optional, see
    https://nbformat.readthedocs.io/en/stable/format_description.html. So
    if a notebook has empty metadata, we will try to parse it anyway.
    """
    metadata = nb.get("metadata", {})
    language = metadata.get("language_info", {}).get("name", None)
    if language is None:
        # `language_info` is only written once a kernel has run, so fall back to
        # the kernel's declared language.
        language = metadata.get("kernelspec", {}).get("language", None)
    if language is not None and language != "python":
        raise NothingChanged from None


def _dumps_notebook(nb: Any, indent: int | str = 1) -> str:
    """Serialize a notebook, preserving the exact value of JSON numbers.

    Numbers are parsed as :class:`~decimal.Decimal` (see
    :func:`format_ipynb_string`), because a binary float cannot represent
    every JSON number: ``1e1000`` would overflow to ``Infinity`` -- which is
    not valid JSON at all -- ``1e-1000`` would underflow to ``0.0``, and a
    long decimal would be rounded. Numbers that a float round-trips exactly
    keep the spelling ``json.dumps`` would have produced, so ordinary
    notebooks are written exactly as before. The layout matches
    ``json.dumps(nb, indent=indent, ensure_ascii=False)``.
    """
    unit = indent if isinstance(indent, str) else " " * indent

    def dump(value: Any, level: int) -> str:
        if isinstance(value, dict):
            if not value:
                return "{}"
            items = [
                f"{unit * (level + 1)}{json.dumps(key, ensure_ascii=False)}: "
                f"{dump(item, level + 1)}"
                for key, item in value.items()
            ]
            return "{\n" + ",\n".join(items) + "\n" + unit * level + "}"
        if isinstance(value, list):
            if not value:
                return "[]"
            items = [f"{unit * (level + 1)}{dump(item, level + 1)}" for item in value]
            return "[\n" + ",\n".join(items) + "\n" + unit * level + "]"
        if isinstance(value, Decimal):
            as_float = float(value)
            if math.isfinite(as_float) and Decimal(repr(as_float)) == value:
                return repr(as_float)
            return str(value)
        return json.dumps(value, ensure_ascii=False)

    return dump(nb, 0)


def format_ipynb_string(src_contents: str, *, fast: bool, mode: Mode) -> FileContent:
    """Format Jupyter notebook.

    Operate cell-by-cell, only on code cells, only for Python notebooks.
    If the ``.ipynb`` originally had a trailing newline, it'll be preserved.
    """
    if not src_contents:
        raise NothingChanged

    trailing_newline = src_contents[-1] == "\n"
    modified = False
    # Parse numbers as Decimal so that writing the notebook back cannot
    # overflow, underflow, or round a number outside the formatted cells.
    nb = json.loads(src_contents, parse_float=Decimal)
    try:
        validate_metadata(nb)
        code_cells = []
        for cell in nb["cells"]:
            if cell.get("cell_type") != "code":
                continue
            source = cell["source"]
            # Joining a JSON object would silently discard its values.
            if not isinstance(source, (str, list)):
                raise TypeError
            code_cells.append((cell, "".join(source)))
    except (AttributeError, KeyError, TypeError):
        # For example, version 3 notebooks keep their cells in "worksheets".
        raise ValueError("Not a valid version 4 Jupyter notebook.") from None
    for cell, src in code_cells:
        try:
            dst = format_cell(src, fast=fast, mode=mode)
        except NothingChanged:
            pass
        else:
            cell["source"] = dst.splitlines(keepends=True)
            modified = True
    if modified:
        indent_match = re.search(r"\n([ \t]+)\"", src_contents)
        indent = indent_match.group(1) if indent_match else 1
        dst_contents = _dumps_notebook(nb, indent)
        # A lone surrogate has no UTF-8 encoding, so it must stay escaped.
        dst_contents = dst_contents.encode("utf-8", "backslashreplace").decode("utf-8")
        if trailing_newline:
            dst_contents = dst_contents + "\n"
        return dst_contents
    else:
        raise NothingChanged


def format_str(
    src_contents: str, *, mode: Mode, lines: Collection[tuple[int, int]] = ()
) -> str:
    """Reformat a string and return new contents.

    `mode` determines formatting options, such as how many characters per line are
    allowed.  Example:

    >>> import black
    >>> print(black.format_str("def f(arg:str='')->None:...", mode=black.Mode()))
    def f(arg: str = "") -> None:
        ...

    A more complex example:

    >>> print(
    ...   black.format_str(
    ...     "def f(arg:str='')->None: hey",
    ...     mode=black.Mode(
    ...       target_versions={black.TargetVersion.PY36},
    ...       line_length=10,
    ...       string_normalization=False,
    ...       is_pyi=False,
    ...     ),
    ...   ),
    ... )
    def f(
        arg: str = '',
    ) -> None:
        hey

    """
    return _format_str_with_stability(src_contents, mode=mode, lines=lines)[0]


def _format_str_with_stability(
    src_contents: str, *, mode: Mode, lines: Collection[tuple[int, int]] = ()
) -> tuple[str, bool]:
    """Format code and report whether the final pass proved it stable."""
    requested_lines: Collection[tuple[int, int]] = ()
    if lines:
        lines = sanitized_lines(lines, src_contents)
        if not lines:
            return src_contents, True  # Nothing to format
        # Keep the ranges exactly as the caller asked for them. `lines` is
        # narrowed below to follow the code through the first pass, but deciding
        # whether a dropped trailing blank line was selected has to be done
        # against the original request.
        requested_lines = lines
    dst_contents = _format_str_once(src_contents, mode=mode, lines=lines)
    is_stable = src_contents == dst_contents
    # Forced second pass to work around optional trailing commas (becoming
    # forced trailing commas on pass 2) interacting differently with optional
    # parentheses.  Admittedly ugly.
    if not is_stable:
        if lines:
            lines = adjusted_lines(lines, src_contents, dst_contents)
            if not lines:
                # None of the requested lines survived the first pass, so there is
                # nothing left to format. Passing the empty `lines` to the second
                # pass would format the whole file instead.
                dst_contents = _restore_unselected_trailing_blank_lines(
                    src_contents, dst_contents, requested_lines
                )
                return dst_contents, True
        try:
            second_pass = _format_str_once(dst_contents, mode=mode, lines=lines)
        except InvalidInput as exc:
            # This pass parses Black's own output, so failing to parse it means
            # Black produced the invalid code, not the user. Reported as an
            # internal error rather than as a syntax error in the user's file,
            # keeping the parse location, which points into Black's output.
            log = dump_to_file(dst_contents)
            exc.context = (
                f"INTERNAL ERROR: {_black_info()} produced invalid code:\n"
                f"{exc.context or 'cannot parse'}"
            )
            exc.details = (
                f"{exc.details or ''}\n"
                "Please report a bug on https://github.com/psf/black/issues.  "
                f"This invalid output might be helpful: {log}"
            )
            exc.args = (
                f"{exc.context}: {exc.lineno}:{exc.column}{exc.details}",
                exc.lineno,
                exc.column,
                exc.context,
                exc.details,
            )
            raise
        is_stable = second_pass == dst_contents
        dst_contents = second_pass
    if requested_lines:
        dst_contents = _restore_unselected_trailing_blank_lines(
            src_contents, dst_contents, requested_lines
        )
    # Range adjustments and trailing blank line restoration can change the input
    # or output independently of the formatting pass, so don't reuse its evidence.
    return dst_contents, is_stable and not requested_lines


def _restore_unselected_trailing_blank_lines(
    src_contents: str,
    dst_contents: str,
    lines: Collection[tuple[int, int]],
) -> str:
    """Restore trailing whitespace-only lines outside requested line ranges."""
    src_lines = src_contents.splitlines(keepends=True)
    dst_lines = dst_contents.splitlines(keepends=True)
    if len(dst_lines) >= len(src_lines):
        return dst_contents

    suffix = src_lines[len(dst_lines) :]
    first_suffix_line = len(dst_lines) + 1
    if all(
        not line.strip()
        and not any(start <= line_number <= end for start, end in lines)
        for line_number, line in enumerate(suffix, start=first_suffix_line)
    ):
        return dst_contents + "".join(suffix)
    return dst_contents


def _format_str_once(
    src_contents: str, *, mode: Mode, lines: Collection[tuple[int, int]] = ()
) -> str:
    # Use the encoding overwrite since the src_contents may contain a different
    # magic encoding comment than utf-8
    normalized_contents, _, newline_type = decode_bytes(
        src_contents.encode("utf-8"), mode, encoding_overwrite="utf-8"
    )

    src_node = lib2to3_parse(normalized_contents, target_versions=mode.target_versions)

    dst_blocks: list[LinesBlock] = []
    if mode.target_versions:
        versions = mode.target_versions
    else:
        future_imports = get_future_imports(src_node)
        versions = detect_target_versions(src_node, future_imports=future_imports)

    line_generation_features = {
        feature
        for feature in {
            Feature.PARENTHESIZED_CONTEXT_MANAGERS,
            Feature.UNPARENTHESIZED_EXCEPT_TYPES,
            Feature.T_STRINGS,
            Feature.BARE_SET_SUBSCRIPT_WALRUSES,
        }
        if supports_feature(versions, feature)
    }
    normalize_fmt_off(src_node, mode, lines)
    if lines:
        # This should be called after normalize_fmt_off.
        convert_unchanged_lines(src_node, lines, mode)

    line_generator = LineGenerator(mode=mode, features=line_generation_features)
    elt = EmptyLineTracker(mode=mode)
    split_line_features = {
        feature
        for feature in {
            Feature.TRAILING_COMMA_IN_CALL,
            Feature.TRAILING_COMMA_IN_DEF,
        }
        if supports_feature(versions, feature)
    }
    block: LinesBlock | None = None
    for current_line in line_generator.visit(src_node):
        block = elt.maybe_empty_lines(current_line)
        dst_blocks.append(block)
        for line in transform_line(
            current_line, mode=mode, features=split_line_features
        ):
            block.content_lines.append(str(line))
    if dst_blocks:
        dst_blocks[-1].after = 0
    dst_contents = []
    for block in dst_blocks:
        dst_contents.extend(block.all_lines())
    if not dst_contents:
        if "\n" in normalized_contents:
            return newline_type
    dst = "".join(dst_contents)
    if not mode.is_ipynb:
        dst = _keep_encoding_declaration_ignored(normalized_contents, dst)
    return dst.replace("\n", newline_type)


def _declared_encoding(contents: str) -> str | None:
    """Return the encoding Python would decode `contents` with.

    Only an encoding declaration on the first two lines counts (PEP 263). Returns
    None if the declared encoding is invalid.
    """
    first_two_lines = "\n".join(contents.split("\n", 2)[:2])
    try:
        encoding, _ = tokenize.detect_encoding(
            io.BytesIO(first_two_lines.encode("utf-8")).readline
        )
    except SyntaxError:
        return None
    return encoding


def _keep_encoding_declaration_ignored(src_contents: str, dst_contents: str) -> str:
    """Retain up to two blank lines so an ignored encoding declaration stays ignored.

    Python ignores an encoding declaration below the second line. Removing the
    blank lines at the start of the file can move one onto the first two lines,
    where it takes effect and changes how the file is decoded.
    """
    src_encoding = _declared_encoding(src_contents)
    for blank_lines in range(3):
        retained = "\n" * blank_lines + dst_contents
        if _declared_encoding(retained) == src_encoding:
            return retained
    return dst_contents


def decode_bytes(
    src: bytes, mode: Mode, *, encoding_overwrite: str | None = None
) -> tuple[FileContent, Encoding, NewLine]:
    """Return a tuple of (decoded_contents, encoding, newline).

    `newline` is either CRLF, LF, or CR, but `decoded_contents` is decoded with
    universal newlines (i.e. only contains LF).

    Use the keyword only encoding_overwrite argument if the bytes are encoded
    differently to their possible encoding magic comment.
    """
    # Binary readline() would include the rest of a CR-only file in the
    # encoding declaration. Only scan the lines detect_encoding requests.
    lines = (part for line in io.BytesIO(src) for part in line.splitlines(True))
    encoding, read_lines = tokenize.detect_encoding(lines.__next__)
    if encoding_overwrite is not None:
        encoding = encoding_overwrite

    if not read_lines:
        return "", encoding, "\n"

    if read_lines[0].endswith(b"\r\n"):
        newline = "\r\n"
    elif read_lines[0].endswith(b"\r"):
        newline = "\r"
    else:
        newline = "\n"

    with io.TextIOWrapper(io.BytesIO(src), encoding) as tiow:
        return tiow.read(), encoding, newline


_POS_ONLY_PARENTS: Final = {syms.typedargslist, syms.arglist, syms.varargslist}
_BARE_WALRUS_PARENTS: Final = {syms.dictsetmaker, syms.subscript}
_TRAILING_COMMA_NODES: Final = {syms.typedargslist, syms.arglist}
_UNPACKING_FLOW_NODES: Final = {syms.return_stmt, syms.yield_expr}
_VARIADIC_GENERIC_NODES: Final = {syms.subscriptlist, syms.trailer}
_VARIADIC_STAR_NODES: Final = {syms.star_expr, syms.subscript_star}
_TYPE_PARAM_NODES: Final = {syms.type_stmt, syms.typeparams}
_TYPE_PARAM_DEFAULT_NODES: Final = {syms.typevartuple, syms.paramspec, syms.typevar}
_UNPACKING_COMP_NODES: Final = {
    syms.listmaker,
    syms.testlist_gexp,
    syms.dictsetmaker,
    syms.argument,
}
_COMP_FOR_NODES: Final = {syms.comp_for, syms.old_comp_for}
_STAR_FIRST_CHILD_NODES: Final = {
    syms.star_expr,
    syms.gexp_star,
    token.STAR,
    token.DOUBLESTAR,
}
_FEATURE_NODE_TYPES: Final = {
    token.FSTRING_START,
    token.TSTRING_START,
    token.RBRACE,
    token.NUMBER,
    token.SLASH,
    token.COLONEQUAL,
    token.LAZY,
    syms.decorator,
    syms.listmaker,
    syms.testlist_gexp,
    syms.dictsetmaker,
    syms.argument,
    syms.typedargslist,
    syms.arglist,
    syms.return_stmt,
    syms.yield_expr,
    syms.annassign,
    syms.with_stmt,
    syms.match_stmt,
    syms.subscriptlist,
    syms.trailer,
    syms.tname_star,
    syms.type_stmt,
    syms.typeparams,
    syms.typevartuple,
    syms.paramspec,
    syms.typevar,
    syms.except_clause,
}


def get_features_used(
    node: Node, *, future_imports: set[str] | None = None
) -> set[Feature]:
    """Return a set of (relatively) new Python features used in this file.

    Should check for as many features in the `Feature` enum as possible.
    """
    features: set[Feature] = set()
    if future_imports:
        features |= {
            FUTURE_FLAG_TO_FEATURE[future_import]
            for future_import in future_imports
            if future_import in FUTURE_FLAG_TO_FEATURE
        }

    stack: list[LN] = [node]

    while stack:
        n = stack.pop()
        children = n.children
        if children:
            stack.extend(children)

        n_type = n.type
        if n_type not in _FEATURE_NODE_TYPES:
            continue

        if n_type == token.FSTRING_START:
            features.add(Feature.F_STRINGS)
        elif n_type == token.TSTRING_START:
            features.add(Feature.T_STRINGS)
        elif (
            n_type == token.RBRACE
            and n.parent is not None
            and any(child.type == token.EQUAL for child in n.parent.children)
        ):
            features.add(Feature.DEBUG_F_STRINGS)

        elif n_type == token.NUMBER and isinstance(n, Leaf):
            if "_" in n.value:
                features.add(Feature.NUMERIC_UNDERSCORES)

        elif n_type == token.SLASH:
            if n.parent and n.parent.type in _POS_ONLY_PARENTS:
                features.add(Feature.POS_ONLY_ARGUMENTS)

        elif n_type == token.COLONEQUAL:
            features.add(Feature.ASSIGNMENT_EXPRESSIONS)
            if n.parent and n.parent.type in _BARE_WALRUS_PARENTS:
                features.add(Feature.BARE_SET_SUBSCRIPT_WALRUSES)

        elif n_type == token.LAZY:
            features.add(Feature.LAZY_IMPORTS)

        elif n_type == syms.decorator:
            if len(children) > 1 and not is_simple_decorator_expression(children[1]):
                features.add(Feature.RELAXED_DECORATORS)

        elif is_unpacking_comprehension(n):
            features.add(Feature.UNPACKING_IN_COMPREHENSIONS)

        elif (
            n_type in _TRAILING_COMMA_NODES
            and children
            and children[-1].type == token.COMMA
        ):
            if n_type == syms.typedargslist:
                feature = Feature.TRAILING_COMMA_IN_DEF
            else:
                feature = Feature.TRAILING_COMMA_IN_CALL

            for ch in children:
                if ch.type in STARS:
                    features.add(feature)

                if ch.type == syms.argument:
                    for argch in ch.children:
                        if argch.type in STARS:
                            features.add(feature)

        elif (
            n_type in _UNPACKING_FLOW_NODES
            and len(children) >= 2
            and children[1].type == syms.testlist_star_expr
            and any(child.type == syms.star_expr for child in children[1].children)
        ):
            features.add(Feature.UNPACKING_ON_FLOW)

        elif (
            n_type == syms.annassign
            and len(children) >= 4
            and children[3].type == syms.testlist_star_expr
        ):
            features.add(Feature.ANN_ASSIGN_EXTENDED_RHS)

        elif (
            n_type == syms.with_stmt
            and len(children) > 2
            and children[1].type == syms.atom
        ):
            atom_children = children[1].children
            if (
                len(atom_children) == 3
                and atom_children[0].type == token.LPAR
                and _contains_asexpr(atom_children[1])
                and atom_children[2].type == token.RPAR
            ):
                features.add(Feature.PARENTHESIZED_CONTEXT_MANAGERS)

        elif n_type == syms.match_stmt:
            features.add(Feature.PATTERN_MATCHING)

        elif n_type in _VARIADIC_GENERIC_NODES and any(
            child.type in _VARIADIC_STAR_NODES for child in children
        ):
            features.add(Feature.VARIADIC_GENERICS)

        elif (
            n_type == syms.tname_star
            and len(children) == 3
            and children[2].type == syms.star_expr
        ):
            features.add(Feature.VARIADIC_GENERICS)

        elif n_type in _TYPE_PARAM_NODES:
            features.add(Feature.TYPE_PARAMS)

        elif n_type in _TYPE_PARAM_DEFAULT_NODES and children[-2].type == token.EQUAL:
            features.add(Feature.TYPE_PARAM_DEFAULTS)

        elif (
            n_type == syms.except_clause
            and len(children) >= 2
            and (children[1].type == token.STAR or children[1].type == syms.testlist)
        ):
            is_star_except = children[1].type == token.STAR

            if is_star_except:
                features.add(Feature.EXCEPT_STAR)

            # Presence of except* pushes as clause 1 index back
            has_as_clause = (
                len(children) >= is_star_except + 3
                and children[is_star_except + 2].type == token.NAME
                and children[is_star_except + 2].value == "as"  # type: ignore
            )

            # If there's no 'as' clause and the except expression is a testlist.
            if not has_as_clause and (
                (is_star_except and children[2].type == syms.testlist)
                or (not is_star_except and children[1].type == syms.testlist)
            ):
                features.add(Feature.UNPARENTHESIZED_EXCEPT_TYPES)

    return features


def is_unpacking_comprehension(node: LN) -> bool:
    if node.type not in _UNPACKING_COMP_NODES:
        return False

    children = node.children
    if not any(child.type in _COMP_FOR_NODES for child in children):
        return False

    return children[0].type in _STAR_FIRST_CHILD_NODES


def _contains_asexpr(node: Node | Leaf) -> bool:
    """Return True if `node` contains an as-pattern."""
    if node.type == syms.asexpr_test:
        return True
    elif node.type == syms.atom:
        if (
            len(node.children) == 3
            and node.children[0].type == token.LPAR
            and node.children[2].type == token.RPAR
        ):
            return _contains_asexpr(node.children[1])
    elif node.type == syms.testlist_gexp:
        return any(_contains_asexpr(child) for child in node.children)
    return False


def detect_target_versions(
    node: Node, *, future_imports: set[str] | None = None
) -> set[TargetVersion]:
    """Detect the version to target based on the nodes used."""
    features = get_features_used(node, future_imports=future_imports)
    return {
        version for version in TargetVersion if features <= VERSION_TO_FEATURES[version]
    }


def get_future_imports(node: Node) -> set[str]:
    """Return a set of __future__ imports in the file."""
    imports: set[str] = set()

    def get_imports_from_children(children: list[LN]) -> Generator[str, None, None]:
        for child in children:
            if isinstance(child, Leaf):
                if child.type == token.NAME:
                    yield child.value

            elif child.type == syms.import_as_name:
                orig_name = child.children[0]
                assert isinstance(orig_name, Leaf), "Invalid syntax parsing imports"
                assert orig_name.type == token.NAME, "Invalid syntax parsing imports"
                yield orig_name.value

            elif child.type == syms.import_as_names:
                yield from get_imports_from_children(child.children)

            else:
                raise AssertionError("Invalid syntax parsing imports")

    for child in node.children:
        if child.type != syms.simple_stmt:
            break

        first_child = child.children[0]
        if isinstance(first_child, Leaf):
            # Continue looking if we see a docstring; otherwise stop.
            if (
                len(child.children) == 2
                and first_child.type == token.STRING
                and child.children[1].type == token.NEWLINE
            ):
                continue

            break

        elif first_child.type == syms.import_from:
            if first_child.children[0].type == token.LAZY:
                break

            module_name = first_child.children[1]
            if not isinstance(module_name, Leaf) or module_name.value != "__future__":
                break

            imports |= set(get_imports_from_children(first_child.children[3:]))
        else:
            break

    return imports


def _black_info() -> str:
    return (
        f"Black {__version__} on "
        f"Python ({platform.python_implementation()}) {platform.python_version()}"
    )


def assert_equivalent(src: str, dst: str) -> None:
    """Raise AssertionError if `src` and `dst` aren't equivalent."""
    try:
        src_ast = parse_ast(src)
    except Exception as exc:
        raise SourceASTParseError(
            "cannot use --safe with this file; failed to parse source file AST: "
            f"{exc}\n"
            "This could be caused by running Black with an older Python version "
            "that does not support new syntax used in your source file."
        ) from exc

    try:
        dst_ast = parse_ast(dst)
    except Exception as exc:
        log = dump_to_file("".join(traceback.format_tb(exc.__traceback__)), dst)
        raise ASTSafetyError(
            f"INTERNAL ERROR: {_black_info()} produced invalid code: {exc}. "
            "Please report a bug on https://github.com/psf/black/issues.  "
            f"This invalid output might be helpful: {log}"
        ) from None

    src_ast_str = "\n".join(stringify_ast(src_ast))
    dst_ast_str = "\n".join(stringify_ast(dst_ast))
    if src_ast_str != dst_ast_str:
        log = dump_to_file(diff(src_ast_str, dst_ast_str, "src", "dst"))
        raise ASTSafetyError(
            f"INTERNAL ERROR: {_black_info()} produced code that is not equivalent to"
            " the source.  Please report a bug on https://github.com/psf/black/issues."
            f"  This diff might be helpful: {log}"
        ) from None


def assert_stable(
    src: str, dst: str, mode: Mode, *, lines: Collection[tuple[int, int]] = ()
) -> None:
    """Raise AssertionError if `dst` reformats differently the second time."""
    if lines:
        # Formatting specified lines requires `adjusted_lines` to map original lines
        # to the formatted lines before re-formatting the previously formatted result.
        # Due to less-ideal diff algorithm, some edge cases produce incorrect new line
        # ranges. Hence for now, we skip the stable check.
        # See https://github.com/psf/black/issues/4033 for context.
        return
    # We shouldn't call format_str() here, because that formats the string
    # twice and may hide a bug where we bounce back and forth between two
    # versions.
    newdst = _format_str_once(dst, mode=mode, lines=lines)
    if dst != newdst:
        log = dump_to_file(
            str(mode),
            diff(src, dst, "source", "first pass"),
            diff(dst, newdst, "first pass", "second pass"),
        )
        raise AssertionError(
            f"INTERNAL ERROR: {_black_info()} produced different code on the second"
            " pass of the formatter.  Please report a bug on"
            f" https://github.com/psf/black/issues.  This diff might be helpful: {log}"
        ) from None


def patched_main() -> None:
    # PyInstaller patches multiprocessing to need freeze_support() even in non-Windows
    # environments so just assume we always need to call it if frozen.
    if getattr(sys, "frozen", False):
        from multiprocessing import freeze_support

        freeze_support()

    main()


if __name__ == "__main__":
    patched_main()
