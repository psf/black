import os
import sys
import tomllib
from collections.abc import Iterable, Iterator, Sequence
from functools import lru_cache
from pathlib import Path
from re import Pattern
from typing import TYPE_CHECKING, Any, TextIO, Union

from mypy_extensions import mypyc_attr
from packaging.specifiers import InvalidSpecifier, Specifier, SpecifierSet
from packaging.version import InvalidVersion, Version
from pathspec import GitIgnoreSpec
from pathspec.patterns.gitignore import GitIgnorePatternError

from black.handle_ipynb_magics import jupyter_dependencies_are_installed
from black.mode import TargetVersion
from black.output import err
from black.report import Report

if TYPE_CHECKING:
    import colorama


@lru_cache
def _load_toml(path: Path | str) -> dict[str, Any]:
    with open(path, "rb") as f:
        return tomllib.load(f)


@lru_cache
def _cached_resolve(path: Path) -> Path:
    return path.resolve()


@lru_cache
def _resolve_or_absolute(path: Path) -> Path:
    """Resolve `path`, falling back to a lexical absolute path on failure.

    `Path.resolve()` can raise `PermissionError` (or another `OSError`) for
    paths on Windows network drives (#2048). Project-root and source
    discovery only need a stable absolute path, so fall back to lexical
    absolutization instead of crashing. Symlink-sensitive checks keep using
    `_cached_resolve` so unreadable paths are still reported and skipped.
    """
    try:
        return _cached_resolve(path)
    except (OSError, RuntimeError):
        return Path(os.path.abspath(path))


def find_project_root(
    srcs: Sequence[str | Path], stdin_filename: str | None = None
) -> tuple[Path | None, str | None]:
    """Return a directory containing .git, .hg, or pyproject.toml.

    pyproject.toml files are only considered if they contain a [tool.black]
    section and are ignored otherwise.

    That directory will be a common parent of all files and directories
    passed in `srcs`.

    If no directory in the tree contains a marker that would specify it's the
    project root, the root of the file system is returned.

    If the sources share no common parent at all (for example, they live on
    different drives on Windows), there is no project root and
    ``(None, None)`` is returned.

    Returns a two-tuple with the first element as the project root path and
    the second element as a string describing the method by which the
    project root was discovered.
    """
    if stdin_filename is not None:
        srcs = tuple(stdin_filename if s == "-" else s for s in srcs)

    if not srcs:
        resolved_srcs: tuple[str, ...] = (str(_resolve_or_absolute(Path.cwd())),)
    else:
        resolved_srcs = tuple(
            str(_resolve_or_absolute(Path(Path.cwd(), src))) for src in srcs
        )

    return _find_project_root_cached(resolved_srcs)


def is_filesystem_root(path: Path) -> bool:
    """Return whether ``path`` resolves to the root of its filesystem."""
    try:
        resolved = path.resolve()
    except (OSError, RuntimeError):
        return False
    return resolved == resolved.parent


@lru_cache
def _find_project_root_cached(srcs: tuple[str, ...]) -> tuple[Path | None, str | None]:
    path_srcs = [Path(src) for src in srcs]

    # A list of lists of parents for each 'src'. 'src' is included as a
    # "parent" of itself if it is a directory
    src_parents = [
        list(path.parents) + ([path] if path.is_dir() else []) for path in path_srcs
    ]

    common_parents = set.intersection(*(set(parents) for parents in src_parents))
    if not common_parents:
        return None, None
    common_base = max(common_parents, key=lambda path: path.parts)

    for directory in (common_base, *common_base.parents):
        if (directory / ".git").exists():
            return directory, ".git directory"

        if (directory / ".hg").is_dir():
            return directory, ".hg directory"

        if (directory / "pyproject.toml").is_file():
            try:
                pyproject_toml = _load_toml(str(directory / "pyproject.toml"))
            except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError):
                return directory, "pyproject.toml"
            tool = pyproject_toml.get("tool", {})
            if isinstance(tool, dict) and "black" in tool:
                return directory, "pyproject.toml"

    return directory, "file system root"


def find_pyproject_toml(
    path_search_start: tuple[str, ...], stdin_filename: str | None = None
) -> str | None:
    """Find the absolute filepath to a pyproject.toml if it exists.

    A project-level pyproject.toml only counts as Black configuration if it
    contains a [tool.black] section; otherwise the user-level configuration
    is consulted first (#4411). The project file is still returned as a
    last resort when no user configuration exists.

    This only decides where formatting *options* come from. The target
    version inferred from ``requires-python`` always comes from the project
    pyproject.toml; see :func:`parse_pyproject_toml`.
    """
    path_project_root, _ = find_project_root(path_search_start, stdin_filename)
    path_pyproject_toml: Path | None = None
    if path_project_root is not None:
        candidate = path_project_root / "pyproject.toml"
        if candidate.is_file():
            path_pyproject_toml = candidate
            if _pyproject_toml_has_black_config(candidate):
                return str(candidate)

    try:
        path_user_pyproject_toml = find_user_pyproject_toml()
        if path_user_pyproject_toml.is_file():
            return str(path_user_pyproject_toml)
    except (PermissionError, RuntimeError) as e:
        # We do not have access to the user-level config directory, so ignore it.
        err(f"Ignoring user configuration directory due to {e!r}")

    if path_pyproject_toml is not None:
        return str(path_pyproject_toml)
    return None


def find_project_pyproject_toml(
    path_search_start: tuple[str, ...], stdin_filename: str | None = None
) -> str | None:
    """Find the absolute filepath to the project-level pyproject.toml, if any.

    Unlike :func:`find_pyproject_toml`, this returns the project file even
    when it has no ``[tool.black]`` section, so that ``requires-python``
    metadata can always be read from the project (#4411).
    """
    path_project_root, _ = find_project_root(path_search_start, stdin_filename)
    if path_project_root is not None:
        candidate = path_project_root / "pyproject.toml"
        if candidate.is_file():
            return str(candidate)
    return None


def _pyproject_toml_has_black_config(path: Path) -> bool:
    """Return True if the pyproject.toml at `path` has a [tool.black] section.

    An unreadable or malformed file counts as having configuration, so that
    the existing error reporting for it is preserved instead of silently
    falling back to another configuration file.
    """
    try:
        pyproject_toml = _load_toml(str(path))
    except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError):
        return True
    tool = pyproject_toml.get("tool", {})
    return isinstance(tool, dict) and "black" in tool


@mypyc_attr(patchable=True)
def parse_pyproject_toml(
    path_config: str, *, project_pyproject_toml: str | None = None
) -> dict[str, Any]:
    """Parse a pyproject toml file, pulling out relevant parts for Black.

    If parsing fails or the Black configuration is not a table, raises ValueError.

    The target version is inferred from ``requires-python`` in the project
    pyproject.toml (``project_pyproject_toml``) when one is given, even when
    the formatting options come from a different file such as the user-level
    configuration (#4411). When no project file is given, inference uses
    ``path_config`` itself.
    """
    with open(path_config, "rb") as f:
        pyproject_toml = tomllib.load(f)
    tool = pyproject_toml.get("tool", {})
    if not isinstance(tool, dict):
        raise ValueError("Config key tool must be a table")
    config: dict[str, Any] = tool.get("black", {})
    if not isinstance(config, dict):
        raise ValueError("Config key tool.black must be a table")
    config = {k.replace("--", "").replace("-", "_"): v for k, v in config.items()}

    if "target_version" not in config:
        if project_pyproject_toml is not None and project_pyproject_toml != path_config:
            try:
                inferred_target_version = infer_target_version(
                    _load_toml(project_pyproject_toml)
                )
            except (OSError, tomllib.TOMLDecodeError, ValueError):
                # A project file without usable requires-python metadata must
                # not break formatting with options from another file.
                # Note: UnicodeDecodeError is a ValueError subclass.
                inferred_target_version = None
        else:
            inferred_target_version = infer_target_version(pyproject_toml)
        if inferred_target_version is not None:
            config["target_version"] = [v.name.lower() for v in inferred_target_version]

    return config


def infer_target_version(
    pyproject_toml: dict[str, Any],
) -> list[TargetVersion] | None:
    """Infer Black's target version from the project metadata in pyproject.toml.

    Supports the PyPA standard format (PEP 621):
    https://packaging.python.org/en/latest/specifications/declaring-project-metadata/#requires-python

    If the target version cannot be inferred, returns None.
    """
    project_metadata = pyproject_toml.get("project", {})
    if not isinstance(project_metadata, dict):
        raise ValueError("Config key project must be a table")
    requires_python = project_metadata.get("requires-python", None)
    if requires_python is not None:
        if not isinstance(requires_python, str):
            raise ValueError("Config key project.requires-python must be a string")
        try:
            return parse_req_python_version(requires_python)
        except InvalidVersion:
            pass
        try:
            return parse_req_python_specifier(requires_python)
        except (InvalidSpecifier, InvalidVersion):
            pass

    return None


def parse_req_python_version(requires_python: str) -> list[TargetVersion] | None:
    """Parse a version string (i.e. ``"3.7"``) to a list of TargetVersion.

    If parsing fails, will raise a packaging.version.InvalidVersion error.
    If the parsed version cannot be mapped to a valid TargetVersion, returns None.
    """
    version = Version(requires_python)
    if version.release[0] != 3:
        return None
    try:
        return [TargetVersion(version.release[1])]
    except (IndexError, ValueError):
        return None


def parse_req_python_specifier(requires_python: str) -> list[TargetVersion] | None:
    """Parse a specifier string (i.e. ``">=3.7,<3.10"``) to a list of TargetVersion.

    If parsing fails, will raise a packaging.specifiers.InvalidSpecifier error.
    If the parsed specifier cannot be mapped to a valid TargetVersion, returns None.
    """
    specifier_set = strip_specifier_set(SpecifierSet(requires_python))
    if not specifier_set:
        return None

    target_version_map = {f"3.{v.value}": v for v in TargetVersion}
    compatible_versions: list[str] = list(specifier_set.filter(target_version_map))
    if compatible_versions:
        return [target_version_map[v] for v in compatible_versions]
    return None


def strip_specifier_set(specifier_set: SpecifierSet) -> SpecifierSet:
    """Strip minor versions for some specifiers in the specifier set.

    For background on version specifiers, see PEP 440:
    https://peps.python.org/pep-0440/#version-specifiers
    """
    specifiers = []
    for s in specifier_set:
        if "*" in str(s):
            specifiers.append(s)
        elif s.operator in ["~=", "==", ">=", "==="]:
            version = Version(s.version)
            stripped = Specifier(f"{s.operator}{version.major}.{version.minor}")
            specifiers.append(stripped)
        elif s.operator == ">":
            version = Version(s.version)
            if len(version.release) > 2:
                s = Specifier(f">={version.major}.{version.minor}")
            specifiers.append(s)
        else:
            specifiers.append(s)

    return SpecifierSet(",".join(str(s) for s in specifiers))


@lru_cache
def find_user_pyproject_toml() -> Path:
    r"""Return the path to the top-level user configuration for black.

    This looks for ~\.black on Windows and ~/.config/black on Linux and other
    Unix systems.

    May raise:
    - RuntimeError: if the current user has no homedir
    - PermissionError: if the current process cannot access the user's homedir
    """
    if sys.platform == "win32":
        # Windows
        user_config_path = Path.home() / ".black"
    else:
        config_root = os.environ.get("XDG_CONFIG_HOME") or "~/.config"
        user_config_path = Path(config_root).expanduser() / "black"
    return _resolve_or_absolute(user_config_path)


@lru_cache
def get_gitignore(root: Path | None) -> GitIgnoreSpec:
    """Return a GitIgnoreSpec matching gitignore content if present."""
    if root is None:
        return GitIgnoreSpec.from_lines([])
    gitignore = root / ".gitignore"
    lines: list[str] = []
    try:
        if gitignore.is_file():
            # Like git, skip a UTF-8 byte order mark. Otherwise it becomes part of the
            # first pattern, which then never matches.
            with gitignore.open(encoding="utf-8-sig") as gf:
                lines = gf.readlines()
        return GitIgnoreSpec.from_lines(lines)
    except (GitIgnorePatternError, UnicodeDecodeError) as e:
        err(f"Could not parse {gitignore}: {e}")
        raise


def resolves_outside_root_or_cannot_stat(
    path: Path,
    root: Path,
    report: Report | None = None,
) -> bool:
    """
    Returns whether the path is a symbolic link that points outside the
    root directory. Also returns True if the path cannot be stat'ed.
    """
    try:
        resolved_path = _cached_resolve(path)
    except (OSError, RuntimeError) as e:
        # `Path.resolve()` can raise PermissionError for readable files on
        # Windows network drives (#2048), so a failed resolve does not by
        # itself mean the path is unusable. Fall back to a lexical
        # containment check, but keep treating symlinks as unusable since
        # their target cannot be verified without resolving.
        if os.path.islink(path) or not os.path.lexists(path):
            if report:
                report.path_ignored(path, f"cannot be read because {e}")
            return True
        try:
            relative_path = _collapse_parent_dirs(path.absolute().relative_to(root))
        except ValueError:
            relative_path = None
        if relative_path is None or relative_path.parts[:1] == ("..",):
            if report:
                report.path_ignored(path, f"cannot be read because {e}")
            return True
        return False
    try:
        resolved_path.relative_to(root)
    except ValueError:
        if report:
            report.path_ignored(path, f"is a symbolic link that points outside {root}")
        return True
    return False


def _collapse_parent_dirs(relative_path: Path) -> Path:
    """Collapse ".." in a root-relative path without resolving symlinks.

    This way exclusion regexes see "generated/x.py" rather than
    "src/../generated/x.py". If a symlink makes the collapsed path leave the
    root, the path is kept as given.
    """
    collapsed = Path(os.path.normpath(relative_path))
    if collapsed.parts[:1] == ("..",):
        return relative_path
    return collapsed


def best_effort_relative_path(path: Path, root: Path) -> Path:
    # Precondition: resolves_outside_root_or_cannot_stat(path, root) is False
    try:
        return _collapse_parent_dirs(path.absolute().relative_to(root))
    except ValueError:
        pass

    def resolves_to_root(parent: Path) -> bool:
        try:
            return _cached_resolve(parent) == root
        except (OSError, RuntimeError):
            return False

    root_parent = next((p for p in path.parents if resolves_to_root(p)), None)
    if root_parent is not None:
        return _collapse_parent_dirs(path.relative_to(root_parent))
    # something adversarial, fallback to path guaranteed by precondition
    return _cached_resolve(path).relative_to(root)


def _path_is_ignored(
    root_relative_path: str,
    root: Path,
    gitignore_dict: dict[Path, GitIgnoreSpec],
    is_dir: bool,
) -> bool:
    path = root / root_relative_path
    # Note that this logic is sensitive to the ordering of gitignore_dict. Callers must
    # ensure that gitignore_dict is ordered from least specific to most specific.
    for gitignore_path, pattern in gitignore_dict.items():
        try:
            relative_path = path.relative_to(gitignore_path).as_posix()
            if is_dir:
                relative_path = relative_path + "/"
        except ValueError:
            break
        if pattern.match_file(relative_path):
            return True
    return False


def path_is_excluded(
    normalized_path: str,
    pattern: Pattern[str] | None,
) -> bool:
    match = pattern.search(normalized_path) if pattern else None
    return bool(match and match.group(0))


def gen_python_files(
    paths: Iterable[Path],
    root: Path,
    include: Pattern[str],
    exclude: Pattern[str],
    extend_exclude: Pattern[str] | None,
    force_exclude: Pattern[str] | None,
    report: Report,
    gitignore_dict: dict[Path, GitIgnoreSpec] | None,
    *,
    verbose: bool,
    quiet: bool,
) -> Iterator[Path]:
    """Generate all files under `path` whose paths are not excluded by the
    `exclude_regex`, `extend_exclude`, or `force_exclude` regexes,
    but are included by the `include` regex.

    Symbolic links pointing outside of the `root` directory are ignored.

    `report` is where output about exclusions goes.
    """

    assert root.is_absolute(), f"INTERNAL ERROR: `root` must be absolute but is {root}"
    for child in paths:
        assert child.is_absolute()
        root_relative_path = child.relative_to(root).as_posix()
        is_dir = child.is_dir()

        # First ignore files matching .gitignore, if passed
        if gitignore_dict and _path_is_ignored(
            root_relative_path, root, gitignore_dict, is_dir
        ):
            report.path_ignored(child, "matches a .gitignore file content")
            continue

        # Then ignore with `--exclude` `--extend-exclude` and `--force-exclude` options.
        root_relative_path = "/" + root_relative_path
        if is_dir:
            root_relative_path += "/"

        if path_is_excluded(root_relative_path, exclude):
            report.path_ignored(child, "matches the --exclude regular expression")
            continue

        if path_is_excluded(root_relative_path, extend_exclude):
            report.path_ignored(
                child, "matches the --extend-exclude regular expression"
            )
            continue

        if path_is_excluded(root_relative_path, force_exclude):
            report.path_ignored(child, "matches the --force-exclude regular expression")
            continue

        if resolves_outside_root_or_cannot_stat(child, root, report):
            continue

        if is_dir:
            try:
                # If gitignore is None, gitignore usage is disabled, while a Falsey
                # gitignore is when the directory doesn't have a .gitignore file.
                if gitignore_dict is not None:
                    new_gitignore_dict = {
                        **gitignore_dict,
                        root / child: get_gitignore(child),
                    }
                else:
                    new_gitignore_dict = None
                children = list(child.iterdir())
            except OSError as e:
                report.path_ignored(child, f"cannot be read because {e}")
                continue
            yield from gen_python_files(
                children,
                root,
                include,
                exclude,
                extend_exclude,
                force_exclude,
                report,
                new_gitignore_dict,
                verbose=verbose,
                quiet=quiet,
            )

        elif child.is_file():
            if child.suffix == ".ipynb" and not jupyter_dependencies_are_installed(
                warn=verbose or not quiet
            ):
                continue
            if include.search(root_relative_path):
                yield child


def wrap_stream_for_windows(
    f: TextIO,
) -> Union[TextIO, "colorama.AnsiToWin32"]:
    """
    Wrap stream with colorama's wrap_stream so colors are shown on Windows.

    If `colorama` is unavailable, the original stream is returned unmodified.
    Otherwise, the `wrap_stream()` function determines whether the stream needs
    to be wrapped for a Windows environment and will accordingly either return
    an `AnsiToWin32` wrapper or the original stream.
    """
    try:
        from colorama.initialise import wrap_stream
    except ImportError:
        return f
    else:
        # Set `strip=False` to avoid needing to modify test_express_diff_with_color.
        return wrap_stream(f, convert=None, strip=False, autoreset=False, wrap=True)
