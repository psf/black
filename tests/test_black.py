#!/usr/bin/env python3

import ast
import asyncio
import doctest
import inspect
import io
import itertools
import logging
import multiprocessing
import os
import pickle
import re
import signal
import subprocess
import sys
import textwrap
import types
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import Executor, Future, ThreadPoolExecutor
from contextlib import contextmanager, redirect_stderr
from dataclasses import fields, replace
from importlib.metadata import version as imp_version
from io import BytesIO
from pathlib import Path, WindowsPath
from platform import system
from tempfile import NamedTemporaryFile, TemporaryDirectory
from typing import Any, TypeVar
from unittest.mock import MagicMock, patch

import click
import pytest
from click import unstyle
from click.testing import CliRunner as _CliRunner
from packaging.version import Version
from pathspec import GitIgnoreSpec

import black
import black.files
from black import Feature, TargetVersion
from black import re_compile_maybe_verbose as compile_pattern
from black.cache import FileData, get_cache_dir, get_cache_file
from black.debug import DebugVisitor
from black.mode import Mode, Preview
from black.output import color_diff, diff
from black.parsing import ASTSafetyError, SourceASTParseError
from black.report import Report
from black.strings import lines_with_leading_tabs_expanded

# Import other test classes
from tests.util import (
    DATA_DIR,
    DEFAULT_MODE,
    DETERMINISTIC_HEADER,
    PROJECT_ROOT,
    PY36_VERSIONS,
    THIS_DIR,
    BlackBaseTestCase,
    assert_format,
    change_directory,
    dump_to_stderr,
    ff,
    fs,
    get_case_path,
    read_data,
    read_data_from_file,
)

THIS_FILE = Path(__file__)
EMPTY_CONFIG = THIS_DIR / "data" / "empty_pyproject.toml"
PY36_ARGS = [f"--target-version={version.name.lower()}" for version in PY36_VERSIONS]
DEFAULT_EXCLUDE = black.re_compile_maybe_verbose(black.const.DEFAULT_EXCLUDES)
DEFAULT_INCLUDE = black.re_compile_maybe_verbose(black.const.DEFAULT_INCLUDES)
T = TypeVar("T")
R = TypeVar("R")

# Match the time output in a diff, but nothing else
DIFF_TIME = re.compile(r"\t[\d\-:+\. ]+")


@contextmanager
def cache_dir(exists: bool = True) -> Iterator[Path]:
    with TemporaryDirectory() as workspace:
        cache_dir = Path(workspace)
        if not exists:
            cache_dir = cache_dir / "new"
        with patch("black.cache.CACHE_DIR", cache_dir):
            yield cache_dir


@contextmanager
def event_loop() -> Iterator[None]:
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        yield

    finally:
        loop.close()


class FakeContext(click.Context):
    """A fake click Context for when calling functions that need it."""

    def __init__(self) -> None:
        self.default_map: dict[str, Any] = {}
        self.params: dict[str, Any] = {}
        self.command: click.Command = black.main
        # Dummy root, since most of the tests don't care about it
        self.obj: dict[str, Any] = {"root": PROJECT_ROOT}


class BlackRunner(_CliRunner):
    """Make sure STDOUT and STDERR are kept separate when testing Black via its CLI."""

    def __init__(self) -> None:
        if Version(imp_version("click")) >= Version("8.2.0"):
            super().__init__()
        else:
            super().__init__(mix_stderr=False)  # type: ignore


def invokeBlack(
    args: list[str], exit_code: int = 0, ignore_config: bool = True
) -> None:
    runner = BlackRunner()
    if ignore_config:
        args = ["--verbose", "--config", str(THIS_DIR / "empty.toml"), *args]
    result = runner.invoke(black.main, args, catch_exceptions=False)
    assert result.stdout_bytes is not None
    assert result.stderr_bytes is not None
    msg = (
        f"Failed with args: {args}\n"
        f"stdout: {result.stdout_bytes.decode()!r}\n"
        f"stderr: {result.stderr_bytes.decode()!r}\n"
        f"exception: {result.exception}"
    )
    assert result.exit_code == exit_code, msg


def docstring_value(source: str) -> str:
    # Not ast.get_docstring(): its default clean=True runs inspect.cleandoc,
    # which trims exactly the whitespace these tests are about.
    node = ast.parse(source).body[0]
    assert isinstance(node, ast.FunctionDef)
    expr = node.body[0]
    assert isinstance(expr, ast.Expr)
    assert isinstance(expr.value, ast.Constant)
    return str(expr.value.value)


@pytest.mark.parametrize("preview", [False, True])
@pytest.mark.parametrize(
    ("filename", "attempted"),
    [("docstring_doctest_whitespace", 6), ("docstring_doctest_tabs", 18)],
)
def test_docstring_doctests_remain_executable(
    preview: bool, filename: str, attempted: int
) -> None:
    source, _ = read_data("cases", filename)
    formatted = black.format_str(source, mode=Mode(preview=preview))

    for code in (source, formatted):
        runner = doctest.DocTestRunner()
        output = io.StringIO()
        for node in ast.walk(ast.parse(code)):
            if isinstance(node, ast.FunctionDef):
                # clean=False preserves the whitespace being tested.
                docstring = ast.get_docstring(node, clean=False)
                assert docstring is not None
                test = doctest.DocTestParser().get_doctest(
                    docstring, {}, node.name, "example.py", 0
                )
                runner.run(test, out=output.write)
        assert runner.tries == attempted
        assert runner.failures == 0, output.getvalue()


def test_docstring_with_custom_doctest_option(monkeypatch: pytest.MonkeyPatch) -> None:
    source, expected = read_data("cases", "docstring_doctest_custom_option")
    process = subprocess.run(
        [
            sys.executable,
            "-m",
            "black",
            "--config",
            str(EMPTY_CONFIG),
            "--code",
            source,
        ],
        capture_output=True,
        encoding="utf-8",
        check=True,
    )
    formatted = process.stdout
    assert formatted == expected

    # An external runner can register options that the Black subprocess did not know.
    monkeypatch.setattr(
        doctest, "OPTIONFLAGS_BY_NAME", doctest.OPTIONFLAGS_BY_NAME.copy()
    )
    doctest.register_optionflag("BLACK_TEST_OPTION")
    for code in (source, formatted):
        test = doctest.DocTestParser().get_doctest(
            docstring_value(code),
            {},
            "f",
            "example.py",
            0,
        )
        output = io.StringIO()
        result = doctest.DocTestRunner().run(test, out=output.write)
        assert result.attempted == 1
        assert result.failed == 0, output.getvalue()


def test_fmt_off_reindent_reports_black_not_the_user(tmp_path: Path) -> None:
    """Black must own the error when its own output fails to parse.

    Reindenting to 4 spaces stops at a ``# fmt: off`` region, so the result can
    mix indent widths and fail the forced second pass. That parse failure is
    Black's, but it used to surface as ``cannot parse: <user file>:<line>``,
    which is exactly what a genuine syntax error in the user's source looks
    like.
    """
    source = tmp_path / "reindent.py"
    source.write_text(
        'if __name__ == "__main__":\n'
        "  foo = 3\n"
        "  # fmt: off\n"
        "  bar = 1\n"
        "  baz  =  2\n"
        "  # fmt: on\n"
        "  qux = 4\n",
        encoding="utf8",
    )
    # the file itself is valid Python; only Black's own output is not
    ast.parse(source.read_text(encoding="utf8"))

    result = BlackRunner().invoke(
        black.main, ["--config", str(THIS_DIR / "empty.toml"), str(source)]
    )

    assert result.exit_code == 123
    # the internal error must come first, so the parse location that follows is
    # read as part of it rather than as a syntax error in the user's file
    assert result.stderr.startswith("error: INTERNAL ERROR:")
    assert "produced invalid code" in result.stderr
    assert "https://github.com/psf/black/issues" in result.stderr
    # the parse location is kept, it points into Black's output
    assert f"cannot parse: {source}:" in result.stderr


def test_invalid_input_error_includes_path_location(tmp_path: Path) -> None:
    source = tmp_path / "invalid.py"
    source.write_text("return if you can\n", encoding="utf8")

    result = BlackRunner().invoke(
        black.main, ["--config", str(THIS_DIR / "empty.toml"), str(source)]
    )

    assert result.exit_code == 123
    assert (
        f"error: cannot parse: {source}:1:7\n"
        "    return if you can\n"
        "          ^\n"
        "ParseError: bad input\n"
        in result.stderr
    )

    second_source = tmp_path / "also_invalid.py"
    second_source.write_text("print(\n", encoding="utf8")
    result = BlackRunner().invoke(
        black.main,
        [
            "--config",
            str(THIS_DIR / "empty.toml"),
            str(source),
            str(second_source),
        ],
    )

    assert result.exit_code == 123
    assert f"error: cannot parse: {source}:1:7\n" in result.stderr
    assert f"error: cannot parse: {second_source}:1:6\n" in result.stderr


def test_invalid_input_error_line_number_with_leading_blank_lines(
    tmp_path: Path,
) -> None:
    source = tmp_path / "leading_blank.py"
    source.write_text("\n\n\ndef f(:\n    pass\n", encoding="utf8")

    result = BlackRunner().invoke(
        black.main, ["--config", str(THIS_DIR / "empty.toml"), str(source)]
    )

    assert result.exit_code == 123
    assert (
        f"error: cannot parse: {source}:4:6\n"
        "    def f(:\n"
        "         ^\n"
        "ParseError: bad input\n"
        in result.stderr
    )


def test_form_feed_on_first_line_is_retained() -> None:
    # The parse tree keeps line 1, so a standalone form feed there survives (#4021).
    source = "\f\n\nprint ( 'a' )\n"
    expected = '\f\nprint("a")\n'

    assert_format(source, expected)


class BlackTestCase(BlackBaseTestCase):
    invokeBlack = staticmethod(invokeBlack)

    def test_empty_ff(self) -> None:
        expected = ""
        tmp_file = Path(black.dump_to_file())
        try:
            self.assertFalse(ff(tmp_file, write_back=black.WriteBack.YES))
            actual = tmp_file.read_text(encoding="utf-8")
        finally:
            os.unlink(tmp_file)
        self.assertFormatEqual(expected, actual)

    @patch("black.dump_to_file", dump_to_stderr)
    def test_one_empty_line(self) -> None:
        for nl in ["\n", "\r\n"]:
            source = expected = nl
            assert_format(source, expected)

    def test_one_empty_line_ff(self) -> None:
        for nl in ["\n", "\r\n"]:
            expected = nl
            tmp_file = Path(black.dump_to_file(nl))
            if system() == "Windows":
                # Writing files in text mode automatically uses the system newline,
                # but in this case we don't want this for testing reasons. See:
                # https://github.com/psf/black/pull/3348
                with open(tmp_file, "wb") as f:
                    f.write(nl.encode("utf-8"))
            try:
                self.assertFalse(ff(tmp_file, write_back=black.WriteBack.YES))
                with open(tmp_file, "rb") as f:
                    actual = f.read().decode("utf-8")
            finally:
                os.unlink(tmp_file)
            self.assertFormatEqual(expected, actual)

    def test_piping(self) -> None:
        _, source, expected = read_data_from_file(
            PROJECT_ROOT / "src/black/__init__.py"
        )
        result = BlackRunner().invoke(
            black.main,
            [
                "-",
                "--fast",
                f"--line-length={black.DEFAULT_LINE_LENGTH}",
                f"--config={EMPTY_CONFIG}",
            ],
            input=BytesIO(source.encode("utf-8")),
        )
        self.assertEqual(result.exit_code, 0)
        self.assertFormatEqual(expected, result.stdout)
        if source != result.stdout:
            black.assert_equivalent(source, result.stdout)
            black.assert_stable(source, result.stdout, DEFAULT_MODE)

    def test_piping_diff(self) -> None:
        diff_header = re.compile(
            r"(STDIN|STDOUT)\t\d\d\d\d-\d\d-\d\d \d\d:\d\d:\d\d\.\d\d\d\d\d\d"
            r"\+\d\d:\d\d"
        )
        source, _ = read_data("cases", "expression.py")
        expected, _ = read_data("cases", "expression.diff")
        args = [
            "-",
            "--fast",
            f"--line-length={black.DEFAULT_LINE_LENGTH}",
            "--diff",
            f"--config={EMPTY_CONFIG}",
        ]
        result = BlackRunner().invoke(
            black.main, args, input=BytesIO(source.encode("utf-8"))
        )
        self.assertEqual(result.exit_code, 0)
        actual = diff_header.sub(DETERMINISTIC_HEADER, result.stdout)
        actual = actual.rstrip() + "\n"  # the diff output has a trailing space
        self.assertEqual(expected, actual)

    def test_piping_diff_with_color(self) -> None:
        source, _ = read_data("cases", "expression.py")
        args = [
            "-",
            "--fast",
            f"--line-length={black.DEFAULT_LINE_LENGTH}",
            "--diff",
            "--color",
            f"--config={EMPTY_CONFIG}",
        ]
        result = BlackRunner().invoke(
            black.main, args, input=BytesIO(source.encode("utf-8"))
        )
        actual = result.output
        # Again, the contents are checked in a different test, so only look for colors.
        self.assertIn("\033[1m", actual)
        self.assertIn("\033[36m", actual)
        self.assertIn("\033[32m", actual)
        self.assertIn("\033[31m", actual)
        self.assertIn("\033[0m", actual)

    def test_piping_diff_with_color_respects_no_color(self) -> None:
        source, _ = read_data("cases", "expression.py")
        args = [
            "-",
            "--fast",
            f"--line-length={black.DEFAULT_LINE_LENGTH}",
            "--diff",
            "--color",
            f"--config={EMPTY_CONFIG}",
        ]
        with patch.dict(os.environ, {"NO_COLOR": "1"}):
            result = BlackRunner().invoke(
                black.main, args, input=BytesIO(source.encode("utf-8"))
            )
        actual = result.output
        self.assertNotIn("\033[", actual)

    def test_pep_572_version_detection(self) -> None:
        source, _ = read_data("cases", "pep_572")
        root = black.lib2to3_parse(source)
        features = black.get_features_used(root)
        self.assertIn(black.Feature.ASSIGNMENT_EXPRESSIONS, features)
        versions = black.detect_target_versions(root)
        self.assertIn(black.TargetVersion.PY38, versions)

    def test_pep_695_version_detection(self) -> None:
        for file in ("type_aliases", "type_params"):
            source, _ = read_data("cases", file)
            root = black.lib2to3_parse(source)
            features = black.get_features_used(root)
            self.assertIn(black.Feature.TYPE_PARAMS, features)
            versions = black.detect_target_versions(root)
            self.assertIn(black.TargetVersion.PY312, versions)

    def test_pep_696_version_detection(self) -> None:
        source, _ = read_data("cases", "type_param_defaults")
        samples = [
            source,
            "type X[T=int] = float",
            "type X[T:int=int]=int",
            "type X[*Ts=int]=int",
            "type X[*Ts=*int]=int",
            "type X[**P=int]=int",
        ]
        for sample in samples:
            root = black.lib2to3_parse(sample)
            features = black.get_features_used(root)
            self.assertIn(black.Feature.TYPE_PARAM_DEFAULTS, features)

    def test_python315_version_detection(self) -> None:
        source, _ = read_data("cases", "python315")
        root = black.lib2to3_parse(source)
        features = black.get_features_used(root)
        self.assertIn(black.Feature.LAZY_IMPORTS, features)
        self.assertIn(black.Feature.UNPACKING_IN_COMPREHENSIONS, features)
        self.assertNotIn(
            black.Feature.LAZY_IMPORTS,
            black.get_features_used(black.lib2to3_parse("lazy = 1\n")),
        )
        versions = black.detect_target_versions(root)
        self.assertIn(black.TargetVersion.PY315, versions)
        self.assertIn(
            black.Feature.UNPACKING_IN_COMPREHENSIONS,
            black.get_features_used(black.lib2to3_parse("f(*x for x in y)\n")),
        )

    def test_expression_ff(self) -> None:
        source, expected = read_data("cases", "expression.py")
        tmp_file = Path(black.dump_to_file(source))
        try:
            self.assertTrue(ff(tmp_file, write_back=black.WriteBack.YES))
            actual = tmp_file.read_text(encoding="utf-8")
        finally:
            os.unlink(tmp_file)
        self.assertFormatEqual(expected, actual)
        with patch("black.dump_to_file", dump_to_stderr):
            black.assert_equivalent(source, actual)
            black.assert_stable(source, actual, DEFAULT_MODE)

    def test_expression_diff(self) -> None:
        source, _ = read_data("cases", "expression.py")
        expected, _ = read_data("cases", "expression.diff")
        tmp_file = Path(black.dump_to_file(source))
        diff_header = re.compile(
            rf"{re.escape(str(tmp_file))}\t\d\d\d\d-\d\d-\d\d "
            r"\d\d:\d\d:\d\d\.\d\d\d\d\d\d\+\d\d:\d\d"
        )
        try:
            result = BlackRunner().invoke(
                black.main, ["--diff", str(tmp_file), f"--config={EMPTY_CONFIG}"]
            )
            self.assertEqual(result.exit_code, 0)
        finally:
            os.unlink(tmp_file)
        actual = result.stdout
        actual = diff_header.sub(DETERMINISTIC_HEADER, actual)
        if expected != actual:
            dump = black.dump_to_file(actual)
            msg = (
                "Expected diff isn't equal to the actual. If you made changes to"
                " expression.py and this is an anticipated difference, overwrite"
                f" tests/data/cases/expression.diff with {dump}"
            )
            self.assertEqual(expected, actual, msg)

    def test_expression_diff_with_color(self) -> None:
        source, _ = read_data("cases", "expression.py")
        expected, _ = read_data("cases", "expression.diff")
        tmp_file = Path(black.dump_to_file(source))
        try:
            result = BlackRunner().invoke(
                black.main,
                ["--diff", "--color", str(tmp_file), f"--config={EMPTY_CONFIG}"],
            )
        finally:
            os.unlink(tmp_file)
        actual = result.output
        # We check the contents of the diff in `test_expression_diff`. All
        # we need to check here is that color codes exist in the result.
        self.assertIn("\033[1m", actual)
        self.assertIn("\033[36m", actual)
        self.assertIn("\033[32m", actual)
        self.assertIn("\033[31m", actual)
        self.assertIn("\033[0m", actual)

    def test_detect_pos_only_arguments(self) -> None:
        source, _ = read_data("cases", "pep_570")
        root = black.lib2to3_parse(source)
        features = black.get_features_used(root)
        self.assertIn(black.Feature.POS_ONLY_ARGUMENTS, features)
        versions = black.detect_target_versions(root)
        self.assertIn(black.TargetVersion.PY38, versions)

    def test_detect_debug_f_strings(self) -> None:
        root = black.lib2to3_parse("""f"{x=}" """)
        features = black.get_features_used(root)
        self.assertIn(black.Feature.DEBUG_F_STRINGS, features)
        versions = black.detect_target_versions(root)
        self.assertIn(black.TargetVersion.PY38, versions)

        root = black.lib2to3_parse(
            """f"{x}"\nf'{"="}'\nf'{(x:=5)}'\nf'{f(a="3=")}'\nf'{x:=10}'\n"""
        )
        features = black.get_features_used(root)
        self.assertNotIn(black.Feature.DEBUG_F_STRINGS, features)

        root = black.lib2to3_parse(
            """f"heard a rumour that { f'{1+1=}' } ... seems like it could be true" """
        )
        features = black.get_features_used(root)
        self.assertIn(black.Feature.DEBUG_F_STRINGS, features)

    @patch("black.dump_to_file", dump_to_stderr)
    def test_string_quotes(self) -> None:
        source, expected = read_data("miscellaneous", "string_quotes")
        mode = black.Mode(unstable=True)
        assert_format(source, expected, mode)
        mode = replace(mode, string_normalization=False)
        not_normalized = fs(source, mode=mode)
        self.assertFormatEqual(source.replace("\\\n", ""), not_normalized)
        black.assert_equivalent(source, not_normalized)
        black.assert_stable(source, not_normalized, mode=mode)

    def test_skip_source_first_line(self) -> None:
        source, _ = read_data("miscellaneous", "invalid_header")
        tmp_file = Path(black.dump_to_file(source))
        # Full source should fail (invalid syntax at header)
        self.invokeBlack([str(tmp_file), "--diff", "--check"], exit_code=123)
        # So, skipping the first line should work
        result = BlackRunner().invoke(
            black.main, [str(tmp_file), "-x", f"--config={EMPTY_CONFIG}"]
        )
        self.assertEqual(result.exit_code, 0)
        actual = tmp_file.read_text(encoding="utf-8")
        self.assertFormatEqual(source, actual)

    def test_skip_source_first_line_when_mixing_newlines(self) -> None:
        code_mixing_newlines = b"Header will be skipped\r\ni = [1,2,3]\nj = [1,2,3]\n"
        expected = b"Header will be skipped\r\ni = [1, 2, 3]\nj = [1, 2, 3]\n"
        with TemporaryDirectory() as workspace:
            test_file = Path(workspace) / "skip_header.py"
            test_file.write_bytes(code_mixing_newlines)
            mode = replace(DEFAULT_MODE, skip_source_first_line=True)
            ff(test_file, mode=mode, write_back=black.WriteBack.YES)
            self.assertEqual(test_file.read_bytes(), expected)

    def test_skip_source_first_line_with_crlf_newlines(self) -> None:
        code = b"Header will be skipped\r\ni = [1,2,3]\r\nj = [1,2,3]\r\n"
        expected = b"Header will be skipped\r\ni = [1, 2, 3]\r\nj = [1, 2, 3]\r\n"
        mode = replace(DEFAULT_MODE, skip_source_first_line=True)
        with TemporaryDirectory() as workspace:
            test_file = Path(workspace) / "skip_header.py"
            test_file.write_bytes(code)
            ff(test_file, mode=mode, write_back=black.WriteBack.YES)
            self.assertEqual(test_file.read_bytes(), expected)

            test_file.write_bytes(code)
            output = io.StringIO(newline="")
            with patch("sys.stdout", output):
                ff(test_file, mode=mode, write_back=black.WriteBack.DIFF)
            actual = output.getvalue()
            self.assertIn(" Header will be skipped\r\n-i = [1,2,3]\r\n", actual)
            self.assertNotIn("\r\r\n", actual)

    def test_skip_source_first_line_via_stdin(self) -> None:
        for nl in ["\n", "\r\n"]:
            code = nl.join(["This is not valid Python syntax", "i = [1,2,3]", ""])
            expected = nl.join(["This is not valid Python syntax", "i = [1, 2, 3]", ""])
            result = BlackRunner().invoke(
                black.main,
                ["-", "-x", f"--config={EMPTY_CONFIG}"],
                input=BytesIO(code.encode()),
            )
            self.assertEqual(result.exit_code, 0)
            self.assertEqual(result.stdout_bytes, expected.encode())

            result = BlackRunner().invoke(
                black.main,
                ["-", "-x", "--diff", f"--config={EMPTY_CONFIG}"],
                input=BytesIO(code.encode()),
            )
            self.assertEqual(result.exit_code, 0)
            self.assertIn(
                f" This is not valid Python syntax{nl}-i = [1,2,3]{nl}".encode(),
                result.stdout_bytes,
            )
            self.assertNotIn(b"\r\r\n", result.stdout_bytes)

    def test_skip_magic_trailing_comma(self) -> None:
        source, _ = read_data("cases", "expression")
        expected, _ = read_data(
            "miscellaneous", "expression_skip_magic_trailing_comma.diff"
        )
        tmp_file = Path(black.dump_to_file(source))
        diff_header = re.compile(
            rf"{re.escape(str(tmp_file))}\t\d\d\d\d-\d\d-\d\d "
            r"\d\d:\d\d:\d\d\.\d\d\d\d\d\d\+\d\d:\d\d"
        )
        try:
            result = BlackRunner().invoke(
                black.main, ["-C", "--diff", str(tmp_file), f"--config={EMPTY_CONFIG}"]
            )
            self.assertEqual(result.exit_code, 0)
        finally:
            os.unlink(tmp_file)
        actual = result.stdout
        actual = diff_header.sub(DETERMINISTIC_HEADER, actual)
        actual = actual.rstrip() + "\n"  # the diff output has a trailing space
        if expected != actual:
            dump = black.dump_to_file(actual)
            msg = (
                "Expected diff isn't equal to the actual. If you made changes to"
                " expression.py and this is an anticipated difference, overwrite"
                " tests/data/miscellaneous/expression_skip_magic_trailing_comma.diff"
                f" with {dump}"
            )
            self.assertEqual(expected, actual, msg)

    @patch("black.dump_to_file", dump_to_stderr)
    def test_python37(self) -> None:
        source_path = get_case_path("cases", "python37")
        _, source, expected = read_data_from_file(source_path)
        actual = fs(source)
        self.assertFormatEqual(expected, actual)
        black.assert_equivalent(source, actual)
        black.assert_stable(source, actual, DEFAULT_MODE)
        # ensure black can parse this when the target is 3.7
        self.invokeBlack([str(source_path), "--target-version", "py37"])

    @patch("black.dump_to_file", dump_to_stderr)
    def test_python315(self) -> None:
        source_path = get_case_path("cases", "python315")
        _, source, expected = read_data_from_file(source_path)
        actual = fs(source)
        self.assertFormatEqual(expected, actual)
        if sys.version_info >= (3, 15):
            black.assert_equivalent(source, actual)
        black.assert_stable(source, actual, DEFAULT_MODE)
        self.invokeBlack([str(source_path), "--target-version", "py315", "--fast"])

    def test_tab_comment_indentation(self) -> None:
        contents_tab = "if 1:\n\tif 2:\n\t\tpass\n\t# comment\n\tpass\n"
        contents_spc = "if 1:\n    if 2:\n        pass\n    # comment\n    pass\n"
        self.assertFormatEqual(contents_spc, fs(contents_spc))
        self.assertFormatEqual(contents_spc, fs(contents_tab))

        contents_tab = "if 1:\n\tif 2:\n\t\tpass\n\t\t# comment\n\tpass\n"
        contents_spc = "if 1:\n    if 2:\n        pass\n        # comment\n    pass\n"
        self.assertFormatEqual(contents_spc, fs(contents_spc))
        self.assertFormatEqual(contents_spc, fs(contents_tab))

    def test_false_positive_symlink_output_issue_3384(self) -> None:
        # Emulate the behavior when using the CLI (`black ./child  --verbose`), which
        # involves patching some `pathlib.Path` methods. In particular, `is_dir` is
        # patched only on its first call: when checking if "./child" is a directory it
        # should return True. The "./child" folder exists relative to the cwd when
        # running from CLI, but fails when running the tests because cwd is different
        project_root = Path(THIS_DIR / "data" / "nested_gitignore_tests")
        working_directory = project_root / "root"

        with change_directory(working_directory):
            # Note that the root folder (project_root) isn't the folder
            # named "root" (aka working_directory)
            report = MagicMock(verbose=True)
            black.get_sources(
                root=project_root,
                src=("./child",),
                quiet=False,
                verbose=True,
                include=DEFAULT_INCLUDE,
                exclude=None,
                report=report,
                extend_exclude=None,
                force_exclude=None,
                stdin_filename=None,
            )
        assert not any(
            mock_args[1].startswith("is a symbolic link that points outside")
            for _, mock_args, _ in report.path_ignored.mock_calls
        ), "A symbolic link was reported."
        report.path_ignored.assert_called_once_with(
            Path(working_directory, "child", "b.py"),
            "matches a .gitignore file content",
        )

    def test_report_verbose(self) -> None:
        report = Report(verbose=True)
        out_lines = []
        err_lines = []

        def out(msg: str, **kwargs: Any) -> None:
            out_lines.append(msg)

        def err(msg: str, **kwargs: Any) -> None:
            err_lines.append(msg)

        with patch("black.output._out", out), patch("black.output._err", err):
            report.done(Path("f1"), black.Changed.NO)
            self.assertEqual(len(out_lines), 1)
            self.assertEqual(len(err_lines), 0)
            self.assertEqual(out_lines[-1], "f1 already well formatted, good job.")
            self.assertEqual(unstyle(str(report)), "1 file left unchanged.")
            self.assertEqual(report.return_code, 0)
            report.done(Path("f2"), black.Changed.YES)
            self.assertEqual(len(out_lines), 2)
            self.assertEqual(len(err_lines), 0)
            self.assertEqual(out_lines[-1], "reformatted f2")
            self.assertEqual(
                unstyle(str(report)), "1 file reformatted, 1 file left unchanged."
            )
            report.done(Path("f3"), black.Changed.CACHED)
            self.assertEqual(len(out_lines), 3)
            self.assertEqual(len(err_lines), 0)
            self.assertEqual(
                out_lines[-1], "f3 wasn't modified on disk since last run."
            )
            self.assertEqual(
                unstyle(str(report)), "1 file reformatted, 2 files left unchanged."
            )
            self.assertEqual(report.return_code, 0)
            report.check = True
            self.assertEqual(report.return_code, 1)
            report.check = False
            report.failed(Path("e1"), Exception("boom"))
            self.assertEqual(len(out_lines), 3)
            self.assertEqual(len(err_lines), 1)
            self.assertEqual(err_lines[-1], "error: cannot format e1: boom")
            self.assertEqual(
                unstyle(str(report)),
                "1 file reformatted, 2 files left unchanged, 1 file failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.done(Path("f3"), black.Changed.YES)
            self.assertEqual(len(out_lines), 4)
            self.assertEqual(len(err_lines), 1)
            self.assertEqual(out_lines[-1], "reformatted f3")
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 2 files left unchanged, 1 file failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.failed(Path("e2"), Exception("boom"))
            self.assertEqual(len(out_lines), 4)
            self.assertEqual(len(err_lines), 2)
            self.assertEqual(err_lines[-1], "error: cannot format e2: boom")
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 2 files left unchanged, 2 files failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.path_ignored(Path("wat"), "no match")
            self.assertEqual(len(out_lines), 5)
            self.assertEqual(len(err_lines), 2)
            self.assertEqual(out_lines[-1], "wat ignored: no match")
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 2 files left unchanged, 2 files failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.done(Path("f4"), black.Changed.NO)
            self.assertEqual(len(out_lines), 6)
            self.assertEqual(len(err_lines), 2)
            self.assertEqual(out_lines[-1], "f4 already well formatted, good job.")
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 3 files left unchanged, 2 files failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.check = True
            self.assertEqual(
                unstyle(str(report)),
                "2 files would be reformatted, 3 files would be left unchanged, 2"
                " files would fail to reformat.",
            )
            report.check = False
            report.diff = True
            self.assertEqual(
                unstyle(str(report)),
                "2 files would be reformatted, 3 files would be left unchanged, 2"
                " files would fail to reformat.",
            )

    def test_report_quiet(self) -> None:
        report = Report(quiet=True)
        out_lines = []
        err_lines = []

        def out(msg: str, **kwargs: Any) -> None:
            out_lines.append(msg)

        def err(msg: str, **kwargs: Any) -> None:
            err_lines.append(msg)

        with patch("black.output._out", out), patch("black.output._err", err):
            report.done(Path("f1"), black.Changed.NO)
            self.assertEqual(len(out_lines), 0)
            self.assertEqual(len(err_lines), 0)
            self.assertEqual(unstyle(str(report)), "1 file left unchanged.")
            self.assertEqual(report.return_code, 0)
            report.done(Path("f2"), black.Changed.YES)
            self.assertEqual(len(out_lines), 0)
            self.assertEqual(len(err_lines), 0)
            self.assertEqual(
                unstyle(str(report)), "1 file reformatted, 1 file left unchanged."
            )
            report.done(Path("f3"), black.Changed.CACHED)
            self.assertEqual(len(out_lines), 0)
            self.assertEqual(len(err_lines), 0)
            self.assertEqual(
                unstyle(str(report)), "1 file reformatted, 2 files left unchanged."
            )
            self.assertEqual(report.return_code, 0)
            report.check = True
            self.assertEqual(report.return_code, 1)
            report.check = False
            report.failed(Path("e1"), Exception("boom"))
            self.assertEqual(len(out_lines), 0)
            self.assertEqual(len(err_lines), 1)
            self.assertEqual(err_lines[-1], "error: cannot format e1: boom")
            self.assertEqual(
                unstyle(str(report)),
                "1 file reformatted, 2 files left unchanged, 1 file failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.done(Path("f3"), black.Changed.YES)
            self.assertEqual(len(out_lines), 0)
            self.assertEqual(len(err_lines), 1)
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 2 files left unchanged, 1 file failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.failed(Path("e2"), Exception("boom"))
            self.assertEqual(len(out_lines), 0)
            self.assertEqual(len(err_lines), 2)
            self.assertEqual(err_lines[-1], "error: cannot format e2: boom")
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 2 files left unchanged, 2 files failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.path_ignored(Path("wat"), "no match")
            self.assertEqual(len(out_lines), 0)
            self.assertEqual(len(err_lines), 2)
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 2 files left unchanged, 2 files failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.done(Path("f4"), black.Changed.NO)
            self.assertEqual(len(out_lines), 0)
            self.assertEqual(len(err_lines), 2)
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 3 files left unchanged, 2 files failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.check = True
            self.assertEqual(
                unstyle(str(report)),
                "2 files would be reformatted, 3 files would be left unchanged, 2"
                " files would fail to reformat.",
            )
            report.check = False
            report.diff = True
            self.assertEqual(
                unstyle(str(report)),
                "2 files would be reformatted, 3 files would be left unchanged, 2"
                " files would fail to reformat.",
            )

    def test_report_write_github_outputs(self) -> None:
        with TemporaryDirectory() as workspace:
            output_file = Path(workspace) / "github_output"
            report = Report()
            report.done(Path("f1"), black.Changed.NO)
            report.write_github_outputs(output_file)
            content = output_file.read_text(encoding="utf-8")
            self.assertIn("is_formatted=false\n", content)
            self.assertIn("change_count=0\n", content)
            self.assertIn("same_count=1\n", content)
            self.assertIn("failure_count=0\n", content)

            output_file.unlink()
            report_quiet = Report(quiet=True)
            report_quiet.done(Path("f2"), black.Changed.YES)
            report_quiet.write_github_outputs(output_file)
            content_quiet = output_file.read_text(encoding="utf-8")
            self.assertIn("is_formatted=true\n", content_quiet)
            self.assertIn("change_count=1\n", content_quiet)

    def test_github_output_in_cli(self) -> None:
        with TemporaryDirectory() as workspace:
            output_file = Path(workspace) / "github_output"
            src = Path(workspace) / "test.py"
            src.write_text("x = 1\n", encoding="utf-8")
            with patch.dict(os.environ, {"GITHUB_OUTPUT": str(output_file)}):
                self.invokeBlack([str(src)])
            content = output_file.read_text(encoding="utf-8")
            self.assertIn("is_formatted=false\n", content)

            output_file.unlink()
            src.write_text("x =   1\n", encoding="utf-8")
            with patch.dict(os.environ, {"GITHUB_OUTPUT": str(output_file)}):
                self.invokeBlack([str(src), "--quiet"])
            content = output_file.read_text(encoding="utf-8")
            self.assertIn("is_formatted=true\n", content)

            output_file.unlink()
            src.write_text("x =   1\n", encoding="utf-8")
            with patch.dict(os.environ, {"GITHUB_OUTPUT": str(output_file)}):
                self.invokeBlack([str(src), "--check"], exit_code=1)
            content = output_file.read_text(encoding="utf-8")
            self.assertIn("is_formatted=true\n", content)

    def test_report_normal(self) -> None:
        report = black.Report()
        out_lines = []
        err_lines = []

        def out(msg: str, **kwargs: Any) -> None:
            out_lines.append(msg)

        def err(msg: str, **kwargs: Any) -> None:
            err_lines.append(msg)

        with patch("black.output._out", out), patch("black.output._err", err):
            report.done(Path("f1"), black.Changed.NO)
            self.assertEqual(len(out_lines), 0)
            self.assertEqual(len(err_lines), 0)
            self.assertEqual(unstyle(str(report)), "1 file left unchanged.")
            self.assertEqual(report.return_code, 0)
            report.done(Path("f2"), black.Changed.YES)
            self.assertEqual(len(out_lines), 1)
            self.assertEqual(len(err_lines), 0)
            self.assertEqual(out_lines[-1], "reformatted f2")
            self.assertEqual(
                unstyle(str(report)), "1 file reformatted, 1 file left unchanged."
            )
            report.done(Path("f3"), black.Changed.CACHED)
            self.assertEqual(len(out_lines), 1)
            self.assertEqual(len(err_lines), 0)
            self.assertEqual(out_lines[-1], "reformatted f2")
            self.assertEqual(
                unstyle(str(report)), "1 file reformatted, 2 files left unchanged."
            )
            self.assertEqual(report.return_code, 0)
            report.check = True
            self.assertEqual(report.return_code, 1)
            report.check = False
            report.failed(Path("e1"), Exception("boom"))
            self.assertEqual(len(out_lines), 1)
            self.assertEqual(len(err_lines), 1)
            self.assertEqual(err_lines[-1], "error: cannot format e1: boom")
            self.assertEqual(
                unstyle(str(report)),
                "1 file reformatted, 2 files left unchanged, 1 file failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.done(Path("f3"), black.Changed.YES)
            self.assertEqual(len(out_lines), 2)
            self.assertEqual(len(err_lines), 1)
            self.assertEqual(out_lines[-1], "reformatted f3")
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 2 files left unchanged, 1 file failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.failed(Path("e2"), Exception("boom"))
            self.assertEqual(len(out_lines), 2)
            self.assertEqual(len(err_lines), 2)
            self.assertEqual(err_lines[-1], "error: cannot format e2: boom")
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 2 files left unchanged, 2 files failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.path_ignored(Path("wat"), "no match")
            self.assertEqual(len(out_lines), 2)
            self.assertEqual(len(err_lines), 2)
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 2 files left unchanged, 2 files failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.done(Path("f4"), black.Changed.NO)
            self.assertEqual(len(out_lines), 2)
            self.assertEqual(len(err_lines), 2)
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 3 files left unchanged, 2 files failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.check = True
            self.assertEqual(
                unstyle(str(report)),
                "2 files would be reformatted, 3 files would be left unchanged, 2"
                " files would fail to reformat.",
            )
            report.check = False
            report.diff = True
            self.assertEqual(
                unstyle(str(report)),
                "2 files would be reformatted, 3 files would be left unchanged, 2"
                " files would fail to reformat.",
            )

    def test_report_respects_no_color(self) -> None:
        report = Report()
        report.done(Path("f1"), black.Changed.YES)
        with patch.dict(os.environ, {"NO_COLOR": "1"}):
            output = str(report)
        self.assertEqual(output, unstyle(output))

    def test_lib2to3_parse(self) -> None:
        with self.assertRaises(black.InvalidInput) as exc_info:
            black.lib2to3_parse("invalid syntax")
        error = exc_info.exception
        restored_error = pickle.loads(pickle.dumps(error))
        self.assertEqual((error.lineno, error.column), (1, 8))
        self.assertEqual(str(restored_error), str(error))
        self.assertEqual(
            (error.lineno, error.column),
            (restored_error.lineno, restored_error.column),
        )

        straddling = "x + y"
        black.lib2to3_parse(straddling)
        black.lib2to3_parse(straddling, {TargetVersion.PY36})

        py2_only = "print x"
        with self.assertRaises(black.InvalidInput):
            black.lib2to3_parse(py2_only, {TargetVersion.PY36})

        py3_only = "exec(x, end=y)"
        black.lib2to3_parse(py3_only)
        black.lib2to3_parse(py3_only, {TargetVersion.PY36})

    def test_get_features_used_decorator(self) -> None:
        # Test the feature detection of new decorator syntax
        # since this makes some test cases of test_get_features_used()
        # fails if it fails, this is tested first so that a useful case
        # is identified
        simples, relaxed = read_data("miscellaneous", "decorators")
        # skip explanation comments at the top of the file
        for simple_test in simples.split("##")[1:]:
            node = black.lib2to3_parse(simple_test)
            decorator = str(node.children[0].children[0]).strip()
            self.assertNotIn(
                Feature.RELAXED_DECORATORS,
                black.get_features_used(node),
                msg=(
                    f"decorator '{decorator}' follows python<=3.8 syntax"
                    "but is detected as 3.9+"
                    # f"The full node is\n{node!r}"
                ),
            )
        # skip the '# output' comment at the top of the output part
        for relaxed_test in relaxed.split("##")[1:]:
            node = black.lib2to3_parse(relaxed_test)
            decorator = str(node.children[0].children[0]).strip()
            self.assertIn(
                Feature.RELAXED_DECORATORS,
                black.get_features_used(node),
                msg=(
                    f"decorator '{decorator}' uses python3.9+ syntax"
                    "but is detected as python<=3.8"
                    # f"The full node is\n{node!r}"
                ),
            )

    def test_get_features_used(self) -> None:
        self.check_features_used("def f(*, arg): ...\n", set())
        self.check_features_used(
            "def f(*, arg,): ...\n", {Feature.TRAILING_COMMA_IN_DEF}
        )
        self.check_features_used("f(*arg,)\n", {Feature.TRAILING_COMMA_IN_CALL})
        self.check_features_used("def f(*, arg): f'string'\n", {Feature.F_STRINGS})
        self.check_features_used("123_456\n", {Feature.NUMERIC_UNDERSCORES})
        self.check_features_used("123456\n", set())

        source, expected = read_data("cases", "function")
        expected_features = {
            Feature.TRAILING_COMMA_IN_CALL,
            Feature.TRAILING_COMMA_IN_DEF,
            Feature.F_STRINGS,
        }
        self.check_features_used(source, expected_features)
        self.check_features_used(expected, expected_features)

        source, expected = read_data("cases", "expression")
        self.check_features_used(source, set())
        self.check_features_used(expected, set())

        self.check_features_used("lambda a, /, b: ...\n", {Feature.POS_ONLY_ARGUMENTS})
        self.check_features_used("def fn(a, /, b): ...", {Feature.POS_ONLY_ARGUMENTS})

        self.check_features_used("def fn(): yield a, b", set())
        self.check_features_used("def fn(): return a, b", set())
        self.check_features_used("def fn(): yield *b, c", {Feature.UNPACKING_ON_FLOW})
        self.check_features_used(
            "def fn(): return a, *b, c", {Feature.UNPACKING_ON_FLOW}
        )
        self.check_features_used("x = a, *b, c", set())

        self.check_features_used("x: Any = regular", set())
        self.check_features_used("x: Any = (regular, regular)", set())
        self.check_features_used("x: Any = Complex(Type(1))[something]", set())
        self.check_features_used(
            "x: Tuple[int, ...] = a, b, c", {Feature.ANN_ASSIGN_EXTENDED_RHS}
        )

        self.check_features_used("try: pass\nexcept Something: pass", set())
        self.check_features_used("try: pass\nexcept (*Something,): pass", set())
        self.check_features_used(
            "try: pass\nexcept *Group: pass", {Feature.EXCEPT_STAR}
        )

        self.check_features_used("a[*b]", {Feature.VARIADIC_GENERICS})
        self.check_features_used("a[x, *y(), z] = t", {Feature.VARIADIC_GENERICS})
        self.check_features_used("a[*b or c]", {Feature.VARIADIC_GENERICS})
        self.check_features_used("a[x, *y if y else z]", {Feature.VARIADIC_GENERICS})
        self.check_features_used("def fn(*args: *T): pass", {Feature.VARIADIC_GENERICS})
        self.check_features_used(
            "def fn(*args: *tuple[*T]): pass", {Feature.VARIADIC_GENERICS}
        )

        self.check_features_used("with a: pass", set())
        self.check_features_used("with a, b: pass", set())
        self.check_features_used("with a as b: pass", set())
        self.check_features_used("with a as b, c as d: pass", set())
        self.check_features_used("with (a): pass", set())
        self.check_features_used("with (a, b): pass", set())
        self.check_features_used("with (a, b) as (c, d): pass", set())
        self.check_features_used(
            "with (a as b): pass", {Feature.PARENTHESIZED_CONTEXT_MANAGERS}
        )
        self.check_features_used(
            "with ((a as b)): pass", {Feature.PARENTHESIZED_CONTEXT_MANAGERS}
        )
        self.check_features_used(
            "with (a, b as c): pass", {Feature.PARENTHESIZED_CONTEXT_MANAGERS}
        )
        self.check_features_used(
            "with (a, (b as c)): pass", {Feature.PARENTHESIZED_CONTEXT_MANAGERS}
        )
        self.check_features_used(
            "with ((a, ((b as c)))): pass", {Feature.PARENTHESIZED_CONTEXT_MANAGERS}
        )
        self.check_features_used(
            "x = t'foo {f'bar'}'", {Feature.T_STRINGS, Feature.F_STRINGS}
        )

    def check_features_used(self, source: str, expected: set[Feature]) -> None:
        node = black.lib2to3_parse(source)
        actual = black.get_features_used(node)
        msg = f"Expected {expected} but got {actual} for {source!r}"
        try:
            self.assertEqual(actual, expected, msg=msg)
        except AssertionError:
            DebugVisitor.show(node)
            raise

    def test_get_features_used_for_future_flags(self) -> None:
        for src, features in [
            ("from __future__ import annotations", {Feature.FUTURE_ANNOTATIONS}),
            (
                "from __future__ import (other, annotations)",
                {Feature.FUTURE_ANNOTATIONS},
            ),
            ("a = 1 + 2\nfrom something import annotations", set()),
            ("from __future__ import x, y", set()),
        ]:
            with self.subTest(src=src, features=sorted(f.value for f in features)):
                node = black.lib2to3_parse(src)
                future_imports = black.get_future_imports(node)
                self.assertEqual(
                    black.get_features_used(node, future_imports=future_imports),
                    features,
                )

    def test_get_future_imports(self) -> None:
        node = black.lib2to3_parse("\n")
        self.assertEqual(set(), black.get_future_imports(node))
        node = black.lib2to3_parse("from __future__ import black\n")
        self.assertEqual({"black"}, black.get_future_imports(node))
        node = black.lib2to3_parse("from __future__ import multiple, imports\n")
        self.assertEqual({"multiple", "imports"}, black.get_future_imports(node))
        node = black.lib2to3_parse("from __future__ import (parenthesized, imports)\n")
        self.assertEqual({"parenthesized", "imports"}, black.get_future_imports(node))
        node = black.lib2to3_parse(
            "from __future__ import multiple\nfrom __future__ import imports\n"
        )
        self.assertEqual({"multiple", "imports"}, black.get_future_imports(node))
        node = black.lib2to3_parse("# comment\nfrom __future__ import black\n")
        self.assertEqual({"black"}, black.get_future_imports(node))
        node = black.lib2to3_parse('"""docstring"""\nfrom __future__ import black\n')
        self.assertEqual({"black"}, black.get_future_imports(node))
        node = black.lib2to3_parse("some(other, code)\nfrom __future__ import black\n")
        self.assertEqual(set(), black.get_future_imports(node))
        node = black.lib2to3_parse("from some.module import black\n")
        self.assertEqual(set(), black.get_future_imports(node))
        node = black.lib2to3_parse(
            "from __future__ import unicode_literals as _unicode_literals"
        )
        self.assertEqual({"unicode_literals"}, black.get_future_imports(node))
        node = black.lib2to3_parse(
            "from __future__ import unicode_literals as _lol, print"
        )
        self.assertEqual({"unicode_literals", "print"}, black.get_future_imports(node))

    @pytest.mark.incompatible_with_mypyc
    def test_debug_visitor(self) -> None:
        source, _ = read_data("miscellaneous", "debug_visitor")
        expected, _ = read_data("miscellaneous", "debug_visitor.out")
        out_lines = []
        err_lines = []

        def out(msg: str, **kwargs: Any) -> None:
            out_lines.append(msg)

        def err(msg: str, **kwargs: Any) -> None:
            err_lines.append(msg)

        with patch("black.debug.out", out):
            DebugVisitor.show(source)
        actual = "\n".join(out_lines) + "\n"
        log_name = ""
        if expected != actual:
            log_name = black.dump_to_file(*out_lines)
        self.assertEqual(
            expected,
            actual,
            f"AST print out is different. Actual version dumped to {log_name}",
        )

    def test_format_file_contents(self) -> None:
        mode = DEFAULT_MODE
        empty = ""
        with self.assertRaises(black.NothingChanged):
            black.format_file_contents(empty, mode=mode, fast=False)
        just_nl = "\n"
        with self.assertRaises(black.NothingChanged):
            black.format_file_contents(just_nl, mode=mode, fast=False)
        same = "j = [1, 2, 3]\n"
        with self.assertRaises(black.NothingChanged):
            black.format_file_contents(same, mode=mode, fast=False)
        different = "j = [1,2,3]"
        expected = same
        actual = black.format_file_contents(different, mode=mode, fast=False)
        self.assertEqual(expected, actual)
        invalid = "return if you can"
        with self.assertRaises(black.InvalidInput) as e:
            black.format_file_contents(invalid, mode=mode, fast=False)
        self.assertEqual(
            str(e.exception),
            "cannot parse: 1:7\n"
            "    return if you can\n"
            "          ^\n"
            "ParseError: bad input",
        )
        just_crlf = "\r\n"
        with self.assertRaises(black.NothingChanged):
            black.format_file_contents(just_crlf, mode=mode, fast=False)
        just_whitespace_nl = "\n\t\n \n\t \n \t\n\n"
        actual = black.format_file_contents(just_whitespace_nl, mode=mode, fast=False)
        self.assertEqual("\n", actual)
        just_whitespace_crlf = "\r\n\t\r\n \r\n\t \r\n \t\r\n\r\n"
        actual = black.format_file_contents(just_whitespace_crlf, mode=mode, fast=False)
        self.assertEqual("\r\n", actual)

    def test_endmarker(self) -> None:
        n = black.lib2to3_parse("\n")
        self.assertEqual(n.type, black.syms.file_input)
        self.assertEqual(len(n.children), 1)
        self.assertEqual(n.children[0].type, black.token.ENDMARKER)

    @patch("tests.conftest.PRINT_FULL_TREE", True)
    @patch("tests.conftest.PRINT_TREE_DIFF", False)
    @pytest.mark.incompatible_with_mypyc
    def test_assertFormatEqual_print_full_tree(self) -> None:
        out_lines = []
        err_lines = []

        def out(msg: str, **kwargs: Any) -> None:
            out_lines.append(msg)

        def err(msg: str, **kwargs: Any) -> None:
            err_lines.append(msg)

        with patch("black.output._out", out), patch("black.output._err", err):
            with self.assertRaises(AssertionError):
                self.assertFormatEqual("j = [1, 2, 3]", "j = [1, 2, 3,]")

        out_str = "".join(out_lines)
        self.assertIn("Expected tree:", out_str)
        self.assertIn("Actual tree:", out_str)
        self.assertEqual("".join(err_lines), "")

    @patch("tests.conftest.PRINT_FULL_TREE", False)
    @patch("tests.conftest.PRINT_TREE_DIFF", True)
    @pytest.mark.incompatible_with_mypyc
    def test_assertFormatEqual_print_tree_diff(self) -> None:
        out_lines = []
        err_lines = []

        def out(msg: str, **kwargs: Any) -> None:
            out_lines.append(msg)

        def err(msg: str, **kwargs: Any) -> None:
            err_lines.append(msg)

        with patch("black.output._out", out), patch("black.output._err", err):
            with self.assertRaises(AssertionError):
                self.assertFormatEqual("j = [1, 2, 3]\n", "j = [1, 2, 3,]\n")

        out_str = "".join(out_lines)
        self.assertIn("Tree Diff:", out_str)
        self.assertIn("+          COMMA", out_str)
        self.assertIn("+ ','", out_str)
        self.assertEqual("".join(err_lines), "")

    @event_loop()
    @patch("concurrent.futures.ProcessPoolExecutor", MagicMock(side_effect=OSError))
    def test_works_in_mono_process_only_environment(self) -> None:
        with cache_dir() as workspace:
            for f in [
                (workspace / "one.py").resolve(),
                (workspace / "two.py").resolve(),
            ]:
                f.write_text('print("hello")\n', encoding="utf-8")
            self.invokeBlack([str(workspace)])

    @event_loop()
    def test_invalid_black_num_workers(self) -> None:
        for workers in ["abc", "0", "-1"]:
            with (
                cache_dir() as workspace,
                patch.dict(os.environ, {"BLACK_NUM_WORKERS": workers}),
            ):
                for f in [
                    (workspace / "one.py").resolve(),
                    (workspace / "two.py").resolve(),
                ]:
                    f.write_text('print("hello")\n', encoding="utf-8")

                result = BlackRunner().invoke(black.main, [str(workspace)])

            assert result.exit_code == 2
            assert result.exception is not None
            assert "BLACK_NUM_WORKERS" in result.stderr
            assert "Traceback" not in result.stderr

    @event_loop()
    def test_check_diff_use_together(self) -> None:
        with cache_dir():
            # Files which will be reformatted.
            src1 = get_case_path("miscellaneous", "string_quotes")
            self.invokeBlack([str(src1), "--diff", "--check"], exit_code=1)
            # Files which will not be reformatted.
            src2 = get_case_path("cases", "composition")
            self.invokeBlack([str(src2), "--diff", "--check"])
            # Multi file command.
            self.invokeBlack([str(src1), str(src2), "--diff", "--check"], exit_code=1)

    def test_no_src_fails(self) -> None:
        with cache_dir():
            self.invokeBlack([], exit_code=1)

    def test_src_and_code_fails(self) -> None:
        with cache_dir():
            self.invokeBlack([".", "-c", "0"], exit_code=1)

    def test_broken_symlink(self) -> None:
        with cache_dir() as workspace:
            symlink = workspace / "broken_link.py"
            try:
                symlink.symlink_to("nonexistent.py")
            except (OSError, NotImplementedError) as e:
                self.skipTest(f"Can't create symlinks: {e}")
            self.invokeBlack([str(workspace.resolve())])

    def test_single_file_force_pyi(self) -> None:
        pyi_mode = replace(DEFAULT_MODE, is_pyi=True)
        contents, expected = read_data("miscellaneous", "force_pyi")
        with cache_dir() as workspace:
            path = (workspace / "file.py").resolve()
            path.write_text(contents, encoding="utf-8")
            self.invokeBlack([str(path), "--pyi"])
            actual = path.read_text(encoding="utf-8")
            # verify cache with --pyi is separate
            pyi_cache = black.Cache.read(pyi_mode, workspace)
            assert not pyi_cache.is_changed(path)
            normal_cache = black.Cache.read(DEFAULT_MODE, workspace)
            assert normal_cache.is_changed(path)
        self.assertFormatEqual(expected, actual)
        black.assert_equivalent(contents, actual)
        black.assert_stable(contents, actual, pyi_mode)

    @event_loop()
    def test_multi_file_force_pyi(self) -> None:
        reg_mode = DEFAULT_MODE
        pyi_mode = replace(DEFAULT_MODE, is_pyi=True)
        contents, expected = read_data("miscellaneous", "force_pyi")
        with cache_dir() as workspace:
            paths = [
                (workspace / "file1.py").resolve(),
                (workspace / "file2.py").resolve(),
            ]
            for path in paths:
                path.write_text(contents, encoding="utf-8")
            self.invokeBlack([str(p) for p in paths] + ["--pyi"])
            for path in paths:
                actual = path.read_text(encoding="utf-8")
                self.assertEqual(actual, expected)
            # verify cache with --pyi is separate
            pyi_cache = black.Cache.read(pyi_mode, workspace)
            normal_cache = black.Cache.read(reg_mode, workspace)
            for path in paths:
                assert not pyi_cache.is_changed(path)
                assert normal_cache.is_changed(path)

    def test_pipe_force_pyi(self) -> None:
        source, expected = read_data("miscellaneous", "force_pyi")
        result = BlackRunner().invoke(
            black.main, ["-", "-q", "--pyi"], input=BytesIO(source.encode("utf-8"))
        )
        self.assertEqual(result.exit_code, 0)
        actual = result.output
        self.assertFormatEqual(actual, expected)

    def test_single_file_force_py36(self) -> None:
        reg_mode = DEFAULT_MODE
        py36_mode = replace(DEFAULT_MODE, target_versions=PY36_VERSIONS)
        source, expected = read_data("miscellaneous", "force_py36")
        with cache_dir() as workspace:
            path = (workspace / "file.py").resolve()
            path.write_text(source, encoding="utf-8")
            self.invokeBlack([str(path), *PY36_ARGS])
            actual = path.read_text(encoding="utf-8")
            # verify cache with --target-version is separate
            py36_cache = black.Cache.read(py36_mode, workspace)
            assert not py36_cache.is_changed(path)
            normal_cache = black.Cache.read(reg_mode, workspace)
            assert normal_cache.is_changed(path)
        self.assertEqual(actual, expected)

    @event_loop()
    def test_multi_file_force_py36(self) -> None:
        reg_mode = DEFAULT_MODE
        py36_mode = replace(DEFAULT_MODE, target_versions=PY36_VERSIONS)
        source, expected = read_data("miscellaneous", "force_py36")
        with cache_dir() as workspace:
            paths = [
                (workspace / "file1.py").resolve(),
                (workspace / "file2.py").resolve(),
            ]
            for path in paths:
                path.write_text(source, encoding="utf-8")
            self.invokeBlack([str(p) for p in paths] + PY36_ARGS)
            for path in paths:
                actual = path.read_text(encoding="utf-8")
                self.assertEqual(actual, expected)
            # verify cache with --target-version is separate
            pyi_cache = black.Cache.read(py36_mode, workspace)
            normal_cache = black.Cache.read(reg_mode, workspace)
            for path in paths:
                assert not pyi_cache.is_changed(path)
                assert normal_cache.is_changed(path)

    def test_pipe_force_py36(self) -> None:
        source, expected = read_data("miscellaneous", "force_py36")
        result = BlackRunner().invoke(
            black.main,
            ["-", "-q", "--target-version=py36"],
            input=BytesIO(source.encode("utf-8")),
        )
        self.assertEqual(result.exit_code, 0)
        actual = result.output
        self.assertFormatEqual(actual, expected)

    @pytest.mark.incompatible_with_mypyc
    def test_reformat_one_with_stdin(self) -> None:
        with patch(
            "black.format_stdin_to_stdout",
            return_value=lambda *args, **kwargs: black.Changed.YES,
        ) as fsts:
            report = MagicMock()
            path = Path("-")
            black.reformat_one(
                path,
                fast=True,
                write_back=black.WriteBack.YES,
                mode=DEFAULT_MODE,
                report=report,
            )
            fsts.assert_called_once()
            report.done.assert_called_with(path, black.Changed.YES)

    @pytest.mark.incompatible_with_mypyc
    def test_reformat_one_with_stdin_filename(self) -> None:
        with patch(
            "black.format_stdin_to_stdout",
            return_value=lambda *args, **kwargs: black.Changed.YES,
        ) as fsts:
            report = MagicMock()
            p = "foo.py"
            path = Path(f"__BLACK_STDIN_FILENAME__{p}")
            expected = Path(p)
            black.reformat_one(
                path,
                fast=True,
                write_back=black.WriteBack.YES,
                mode=DEFAULT_MODE,
                report=report,
            )
            fsts.assert_called_once_with(
                fast=True, write_back=black.WriteBack.YES, mode=DEFAULT_MODE, lines=()
            )
            # __BLACK_STDIN_FILENAME__ should have been stripped
            report.done.assert_called_with(expected, black.Changed.YES)

    @pytest.mark.incompatible_with_mypyc
    def test_reformat_one_with_stdin_filename_pyi(self) -> None:
        with patch(
            "black.format_stdin_to_stdout",
            return_value=lambda *args, **kwargs: black.Changed.YES,
        ) as fsts:
            report = MagicMock()
            p = "foo.pyi"
            path = Path(f"__BLACK_STDIN_FILENAME__{p}")
            expected = Path(p)
            black.reformat_one(
                path,
                fast=True,
                write_back=black.WriteBack.YES,
                mode=DEFAULT_MODE,
                report=report,
            )
            fsts.assert_called_once_with(
                fast=True,
                write_back=black.WriteBack.YES,
                mode=replace(DEFAULT_MODE, is_pyi=True),
                lines=(),
            )
            # __BLACK_STDIN_FILENAME__ should have been stripped
            report.done.assert_called_with(expected, black.Changed.YES)

    @pytest.mark.incompatible_with_mypyc
    def test_reformat_one_with_stdin_filename_ipynb(self) -> None:
        with patch(
            "black.format_stdin_to_stdout",
            return_value=lambda *args, **kwargs: black.Changed.YES,
        ) as fsts:
            report = MagicMock()
            p = "foo.ipynb"
            path = Path(f"__BLACK_STDIN_FILENAME__{p}")
            expected = Path(p)
            black.reformat_one(
                path,
                fast=True,
                write_back=black.WriteBack.YES,
                mode=DEFAULT_MODE,
                report=report,
            )
            fsts.assert_called_once_with(
                fast=True,
                write_back=black.WriteBack.YES,
                mode=replace(DEFAULT_MODE, is_ipynb=True),
                lines=(),
            )
            # __BLACK_STDIN_FILENAME__ should have been stripped
            report.done.assert_called_with(expected, black.Changed.YES)

    @pytest.mark.incompatible_with_mypyc
    def test_reformat_one_with_stdin_and_existing_path(self) -> None:
        with patch(
            "black.format_stdin_to_stdout",
            return_value=lambda *args, **kwargs: black.Changed.YES,
        ) as fsts:
            report = MagicMock()
            # Even with an existing file, since we are forcing stdin, black
            # should output to stdout and not modify the file inplace
            p = THIS_DIR / "data" / "cases" / "collections.py"
            # Make sure is_file actually returns True
            self.assertTrue(p.is_file())
            path = Path(f"__BLACK_STDIN_FILENAME__{p}")
            expected = Path(p)
            black.reformat_one(
                path,
                fast=True,
                write_back=black.WriteBack.YES,
                mode=DEFAULT_MODE,
                report=report,
            )
            fsts.assert_called_once()
            # __BLACK_STDIN_FILENAME__ should have been stripped
            report.done.assert_called_with(expected, black.Changed.YES)

    def test_reformat_one_with_stdin_empty(self) -> None:
        cases = [
            ("", ""),
            ("\n", "\n"),
            ("\r\n", "\r\n"),
            (" \t", ""),
            (" \t\n\t ", "\n"),
            (" \t\r\n\t ", "\r\n"),
        ]

        def _new_wrapper(
            output: io.StringIO, io_TextIOWrapper: type[io.TextIOWrapper]
        ) -> Callable[[Any, Any], io.StringIO | io.TextIOWrapper]:
            def get_output(*args: Any, **kwargs: Any) -> io.StringIO | io.TextIOWrapper:
                if args == (sys.stdout.buffer,):
                    # It's `format_stdin_to_stdout()` calling `io.TextIOWrapper()`,
                    # return our mock object.
                    return output
                # It's something else (i.e. `decode_bytes()`) calling
                # `io.TextIOWrapper()`, pass through to the original implementation.
                # See discussion in https://github.com/psf/black/pull/2489
                return io_TextIOWrapper(*args, **kwargs)

            return get_output

        for content, expected in cases:
            output = io.StringIO()
            io_TextIOWrapper = io.TextIOWrapper

            with patch("io.TextIOWrapper", _new_wrapper(output, io_TextIOWrapper)):
                try:
                    black.format_stdin_to_stdout(
                        fast=True,
                        content=content,
                        write_back=black.WriteBack.YES,
                        mode=DEFAULT_MODE,
                    )
                except io.UnsupportedOperation:
                    pass  # StringIO does not support detach
                assert (
                    output.getvalue() == expected
                ), f"incorrect formatting of {repr(content)}"

    def test_format_stdin_to_stdout_without_buffer(self) -> None:
        # Text streams aren't required to expose `.buffer` (e.g. ipykernel's
        # OutStream in Jupyter), see #2516.
        src = "print ( 'hello' )"
        for write_back, expected in (
            (black.WriteBack.YES, 'print("hello")\n'),
            (black.WriteBack.CHECK, ""),
            (black.WriteBack.NO, ""),
        ):
            output = io.StringIO()
            assert not hasattr(output, "buffer")
            with patch("sys.stdout", output):
                changed = black.format_stdin_to_stdout(
                    fast=True, content=src, write_back=write_back, mode=DEFAULT_MODE
                )
            self.assertTrue(changed)
            self.assertEqual(output.getvalue(), expected)
            self.assertFalse(output.closed)

        for write_back in (black.WriteBack.DIFF, black.WriteBack.COLOR_DIFF):
            output = io.StringIO()
            with patch("sys.stdout", output):
                black.format_stdin_to_stdout(
                    fast=True, content=src, write_back=write_back, mode=DEFAULT_MODE
                )
            actual = unstyle(output.getvalue())
            self.assertIn("-print ( 'hello' )\n", actual)
            self.assertIn('+print("hello")\n', actual)
            self.assertFalse(output.closed)

    def test_reformat_code_without_stdout_buffer(self) -> None:
        output = io.StringIO()
        report = MagicMock()
        with patch("sys.stdout", output):
            black.reformat_code(
                "x = ( 1 )",
                fast=True,
                write_back=black.WriteBack.YES,
                mode=DEFAULT_MODE,
                report=report,
            )
        self.assertEqual(output.getvalue(), "x = 1\n")
        report.failed.assert_not_called()

    def test_format_file_in_place_diff_without_stdout_buffer(self) -> None:
        for nl in ("\n", "\r\n"):
            with TemporaryDirectory() as workspace:
                test_file = Path(workspace) / "test.py"
                test_file.write_bytes(f"x = ( 1 ){nl}".encode())
                output = io.StringIO(newline="")
                with patch("sys.stdout", output):
                    changed = black.format_file_in_place(
                        test_file,
                        fast=True,
                        mode=DEFAULT_MODE,
                        write_back=black.WriteBack.DIFF,
                    )
                self.assertTrue(changed)
                actual = output.getvalue()
                self.assertIn(f"-x = ( 1 ){nl}", actual)
                self.assertIn(f"+x = 1{nl}", actual)
                if nl == "\n":
                    self.assertNotIn("\r\n", actual)
                self.assertFalse(output.closed)
                # The file itself is left untouched.
                self.assertEqual(test_file.read_bytes(), f"x = ( 1 ){nl}".encode())

    def test_cli_unstable(self) -> None:
        self.invokeBlack(["--unstable", "-c", "0"], exit_code=0)
        self.invokeBlack(["--preview", "-c", "0"], exit_code=0)
        # Must also pass --preview
        self.invokeBlack(
            ["--enable-unstable-feature", "string_processing", "-c", "0"], exit_code=1
        )
        self.invokeBlack(
            ["--preview", "--enable-unstable-feature", "string_processing", "-c", "0"],
            exit_code=0,
        )
        self.invokeBlack(
            ["--unstable", "--enable-unstable-feature", "string_processing", "-c", "0"],
            exit_code=0,
        )

    def test_invalid_cli_regex(self) -> None:
        for option in ["--include", "--exclude", "--extend-exclude", "--force-exclude"]:
            self.invokeBlack(["-", option, "**()(!!*)"], exit_code=2)

    def test_required_version_matches_version(self) -> None:
        self.invokeBlack(
            ["--required-version", black.__version__, "-c", "0"],
            exit_code=0,
            ignore_config=True,
        )

    def test_required_version_matches_partial_version(self) -> None:
        self.invokeBlack(
            ["--required-version", black.__version__.split(".")[0], "-c", "0"],
            exit_code=0,
            ignore_config=True,
        )

    def test_required_version_does_not_match_on_minor_version(self) -> None:
        self.invokeBlack(
            ["--required-version", black.__version__.split(".")[0] + ".999", "-c", "0"],
            exit_code=1,
            ignore_config=True,
        )

    def test_required_version_does_not_match_version(self) -> None:
        result = BlackRunner().invoke(
            black.main,
            ["--required-version", "20.99b", "-c", "0"],
        )
        self.assertEqual(result.exit_code, 1)
        self.assertIn("required version", result.stderr)

    def test_preserves_line_endings(self) -> None:
        with TemporaryDirectory() as workspace:
            test_file = Path(workspace) / "test.py"
            for nl in ["\n", "\r\n"]:
                contents = nl.join(["def f(  ):", "    pass"])
                test_file.write_bytes(contents.encode())
                ff(test_file, write_back=black.WriteBack.YES)
                updated_contents: bytes = test_file.read_bytes()
                self.assertIn(nl.encode(), updated_contents)
                if nl == "\n":
                    self.assertNotIn(b"\r\n", updated_contents)

    def test_preserves_line_endings_via_stdin(self) -> None:
        for nl in ["\n", "\r\n"]:
            contents = nl.join(["def f(  ):", "    pass"])
            runner = BlackRunner()
            result = runner.invoke(
                black.main, ["-", "--fast"], input=BytesIO(contents.encode("utf-8"))
            )
            self.assertEqual(result.exit_code, 0)
            output = result.stdout_bytes
            self.assertIn(nl.encode("utf-8"), output)
            if nl == "\n":
                self.assertNotIn(b"\r\n", output)

    def test_preserves_line_endings_via_stdin_when_echoing_the_source(self) -> None:
        # Black writes the source back to stdout when it cannot format it, so a
        # formatting pipeline does not lose the file. That happens through the same
        # trailing-newline fixup as a successful run, which must add "\n" and not
        # the detected "\r\n" (the stream translates "\n" itself).
        contents = b"def f(:\r\n    pass"
        result = BlackRunner().invoke(black.main, ["-"], input=BytesIO(contents))
        self.assertEqual(result.exit_code, 123)
        self.assertEqual(result.stdout_bytes, contents + b"\r\n")

    def test_force_excluded_stdin_is_echoed_unchanged(self) -> None:
        # Content passed through stdin for a file that `--force-exclude` excludes is
        # written back byte for byte, whatever its line endings or encoding.
        args = [
            "--config",
            str(THIS_DIR / "empty.toml"),
            "--force-exclude",
            r"excluded\.py",
            "--stdin-filename",
            "excluded.py",
        ]
        for contents in (
            b"x  =  1\ny = 2\n",
            b"x  =  1\r\ny = 2\r\n",
            b"# -*- coding: latin-1 -*-\ns  =  '\xe9t\xe9'\n",
        ):
            runner = BlackRunner()
            result = runner.invoke(black.main, [*args, "-"], input=BytesIO(contents))
            self.assertEqual(result.exit_code, 0, result.stderr_bytes)
            self.assertEqual(result.stdout_bytes, contents)

        # Like an unchanged file, an excluded one produces no output when checking.
        for options in (["--check"], ["--diff"], ["--check", "--diff"]):
            runner = BlackRunner()
            result = runner.invoke(
                black.main,
                [*args, *options, "-"],
                input=BytesIO(b"x  =  1\n"),
            )
            self.assertEqual(result.exit_code, 0, result.stderr_bytes)
            self.assertEqual(result.stdout_bytes, b"")

    def test_normalize_line_endings(self) -> None:
        with TemporaryDirectory() as workspace:
            test_file = Path(workspace) / "test.py"
            for data, expected in (
                (b"c\r\nc\n ", b"c\r\nc\r\n"),
                (b"l\nl\r\n ", b"l\nl\n"),
            ):
                test_file.write_bytes(data)
                ff(test_file, write_back=black.WriteBack.YES)
                self.assertEqual(test_file.read_bytes(), expected)

    def test_root_logger_not_used_directly(self) -> None:
        def fail(*args: Any, **kwargs: Any) -> None:
            self.fail("Record created with root logger")

        with patch.multiple(
            logging.root,
            debug=fail,
            info=fail,
            warning=fail,
            error=fail,
            critical=fail,
            log=fail,
        ):
            ff(THIS_DIR / "util.py")

    def test_invalid_config_return_code(self) -> None:
        tmp_file = Path(black.dump_to_file())
        try:
            tmp_config = Path(black.dump_to_file())
            tmp_config.unlink()
            args = ["--config", str(tmp_config), str(tmp_file)]
            self.invokeBlack(args, exit_code=2, ignore_config=False)
        finally:
            tmp_file.unlink()

    def test_parse_pyproject_toml(self) -> None:
        test_toml_file = THIS_DIR / "test.toml"
        config = black.parse_pyproject_toml(str(test_toml_file))
        self.assertEqual(config["verbose"], 1)
        self.assertEqual(config["check"], "no")
        self.assertEqual(config["diff"], "y")
        self.assertEqual(config["color"], True)
        self.assertEqual(config["line_length"], 79)
        self.assertEqual(config["target_version"], ["py36", "py37", "py38"])
        self.assertEqual(config["python_cell_magics"], ["custom1", "custom2"])
        self.assertEqual(config["exclude"], r"\.pyi?$")
        self.assertEqual(config["include"], r"\.py?$")

    def test_cli_rejects_non_table_config(self) -> None:
        values = ('["--line-length", "88"]', '"line-length = 88"', "88", "false")
        configs = [(f"[tool]\nblack = {value}\n", "tool.black") for value in values]
        configs.append(("tool = 42\n", "tool"))
        configs.append(("project = 42\n\n[tool.black]\nline-length = 88\n", "project"))
        for contents, key in configs:
            for explicit_config in (True, False):
                with self.subTest(contents=contents, explicit_config=explicit_config):
                    with TemporaryDirectory() as workspace:
                        root = Path(workspace)
                        (root / ".git").mkdir()
                        config = root / "pyproject.toml"
                        config.write_text(contents, encoding="utf-8")
                        source = root / "example.py"
                        source.write_text("x=1\n", encoding="utf-8")
                        args = [str(source)]
                        if explicit_config:
                            args = ["--config", str(config), *args]

                        result = BlackRunner().invoke(
                            black.main, args, catch_exceptions=False
                        )

                        assert result.exit_code == 1
                        assert "Error reading configuration file" in result.stderr
                        assert f"Config key {key} must be a table" in result.stderr
                        assert source.read_text(encoding="utf-8") == "x=1\n"

    def test_cli_skips_non_table_tool_during_config_discovery(self) -> None:
        with TemporaryDirectory() as workspace, change_directory(Path(workspace)):
            Path("pyproject.toml").write_text(
                "[tool.black]\nskip-string-normalization = true\n", encoding="utf-8"
            )
            child = Path("child")
            child.mkdir()
            (child / "pyproject.toml").write_text('tool = "black"\n', encoding="utf-8")
            source = child / "example.py"
            source.write_text("value='hello'\n", encoding="utf-8")

            result = BlackRunner().invoke(
                black.main, [str(source)], catch_exceptions=False
            )

            assert result.exit_code == 0
            assert source.read_text(encoding="utf-8") == "value = 'hello'\n"

    def test_cli_rejects_malformed_pyproject_toml_without_traceback(self) -> None:
        cases: list[tuple[str, bytes]] = [
            ("malformed_black", b"[tool.black\nline-length = 88\n"),
            ("malformed_project", b'[project\nname = "example"\n'),
            ("invalid_utf8", b"# \xff\n"),
        ]
        for label, content in cases:
            for explicit_config in (False, True):
                with (
                    self.subTest(label=label, explicit_config=explicit_config),
                    TemporaryDirectory() as workspace,
                ):
                    root = Path(workspace)
                    config = root / "pyproject.toml"
                    config.write_bytes(content)
                    source = root / "example.py"
                    source.write_text("x=1\n", encoding="utf-8")
                    args = ["--check", str(source)]
                    if explicit_config:
                        args = ["--config", str(config), *args]

                    result = BlackRunner().invoke(
                        black.main, args, catch_exceptions=False
                    )

                    assert result.exit_code == 1
                    assert "Error reading configuration file:" in result.stderr
                    assert "Traceback" not in result.stderr
                    assert source.read_text(encoding="utf-8") == "x=1\n"

    def test_cli_with_explicit_valid_config_ignores_malformed_project_toml(
        self,
    ) -> None:
        with TemporaryDirectory() as workspace:
            root = Path(workspace)
            (root / "pyproject.toml").write_text(
                "[tool.black\nline-length = 88\n", encoding="utf-8"
            )
            valid_config = root / "valid.toml"
            valid_config.write_text(
                "[tool.black]\nline-length = 88\n", encoding="utf-8"
            )
            source = root / "example.py"
            source.write_text("x = 1\n", encoding="utf-8")

            result = BlackRunner().invoke(
                black.main,
                ["--config", str(valid_config), "--check", str(source)],
                catch_exceptions=False,
            )

            assert result.exit_code == 0

    def test_spellcheck_pyproject_toml(self) -> None:
        test_toml_file = THIS_DIR / "data" / "incorrect_spelling.toml"
        result = BlackRunner().invoke(
            black.main,
            [
                "--code=print('hello world')",
                "--verbose",
                f"--config={str(test_toml_file)}",
            ],
        )

        assert (
            r"Invalid config keys detected: 'ine_length', 'target_ersion' (in"
            rf" {test_toml_file})" in result.stderr
        )

    def test_parse_pyproject_toml_project_metadata(self) -> None:
        for test_toml, expected in [
            ("only_black_pyproject.toml", ["py310"]),
            ("only_metadata_pyproject.toml", ["py37", "py38", "py39", "py310"]),
            ("neither_pyproject.toml", None),
            ("both_pyproject.toml", ["py310"]),
        ]:
            test_toml_file = THIS_DIR / "data" / "project_metadata" / test_toml
            config = black.parse_pyproject_toml(str(test_toml_file))
            self.assertEqual(config.get("target_version"), expected)

    def test_infer_target_version(self) -> None:
        for version, expected in [
            ("3.6", [TargetVersion.PY36]),
            ("3.11.0rc1", [TargetVersion.PY311]),
            (
                ">=3.10",
                [
                    TargetVersion.PY310,
                    TargetVersion.PY311,
                    TargetVersion.PY312,
                    TargetVersion.PY313,
                    TargetVersion.PY314,
                    TargetVersion.PY315,
                ],
            ),
            (
                ">=3.10.6",
                [
                    TargetVersion.PY310,
                    TargetVersion.PY311,
                    TargetVersion.PY312,
                    TargetVersion.PY313,
                    TargetVersion.PY314,
                    TargetVersion.PY315,
                ],
            ),
            ("<3.6", [TargetVersion.PY33, TargetVersion.PY34, TargetVersion.PY35]),
            (">3.7,<3.10", [TargetVersion.PY38, TargetVersion.PY39]),
            (
                ">3.7,!=3.8,!=3.9",
                [
                    TargetVersion.PY310,
                    TargetVersion.PY311,
                    TargetVersion.PY312,
                    TargetVersion.PY313,
                    TargetVersion.PY314,
                    TargetVersion.PY315,
                ],
            ),
            (
                "> 3.9.4, != 3.10.3",
                [
                    TargetVersion.PY39,
                    TargetVersion.PY310,
                    TargetVersion.PY311,
                    TargetVersion.PY312,
                    TargetVersion.PY313,
                    TargetVersion.PY314,
                    TargetVersion.PY315,
                ],
            ),
            (
                "!=3.3,!=3.4",
                [
                    TargetVersion.PY35,
                    TargetVersion.PY36,
                    TargetVersion.PY37,
                    TargetVersion.PY38,
                    TargetVersion.PY39,
                    TargetVersion.PY310,
                    TargetVersion.PY311,
                    TargetVersion.PY312,
                    TargetVersion.PY313,
                    TargetVersion.PY314,
                    TargetVersion.PY315,
                ],
            ),
            (
                "==3.*",
                [
                    TargetVersion.PY33,
                    TargetVersion.PY34,
                    TargetVersion.PY35,
                    TargetVersion.PY36,
                    TargetVersion.PY37,
                    TargetVersion.PY38,
                    TargetVersion.PY39,
                    TargetVersion.PY310,
                    TargetVersion.PY311,
                    TargetVersion.PY312,
                    TargetVersion.PY313,
                    TargetVersion.PY314,
                    TargetVersion.PY315,
                ],
            ),
            ("==3.8.*", [TargetVersion.PY38]),
            (None, None),
            ("", None),
            ("invalid", None),
            ("==invalid", None),
            (">3.9,!=invalid", None),
            ("3", None),
            ("3.2", None),
            ("2.7.18", None),
            ("==2.7", None),
            (">3.10,<3.11", None),
        ]:
            test_toml = {"project": {"requires-python": version}}
            result = black.files.infer_target_version(test_toml)
            self.assertEqual(result, expected)

    def test_read_pyproject_toml(self) -> None:
        test_toml_file = THIS_DIR / "test.toml"
        fake_ctx = FakeContext()
        black.read_pyproject_toml(fake_ctx, None, str(test_toml_file))
        config = fake_ctx.default_map
        self.assertEqual(config["verbose"], "1")
        self.assertEqual(config["check"], "no")
        self.assertEqual(config["diff"], "y")
        self.assertEqual(config["color"], "True")
        self.assertEqual(config["line_length"], "79")
        self.assertEqual(config["target_version"], ["py36", "py37", "py38"])
        self.assertEqual(config["exclude"], r"\.pyi?$")
        self.assertEqual(config["include"], r"\.py?$")

    def test_read_pyproject_toml_rejects_non_string_regex_configs(self) -> None:
        for config_key, option_name in [
            ("include", "include"),
            ("force-exclude", "force-exclude"),
        ]:
            with self.subTest(config_key=config_key):
                with TemporaryDirectory() as workspace:
                    config = Path(workspace) / "pyproject.toml"
                    config.write_text(
                        f'[tool.black]\n{config_key} = ["not", "a", "regex"]\n',
                        encoding="utf-8",
                    )

                    fake_ctx = FakeContext()
                    with pytest.raises(click.BadOptionUsage) as exc_info:
                        black.read_pyproject_toml(fake_ctx, None, str(config))

                    assert exc_info.value.option_name == option_name
                    assert "must be a string" in exc_info.value.message

    def test_cli_rejects_non_string_pyproject_regex_configs(self) -> None:
        for config_key in ["include", "force-exclude"]:
            with self.subTest(config_key=config_key):
                with TemporaryDirectory() as workspace:
                    config = Path(workspace) / "pyproject.toml"
                    config.write_text(
                        f'[tool.black]\n{config_key} = ["not", "a", "regex"]\n',
                        encoding="utf-8",
                    )

                    result = BlackRunner().invoke(
                        black.main, ["--config", str(config), "--code", "print(1)"]
                    )

                    assert result.exit_code == 2
                    assert f"Config key {config_key} must be a string" in result.stderr

    def test_read_pyproject_toml_from_stdin(self) -> None:
        with TemporaryDirectory() as workspace:
            root = Path(workspace)

            src_dir = root / "src"
            src_dir.mkdir()

            src_pyproject = src_dir / "pyproject.toml"
            src_pyproject.touch()

            test_toml_content = (THIS_DIR / "test.toml").read_text(encoding="utf-8")
            src_pyproject.write_text(test_toml_content, encoding="utf-8")

            src_python = src_dir / "foo.py"
            src_python.touch()

            fake_ctx = FakeContext()
            fake_ctx.params["src"] = ("-",)
            fake_ctx.params["stdin_filename"] = str(src_python)

            with change_directory(root):
                black.read_pyproject_toml(fake_ctx, None, None)

            config = fake_ctx.default_map
            self.assertEqual(config["verbose"], "1")
            self.assertEqual(config["check"], "no")
            self.assertEqual(config["diff"], "y")
            self.assertEqual(config["color"], "True")
            self.assertEqual(config["line_length"], "79")
            self.assertEqual(config["target_version"], ["py36", "py37", "py38"])
            self.assertEqual(config["exclude"], r"\.pyi?$")
            self.assertEqual(config["include"], r"\.py?$")

    @pytest.mark.incompatible_with_mypyc
    def test_find_project_root(self) -> None:
        with TemporaryDirectory() as workspace:
            root = Path(workspace)
            test_dir = root / "test"
            test_dir.mkdir()

            src_dir = root / "src"
            src_dir.mkdir()

            root_pyproject = root / "pyproject.toml"
            root_pyproject.write_text("[tool.black]", encoding="utf-8")
            src_pyproject = src_dir / "pyproject.toml"
            src_pyproject.write_text("[tool.black]", encoding="utf-8")
            src_python = src_dir / "foo.py"
            src_python.touch()

            self.assertEqual(
                black.find_project_root((src_dir, test_dir)),
                (root.resolve(), "pyproject.toml"),
            )
            self.assertEqual(
                black.find_project_root((src_dir,)),
                (src_dir.resolve(), "pyproject.toml"),
            )
            self.assertEqual(
                black.find_project_root((src_python,)),
                (src_dir.resolve(), "pyproject.toml"),
            )

            with change_directory(test_dir):
                self.assertEqual(
                    black.find_project_root(("-",), stdin_filename="../src/a.py"),
                    (src_dir.resolve(), "pyproject.toml"),
                )

            src_sub = src_dir / "sub"
            src_sub.mkdir()

            src_sub_pyproject = src_sub / "pyproject.toml"
            src_sub_pyproject.touch()  # empty

            src_sub_python = src_sub / "bar.py"

            # we skip src_sub_pyproject since it is missing the [tool.black] section
            self.assertEqual(
                black.find_project_root((src_sub_python,)),
                (src_dir.resolve(), "pyproject.toml"),
            )

    @pytest.mark.incompatible_with_mypyc
    def test_find_project_root_no_common_parent(self) -> None:
        # Absolute vs relative paths share no parents on any platform. That is
        # the same empty-intersection situation as C:\... and D:\... on Windows.
        cases: list[tuple[str, ...]] = [("/work/app/a.py", "tmp/b.py")]
        if sys.platform == "win32":
            cases.append((r"C:\work\app\a.py", r"D:\tmp\b.py"))

        for srcs in cases:
            parents = [set(Path(src).parents) for src in srcs]
            self.assertFalse(set.intersection(*parents))
            with self.subTest(srcs=srcs):
                self.assertEqual(
                    black.files._find_project_root_cached(srcs), (None, None)
                )

        if sys.platform == "win32":
            self.assertEqual(
                black.find_project_root((r"C:\work\app\a.py", r"D:\tmp\b.py")),
                (None, None),
            )

    def test_is_filesystem_root(self) -> None:
        root = Path("/").resolve()
        self.assertTrue(black.files.is_filesystem_root(root))
        self.assertTrue(black.files.is_filesystem_root(Path("/")))
        with TemporaryDirectory() as workspace:
            self.assertFalse(black.files.is_filesystem_root(Path(workspace)))
            self.assertFalse(
                black.files.is_filesystem_root(Path(workspace) / "file.py")
            )

    @pytest.mark.incompatible_with_mypyc
    def test_is_filesystem_root_error_handling(self) -> None:
        with patch.object(Path, "resolve", side_effect=OSError("permission denied")):
            self.assertFalse(black.files.is_filesystem_root(Path("/")))
        with patch.object(Path, "resolve", side_effect=RuntimeError("symlink loop")):
            self.assertFalse(black.files.is_filesystem_root(Path("/")))

    @pytest.mark.incompatible_with_mypyc
    def test_warn_on_reformatting_root(self) -> None:
        runner = BlackRunner()
        root_path = str(Path("/").resolve())
        with patch("black.get_sources", return_value=set()):
            result = runner.invoke(black.main, [root_path])
            self.assertIn(
                "Warning: formatting the filesystem root can affect files outside your"
                " project.",
                result.stderr,
            )
            result_multi = runner.invoke(black.main, [root_path, root_path])
            self.assertEqual(
                result_multi.stderr.count(
                    "Warning: formatting the filesystem root can affect files outside"
                    " your project."
                ),
                1,
            )

        with TemporaryDirectory() as workspace:
            result = runner.invoke(black.main, [workspace])
            self.assertNotIn(
                "Warning: formatting the filesystem root can affect files outside your"
                " project.",
                result.stderr,
            )

        result = runner.invoke(black.main, ["-"], input=b"x = 1\n")
        self.assertNotIn(
            "Warning: formatting the filesystem root can affect files outside your"
            " project.",
            result.stderr,
        )

    @pytest.mark.incompatible_with_mypyc
    @patch("black.files.find_user_pyproject_toml")
    def test_find_pyproject_toml_no_common_parent(
        self, find_user_pyproject_toml: MagicMock
    ) -> None:
        if system() != "Windows":
            return

        with TemporaryDirectory() as workspace:
            user_config = Path(workspace) / "user-pyproject.toml"
            user_config.write_text("[tool.black]", encoding="utf-8")
            find_user_pyproject_toml.return_value = user_config

            # Sources on different drives share no project root, so the
            # project-level config is skipped and the user-level config
            # applies, same as when the project root has no pyproject.toml.
            result = black.files.find_pyproject_toml(
                (r"C:\work\app\a.py", r"D:\tmp\b.py")
            )
            self.assertEqual(result, str(user_config))

    @pytest.mark.incompatible_with_mypyc
    @patch("black.files.find_user_pyproject_toml")
    @patch("black.files.find_project_root")
    @patch("black.find_project_root")
    def test_no_common_parent_warns_and_formats(
        self,
        find_project_root: MagicMock,
        files_find_project_root: MagicMock,
        find_user_pyproject_toml: MagicMock,
    ) -> None:
        find_project_root.return_value = (None, None)
        files_find_project_root.return_value = (None, None)
        find_user_pyproject_toml.return_value = Path("does-not-exist")

        runner = BlackRunner()
        with TemporaryDirectory() as workspace:
            root = Path(workspace)
            project1 = root / "project1"
            project2 = root / "project2"
            project1.mkdir()
            project2.mkdir()
            (project1 / "a.py").write_text("x=1\n", encoding="utf-8")
            (project2 / "b.py").write_text("y=2\n", encoding="utf-8")

            def invoke(args: list[str]) -> tuple[int, str]:
                for path in (project1 / "a.py", project2 / "b.py"):
                    path.write_text("x=1\n", encoding="utf-8")
                result = runner.invoke(
                    black.main,
                    [str(project1), str(project2), *args],
                    catch_exceptions=False,
                )
                return result.exit_code, result.output

            exit_code, output = invoke([])
            assert exit_code == 0, output
            assert "No project root could be identified" in output
            assert "reformatted" in output
            assert "a.py" in output and "b.py" in output

            exit_code, output = invoke(["--quiet"])
            assert exit_code == 0, output
            assert "No project root could be identified" not in output

            exit_code, output = invoke(["--config", str(THIS_DIR / "empty.toml")])
            assert exit_code == 0, output
            assert "No project root could be identified" not in output
            assert "reformatted" in output

    @patch(
        "black.files.find_user_pyproject_toml",
    )
    def test_find_pyproject_toml(self, find_user_pyproject_toml: MagicMock) -> None:
        find_user_pyproject_toml.side_effect = RuntimeError()

        with redirect_stderr(io.StringIO()) as stderr:
            result = black.files.find_pyproject_toml(
                path_search_start=(str(Path.cwd().root),)
            )

        assert result is None
        err = stderr.getvalue()
        assert "Ignoring user configuration" in err

    @patch(
        "black.files.find_user_pyproject_toml",
        black.files.find_user_pyproject_toml.__wrapped__,
    )
    def test_find_user_pyproject_toml_linux(self) -> None:
        if system() == "Windows":
            return

        # Test if XDG_CONFIG_HOME is checked
        with TemporaryDirectory() as workspace:
            tmp_user_config = Path(workspace) / "black"
            with patch.dict("os.environ", {"XDG_CONFIG_HOME": workspace}):
                self.assertEqual(
                    black.files.find_user_pyproject_toml(), tmp_user_config.resolve()
                )

        # Test fallback for XDG_CONFIG_HOME
        with patch.dict("os.environ"):
            os.environ.pop("XDG_CONFIG_HOME", None)
            fallback_user_config = Path("~/.config").expanduser() / "black"
            self.assertEqual(
                black.files.find_user_pyproject_toml(), fallback_user_config.resolve()
            )

    def test_find_user_pyproject_toml_windows(self) -> None:
        if system() != "Windows":
            return

        user_config_path = Path.home() / ".black"
        self.assertEqual(
            black.files.find_user_pyproject_toml(), user_config_path.resolve()
        )

    def test_bpo_33660_workaround(self) -> None:
        if system() == "Windows":
            return

        root = Path("/")
        path = Path("workspace") / "project"
        report = black.Report(verbose=True)
        resolves_outside = black.resolves_outside_root_or_cannot_stat(
            path, root, report
        )
        self.assertIs(resolves_outside, False)

    def test_normalize_path_ignore_windows_junctions_outside_of_root(self) -> None:
        if system() != "Windows":
            return

        with TemporaryDirectory() as workspace:
            root = Path(workspace)
            junction_dir = root / "junction"
            junction_target_outside_of_root = root / ".."
            os.system(f"mklink /J {junction_dir} {junction_target_outside_of_root}")

            report = black.Report(verbose=True)
            resolves_outside = black.resolves_outside_root_or_cannot_stat(
                junction_dir, root, report
            )
            # Manually delete for Python < 3.8
            os.system(f"rmdir {junction_dir}")

            self.assertIs(resolves_outside, True)

    def test_newline_comment_interaction(self) -> None:
        source = "class A:\\\r\n# type: ignore\n pass\n"
        output = black.format_str(source, mode=DEFAULT_MODE)
        black.assert_stable(source, output, mode=DEFAULT_MODE)

    def test_bpo_2142_workaround(self) -> None:
        # https://bugs.python.org/issue2142

        source, _ = read_data("miscellaneous", "missing_final_newline")
        # read_data adds a trailing newline
        source = source.rstrip()
        expected, _ = read_data("miscellaneous", "missing_final_newline.diff")
        tmp_file = Path(black.dump_to_file(source, ensure_final_newline=False))
        diff_header = re.compile(
            rf"{re.escape(str(tmp_file))}\t\d\d\d\d-\d\d-\d\d "
            r"\d\d:\d\d:\d\d\.\d\d\d\d\d\d\+\d\d:\d\d"
        )
        try:
            result = BlackRunner().invoke(black.main, ["--diff", str(tmp_file)])
            self.assertEqual(result.exit_code, 0)
        finally:
            os.unlink(tmp_file)
        actual = result.stdout
        actual = diff_header.sub(DETERMINISTIC_HEADER, actual)
        self.assertEqual(actual, expected)

    @staticmethod
    def compare_results(
        result: click.testing.Result, expected_value: str, expected_exit_code: int
    ) -> None:
        """Helper method to test the value and exit code of a click Result."""
        assert (
            result.stdout == expected_value
        ), "The output did not match the expected value."
        assert result.exit_code == expected_exit_code, "The exit code is incorrect."

    def test_code_option(self) -> None:
        """Test the code option with no changes."""
        code = 'print("Hello world")\n'
        args = ["--code", code]
        result = BlackRunner().invoke(black.main, args)

        self.compare_results(result, code, 0)

    def test_code_option_changed(self) -> None:
        """Test the code option when changes are required."""
        code = "print('hello world')"
        formatted = black.format_str(code, mode=DEFAULT_MODE)

        args = ["--code", code]
        result = BlackRunner().invoke(black.main, args)

        self.compare_results(result, formatted, 0)

    def test_code_option_check(self) -> None:
        """Test the code option when check is passed."""
        args = ["--check", "--code", 'print("Hello world")\n']
        result = BlackRunner().invoke(black.main, args)
        self.compare_results(result, "", 0)

    def test_code_option_check_changed(self) -> None:
        """Test the code option when changes are required, and check is passed."""
        args = ["--check", "--code", "print('hello world')"]
        result = BlackRunner().invoke(black.main, args)
        self.compare_results(result, "", 1)

    def test_code_option_diff(self) -> None:
        """Test the code option when diff is passed."""
        code = "print('hello world')"
        formatted = black.format_str(code, mode=DEFAULT_MODE)
        result_diff = diff(code, formatted, "STDIN", "STDOUT")

        args = ["--diff", "--code", code]
        result = BlackRunner().invoke(black.main, args)

        # Remove time from diff
        output = DIFF_TIME.sub("", result.output)

        assert output == result_diff, "The output did not match the expected value."
        assert result.exit_code == 0, "The exit code is incorrect."

    def test_code_option_color_diff(self) -> None:
        """Test the code option when color and diff are passed."""
        code = "print('hello world')"
        formatted = black.format_str(code, mode=DEFAULT_MODE)

        result_diff = diff(code, formatted, "STDIN", "STDOUT")
        result_diff = color_diff(result_diff)

        args = ["--diff", "--color", "--code", code]
        result = BlackRunner().invoke(black.main, args)

        # Remove time from diff
        output = DIFF_TIME.sub("", result.output)

        assert output == result_diff, "The output did not match the expected value."
        assert result.exit_code == 0, "The exit code is incorrect."

    @pytest.mark.incompatible_with_mypyc
    def test_code_option_safe(self) -> None:
        """Test that the code option throws an error when the sanity checks fail."""
        # Patch black.assert_equivalent to ensure the sanity checks fail
        with patch.object(black, "assert_equivalent", side_effect=AssertionError):
            code = 'print("Hello world")'
            error_msg = f"{code}\nerror: cannot format <string>: \n"

            args = ["--safe", "--code", code]
            result = BlackRunner().invoke(black.main, args)

            assert error_msg == result.output
            assert result.exit_code == 123

    def test_code_option_fast(self) -> None:
        """Test that the code option ignores errors when the sanity checks fail."""
        # Patch black.assert_equivalent to ensure the sanity checks fail
        with patch.object(black, "assert_equivalent", side_effect=AssertionError):
            code = 'print("Hello world")'
            formatted = black.format_str(code, mode=DEFAULT_MODE)

            args = ["--fast", "--code", code]
            result = BlackRunner().invoke(black.main, args)

            self.compare_results(result, formatted, 0)

    @pytest.mark.incompatible_with_mypyc
    def test_code_option_config(self) -> None:
        """
        Test that the code option finds the pyproject.toml in the current directory.
        """
        with patch.object(black, "parse_pyproject_toml", return_value={}) as parse:
            args = ["--code", "print"]
            # This is the only directory known to contain a pyproject.toml
            with change_directory(PROJECT_ROOT):
                BlackRunner().invoke(black.main, args)
                pyproject_path = Path(Path.cwd(), "pyproject.toml").resolve()

            assert (
                len(parse.mock_calls) >= 1
            ), "Expected config parse to be called with the current directory."

            _, call_args, _ = parse.mock_calls[0]
            assert (
                call_args[0].lower() == str(pyproject_path).lower()
            ), "Incorrect config loaded."

    @pytest.mark.incompatible_with_mypyc
    def test_code_option_parent_config(self) -> None:
        """
        Test that the code option finds the pyproject.toml in the parent directory.
        """
        with patch.object(black, "parse_pyproject_toml", return_value={}) as parse:
            with change_directory(THIS_DIR):
                args = ["--code", "print"]
                BlackRunner().invoke(black.main, args)

                pyproject_path = Path(Path().cwd().parent, "pyproject.toml").resolve()
                assert (
                    len(parse.mock_calls) >= 1
                ), "Expected config parse to be called with the current directory."

                _, call_args, _ = parse.mock_calls[0]
                assert (
                    call_args[0].lower() == str(pyproject_path).lower()
                ), "Incorrect config loaded."

    def test_for_handled_unexpected_eof_error(self) -> None:
        """
        Test that an unexpected EOF SyntaxError is nicely presented.
        """
        with pytest.raises(black.parsing.InvalidInput) as exc_info:
            black.lib2to3_parse("print(", {})

        exc_info.match(
            re.escape(
                "cannot parse: 1:6\n"
                "    print(\n"
                "         ^\n"
                "TokenError: Unexpected EOF in multi-line statement"
            )
        )

    def test_line_ranges_with_code_option(self) -> None:
        code = textwrap.dedent("""\
            if  a  ==  b:
                print  ( "OK" )
            """)
        args = ["--line-ranges=1-1", "--code", code]
        result = BlackRunner().invoke(black.main, args)

        expected = textwrap.dedent("""\
            if a == b:
                print  ( "OK" )
            """)
        self.compare_results(result, expected, expected_exit_code=0)

    def test_line_ranges_with_stdin(self) -> None:
        code = textwrap.dedent("""\
            if  a  ==  b:
                print  ( "OK" )
            """)
        runner = BlackRunner()
        result = runner.invoke(
            black.main, ["--line-ranges=1-1", "-"], input=BytesIO(code.encode("utf-8"))
        )

        expected = textwrap.dedent("""\
            if a == b:
                print  ( "OK" )
            """)
        self.compare_results(result, expected, expected_exit_code=0)

    def test_line_ranges_with_source(self) -> None:
        with TemporaryDirectory() as workspace:
            test_file = Path(workspace) / "test.py"
            test_file.write_text(
                textwrap.dedent("""\
            if  a  ==  b:
                print  ( "OK" )
            """),
                encoding="utf-8",
            )
            args = ["--line-ranges=1-1", str(test_file)]
            result = BlackRunner().invoke(black.main, args)
            assert not result.exit_code

            formatted = test_file.read_text(encoding="utf-8")
            expected = textwrap.dedent("""\
            if a == b:
                print  ( "OK" )
            """)
            assert expected == formatted

    def test_line_ranges_do_not_format_later_identical_lines(self) -> None:
        original_line = 'print ( "format me" )\n'
        formatted_line = 'print("format me")\n'
        source = original_line * 5
        expected = original_line + formatted_line * 2 + original_line * 2

        assert (
            black.format_str(source, mode=black.FileMode(), lines=[(2, 3)]) == expected
        )

    def test_disjoint_line_ranges_leave_repeated_middle_line_unchanged(self) -> None:
        original_line = 'print ( "format me" )\n'
        formatted_line = 'print("format me")\n'
        source = original_line * 3
        expected = formatted_line + original_line + formatted_line

        assert (
            black.format_str(source, mode=black.FileMode(), lines=[(1, 1), (3, 3)])
            == expected
        )

    def test_line_ranges_at_start_of_file_stay_inside_joined_statement(self) -> None:
        # Regression for https://github.com/psf/black/issues/4052: the lines that
        # are joined away in the first pass must not select the lines below.
        source = (
            "def restrict_to_this_line(arg1,\n"
            "  arg2,\n"
            "  arg3):\n"
            '  print  ( "This should not be formatted." )\n'
            '  print  ( "This should not be formatted." )\n'
        )

        expected = (
            "def restrict_to_this_line(arg1, arg2, arg3):\n"
            '    print  ( "This should not be formatted." )\n'
            '    print  ( "This should not be formatted." )\n'
        )

        assert (
            black.format_str(source, mode=black.FileMode(), lines=[(1, 3)]) == expected
        )

    def test_line_ranges_removed_at_start_of_file_stay_unformatted(self) -> None:
        # Regression for https://github.com/psf/black/issues/4052: the leading lines
        # that the first pass removes must not make the second pass format the file.
        source = "\n\nx  =  1\n"
        expected = "x  =  1\n"

        assert (
            black.format_str(source, mode=black.FileMode(), lines=[(2, 2)]) == expected
        )

    def test_line_ranges_after_leading_blank_lines_target_the_right_lines(self) -> None:
        # The parse tree must carry the file's real line numbers, so a range
        # selects the same line it would select without the leading blank
        # lines. It used to be off by the number of stripped leading lines,
        # silently reformatting an unrelated line further down the file.
        source = (
            "\n\n\n"
            'print ( "a" )\n'
            'print ( "b" )\n'
            'print ( "c" )\n'
            'print ( "d" )\n'
            'print ( "e" )\n'
            'print ( "f" )\n'
        )

        expected = (
            'print ( "a" )\n'
            'print("b")\n'
            'print ( "c" )\n'
            'print ( "d" )\n'
            'print ( "e" )\n'
            'print ( "f" )\n'
        )

        assert (
            black.format_str(source, mode=black.FileMode(), lines=[(5, 5)]) == expected
        )

    def test_line_ranges_fmt_off_prefix_comment_indentation_is_stable(self) -> None:
        expected = textwrap.dedent("""\
            def f():
                x = 1
                # note
                y = [  # fmt: off
                ]  # fmt: on
            """)
        source = expected.replace("x = 1", "x=1")
        mode = black.Mode()
        lines = [(2, 2)]

        formatted = black.format_str(source, mode=mode, lines=lines)
        assert formatted == expected
        assert black.format_str(formatted, mode=mode, lines=lines) == expected

    def test_line_ranges_preserves_unselected_prefix_trailing_whitespace(self) -> None:
        # This regression stays inline because it requires literal trailing spaces,
        # which would fail `git diff --check` in a data case file.
        source = (
            "   #  format whitespace   \n"
            'print( "format me" )   \n'
            "      \n"
            "\n"
            "   #  don't format whitespace   \n"
            'print("don\'t format me"  )     \n'
            "      \n"
        )

        expected = (
            "#  format whitespace\n"
            'print("format me")\n'
            "\n"
            "\n"
            "   #  don't format whitespace   \n"
            'print("don\'t format me"  )     \n'
            "      \n"
        )

        assert (
            black.format_str(source, mode=black.FileMode(), lines=[(1, 3)]) == expected
        )

    def test_line_ranges_blank_lines_after_imports(self) -> None:
        source = "import os\n\n\nx = 1\n"
        assert black.format_str(source, mode=black.FileMode(), lines=[(1, 1)]) == source

        source_class = "import os\n\n\n\nclass Foo:\n    pass\n"
        assert (
            black.format_str(
                source_class, mode=black.FileMode(preview=True), lines=[(1, 1)]
            )
            == source_class
        )

        source_unselected_import = "import os\nx =  1\n"
        assert (
            black.format_str(
                source_unselected_import, mode=black.FileMode(), lines=[(2, 2)]
            )
            == "import os\n\nx = 1\n"
        )

        source_two_unselected = "import os\nx = 1\ny =  2\n"
        assert (
            black.format_str(
                source_two_unselected, mode=black.FileMode(), lines=[(3, 3)]
            )
            == "import os\nx = 1\ny = 2\n"
        )

    def test_line_ranges_remove_selected_trailing_blank_lines(self) -> None:
        # Selecting up to the last line lets Black drop the extra trailing blank
        # lines there, the same way a full-file run does. Blank lines past the
        # requested range are left alone.
        source = "x  =  1\n\n"
        assert (
            black.format_str(source, mode=black.FileMode(), lines=[(1, 2)]) == "x = 1\n"
        )
        assert (
            black.format_str(source, mode=black.FileMode(), lines=[(1, 1)])
            == "x = 1\n\n"
        )

        source_multiple = "x  =  1\n\n\n"
        assert (
            black.format_str(source_multiple, mode=black.FileMode(), lines=[(1, 3)])
            == "x = 1\n"
        )

    def test_line_ranges_with_multiple_sources(self) -> None:
        with TemporaryDirectory() as workspace:
            test1_file = Path(workspace) / "test1.py"
            test1_file.write_text("", encoding="utf-8")
            test2_file = Path(workspace) / "test2.py"
            test2_file.write_text("", encoding="utf-8")
            args = ["--line-ranges=1-1", str(test1_file), str(test2_file)]
            result = BlackRunner().invoke(black.main, args)
            assert result.exit_code == 1
            assert result.stderr_bytes is not None
            assert (
                "Cannot use --line-ranges to format multiple files"
                in result.stderr_bytes.decode()
            )

    def test_line_ranges_with_ipynb(self) -> None:
        with TemporaryDirectory() as workspace:
            test_file = Path(workspace) / "test.ipynb"
            test_file.write_text("{}", encoding="utf-8")
            args = ["--line-ranges=1-1", "--ipynb", str(test_file)]
            result = BlackRunner().invoke(black.main, args)
            assert result.stderr_bytes is not None
            assert (
                "Cannot use --line-ranges with ipynb files"
                in result.stderr_bytes.decode()
            )
            assert result.exit_code == 1

    def test_line_ranges_in_pyproject_toml(self) -> None:
        config = THIS_DIR / "data" / "invalid_line_ranges.toml"
        result = BlackRunner().invoke(
            black.main, ["--code", "print()", "--config", str(config)]
        )
        assert result.exit_code == 2
        assert result.stderr_bytes is not None
        assert (
            b"Cannot use line-ranges in the pyproject.toml file." in result.stderr_bytes
        )

    def test_code_in_pyproject_toml(self) -> None:
        config = THIS_DIR / "data" / "invalid_code.toml"
        result = BlackRunner().invoke(black.main, [".", "--config", str(config)])
        assert result.exit_code == 2
        assert result.stderr_bytes is not None
        assert b"Cannot use code in the pyproject.toml file." in result.stderr_bytes

    def test_lines_with_leading_tabs_expanded(self) -> None:
        # See CVE-2024-21503. Mostly test that this completes in a reasonable
        # time.
        payload = "\t" * 10_000
        assert lines_with_leading_tabs_expanded(payload) == [payload]

        tab = " " * 4
        assert lines_with_leading_tabs_expanded("\tx") == [f"{tab}x"]
        assert lines_with_leading_tabs_expanded("\t\tx") == [f"{tab}{tab}x"]
        assert lines_with_leading_tabs_expanded("\tx\n  y") == [f"{tab}x", "  y"]

    def test_carriage_return_edge_cases(self) -> None:
        # These tests are here instead of in the normal cases because
        # of git's newline normalization and because it's hard to
        # get `\r` vs `\r\n` vs `\n` to display properly
        assert (
            black.format_str(
                "try:\\\r# type: ignore\n pass\nfinally:\n pass\n",
                mode=black.FileMode(),
            )
            == "try:  # type: ignore\r    pass\rfinally:\r    pass\r"
        )
        assert black.format_str("{\r}", mode=black.FileMode()) == "{}\r"
        assert black.format_str("pass #\r#\n", mode=black.FileMode()) == "pass  #\r#\r"

        assert black.format_str("x=\\\r\n1", mode=black.FileMode()) == "x = 1\r\n"
        assert black.format_str("x=\\\n1", mode=black.FileMode()) == "x = 1\n"
        assert black.format_str("x=\\\r1", mode=black.FileMode()) == "x = 1\r"
        assert (
            black.format_str("class A\\\r\n:...", mode=black.FileMode())
            == "class A: ...\r\n"
        )
        assert (
            black.format_str("class A\\\n:...", mode=black.FileMode())
            == "class A: ...\n"
        )
        assert (
            black.format_str("class A\\\r:...", mode=black.FileMode())
            == "class A: ...\r"
        )

    def test_docstring_with_non_newline_line_break(self) -> None:
        # These tests are here instead of in the normal cases because a form feed
        # and the Unicode separators are invisible in a diff.
        #
        # Only \n, \r and \r\n end a line for the Python parser, so the other
        # characters str.splitlines() breaks on are ordinary characters of a
        # docstring's value. Reformatting must not turn one of them into a
        # newline, which would change the value of the docstring.
        for line_break in ("\x0c", "\x0b", "\x85", "\u2028", "\u2029"):
            for source in (
                f'def f():\n    """a{line_break}b\n    c"""\n',
                f'def f():\n    """a\n    b{line_break}c"""\n',
            ):
                formatted = black.format_str(source, mode=black.FileMode())
                # Black's own AST check normalizes docstring whitespace away, so
                # the docstring's value has to be compared directly here.
                before = docstring_value(source)
                after = docstring_value(formatted)
                assert before == after, f"{line_break!r}: {source!r} -> {formatted!r}"
                assert black.format_str(formatted, mode=black.FileMode()) == formatted

    def test_docstring_still_splits_on_real_line_breaks(self) -> None:
        # The counterpart to the test above: CR and CRLF *are* line breaks for
        # the Python parser, so they must keep being treated as line endings.
        # Without this, narrowing the split to LF alone passes the whole suite.
        quotes = chr(34) * 3
        for newline in ("\n", "\r\n", "\r"):
            docstring = quotes + "a" + newline + "    b" + quotes
            source = "def f():" + newline + "    " + docstring + newline
            formatted = black.format_str(source, mode=black.FileMode())
            value = docstring_value(formatted)
            # Two docstring lines, not one: the break survived the round trip.
            assert value.count("\n") == 1, f"{newline!r}: {value!r}"
            assert formatted == black.format_str(formatted, mode=black.FileMode())

    def test_newline_type_detection(self) -> None:
        mode = Mode()
        newline_types = ["A\n", "A\r\n", "A\r"]
        for test_case in itertools.permutations(newline_types):
            assert black.format_str("".join(test_case), mode=mode) == test_case[0] * 3

    def test_decode_with_encoding(self) -> None:
        # This uses temporary files since some editors (including GitHub)
        # struggle with displaying and/or editing non utf-8 data
        # \xfc is iso-8859-1 for ü
        with NamedTemporaryFile(delete=False) as first_line:
            first_line.write(
                b"# -*- coding: iso-8859-1 -*-\n"
                b"# 2002-11-22 J\xfcrgen Hermann <jh@web.de>\n"
            )
            first_line.close()
            self.assertFalse(
                ff(Path(first_line.name)),
                "Failed to properly detect encoding",
            )

        with NamedTemporaryFile(delete=False) as second_line:
            second_line.write(
                b"#! /usr/bin/env python3\n"
                b"# -*- coding: iso-8859-1 -*-\n"
                b"# 2002-11-22 J\xfcrgen Hermann <jh@web.de>\n"
            )
            second_line.close()
            self.assertFalse(
                ff(Path(second_line.name)),
                "Failed to properly detect encoding on second line",
            )

    def test_ignored_encoding_declaration_stays_ignored(self) -> None:
        # Python ignores an encoding declaration below the second line. Removing
        # all the blank lines before it would move it onto the first two lines
        # and change how the file is decoded, so up to two lines are retained.
        for source, expected in (
            (
                "\n\n# -*- coding: latin-1 -*-\nx  =  1\n",
                "\n\n# -*- coding: latin-1 -*-\nx = 1\n",
            ),
            (
                "\n\n\n\n# -*- coding: latin-1 -*-\nx  =  1\n",
                "\n\n# -*- coding: latin-1 -*-\nx = 1\n",
            ),
            (
                "\n\n# comment\n# vim: set fileencoding=cp1252 :\nx  =  1\n",
                "\n# comment\n# vim: set fileencoding=cp1252 :\nx = 1\n",
            ),
            (
                "\n\n# coding: unknown-encoding\nx  =  1\n",
                "\n\n# coding: unknown-encoding\nx = 1\n",
            ),
        ):
            self.assertEqual(
                black.format_file_contents(source, fast=False, mode=DEFAULT_MODE),
                expected,
            )

    def test_ignored_encoding_declaration_stays_ignored_in_file(self) -> None:
        # The file is written with the encoding it was read with, so the value
        # of non-ASCII text only stays the same if the declaration stays ignored.
        for prefix in (b"", b"\xef\xbb\xbf"):
            source = '\n\n# -*- coding: latin-1 -*-\nx  =  "\xe9"\n'.encode()
            expected = '\n\n# -*- coding: latin-1 -*-\nx = "\xe9"\n'.encode()
            with TemporaryDirectory() as workspace:
                path = Path(workspace) / "encoding.py"
                path.write_bytes(prefix + source)
                self.assertTrue(
                    black.format_file_in_place(
                        path,
                        fast=False,
                        mode=DEFAULT_MODE,
                        write_back=black.WriteBack.YES,
                    )
                )
                self.assertEqual(path.read_bytes(), prefix + expected)

    def test_encoding_declaration_moved_without_effect(self) -> None:
        # Leading blank lines are still removed when moving the declaration
        # doesn't change how Python decodes the file.
        for source, expected in (
            (
                "\n\n# -*- coding: utf-8 -*-\nx  =  1\n",
                "# -*- coding: utf-8 -*-\nx = 1\n",
            ),
            (
                "\n# -*- coding: latin-1 -*-\nx  =  1\n",
                "# -*- coding: latin-1 -*-\nx = 1\n",
            ),
            ("\n\nx  =  1\n", "x = 1\n"),
        ):
            self.assertEqual(
                black.format_file_contents(source, fast=False, mode=DEFAULT_MODE),
                expected,
            )

    def test_fmt_off_unclosed_trailing_blank_lines(self) -> None:
        cases = [
            '# fmt: off\n\nprint("hello")\n\n',
            "# fmt: off\nx = 1\n# tail comment\n\n",
            "# fmt: off\nx = 1\n\n\n\n",
            "def f():\n    # fmt: off\n    x = 1\n\n",
            "def f():\n    # fmt: off\n    x = 1\n    # tail comment\n\n",
            "def f():\n    if condition:\n        # fmt: off\n        x = 1\n\n\n",
            (
                "def f():\n"
                "    if condition:\n"
                "        # fmt: off\n"
                "        x = 1\n"
                "        # inner tail\n"
                "    # outer tail\n\n\n"
            ),
        ]
        for src in cases:
            for nl in ("\n", "\r\n"):
                source = src.replace("\n", nl)
                with self.subTest(source=source):
                    with TemporaryDirectory() as workspace:
                        path = Path(workspace) / "test.py"
                        path.write_bytes(source.encode("utf-8"))
                        changed = black.format_file_in_place(
                            path,
                            fast=False,
                            mode=DEFAULT_MODE,
                            write_back=black.WriteBack.YES,
                        )
                        self.assertFalse(changed)
                        self.assertEqual(path.read_bytes(), source.encode("utf-8"))

    def test_fmt_off_closed_trailing_blank_lines_are_normalized(self) -> None:
        cases = [
            (
                "# fmt: off\nx = 1\n# fmt: on\n\n\n",
                "# fmt: off\nx = 1\n# fmt: on\n",
            ),
            (
                "def f():\n    # fmt: off\n    x = 1\n    # fmt: on\n\n\n",
                "def f():\n    # fmt: off\n    x = 1\n    # fmt: on\n",
            ),
            (
                "def f():\n    # fmt: off\n    x = 1\n    # fmt: on\n    y = 2\n\n\n",
                "def f():\n    # fmt: off\n    x = 1\n    # fmt: on\n    y = 2\n",
            ),
        ]
        for src, expected in cases:
            self.assertEqual(
                black.format_file_contents(src, fast=False, mode=DEFAULT_MODE),
                expected,
            )

    def test_fmt_off_unclosed_formats_preceding_code_and_preserves_trailing(
        self,
    ) -> None:
        source = "def f(  a,  b  ):\n    # fmt: off\n    x =    1   + 2\n\n\n"
        expected = "def f(a, b):\n    # fmt: off\n    x =    1   + 2\n\n\n"
        self.assertEqual(
            black.format_file_contents(source, fast=False, mode=DEFAULT_MODE),
            expected,
        )


class TestCaching:
    def test_get_cache_dir(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # Create multiple cache directories
        workspace1 = tmp_path / "ws1"
        workspace1.mkdir()
        workspace2 = tmp_path / "ws2"
        workspace2.mkdir()

        # Force user_cache_dir to use the temporary directory for easier assertions
        patch_user_cache_dir = patch(
            target="black.cache.user_cache_dir",
            autospec=True,
            return_value=str(workspace1),
        )

        # If BLACK_CACHE_DIR is not set, use user_cache_dir
        monkeypatch.delenv("BLACK_CACHE_DIR", raising=False)
        with patch_user_cache_dir:
            assert get_cache_dir().parent == workspace1

        # If it is set, use the path provided in the env var.
        monkeypatch.setenv("BLACK_CACHE_DIR", str(workspace2))
        assert get_cache_dir().parent == workspace2

        # An explicit directory takes precedence over BLACK_CACHE_DIR.
        workspace3 = tmp_path / "ws3"
        assert get_cache_dir(workspace3).parent == workspace3

    @pytest.mark.parametrize("multiple_files", [False, True])
    def test_cache_dir_option(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        multiple_files: bool,
    ) -> None:
        env_cache_dir = tmp_path / "env-cache"
        cli_cache_dir = tmp_path / "cli-cache"
        source_dir = tmp_path / "src"
        source_dir.mkdir()
        sources = [source_dir / "one.py"]
        if multiple_files:
            sources.append(source_dir / "two.py")
        for source in sources:
            source.write_text("print('hello')", encoding="utf-8")

        monkeypatch.setenv("BLACK_CACHE_DIR", str(env_cache_dir))
        target = source_dir if multiple_files else sources[0]
        with patch("concurrent.futures.ProcessPoolExecutor", new=ThreadPoolExecutor):
            invokeBlack([str(target), "--cache-dir", str(cli_cache_dir)])

        cli_cache_file = get_cache_file(DEFAULT_MODE, get_cache_dir(cli_cache_dir))
        env_cache_file = get_cache_file(DEFAULT_MODE, get_cache_dir())
        assert cli_cache_file.exists()
        assert any(cli_cache_file.parent.glob("Grammar*.pickle"))
        assert any(cli_cache_file.parent.glob("PatternGrammar*.pickle"))
        assert not env_cache_file.exists()

    def test_cache_dir_option_does_not_write_grammar_cache_to_env(
        self, tmp_path: Path
    ) -> None:
        env_cache_dir = tmp_path / "env-cache"
        cli_cache_dir = tmp_path / "cli-cache"
        env_version_dir = get_cache_dir(env_cache_dir)
        env_version_dir.mkdir(parents=True)
        source = tmp_path / "source.py"
        source.write_text("print('hello')", encoding="utf-8")
        env = os.environ.copy()
        env["BLACK_CACHE_DIR"] = str(env_cache_dir)

        subprocess.run(
            [
                sys.executable,
                "-m",
                "black",
                str(source),
                "--cache-dir",
                str(cli_cache_dir),
            ],
            env=env,
            check=True,
            capture_output=True,
        )

        assert not list(env_version_dir.glob("*Grammar*.pickle"))
        cli_version_dir = get_cache_dir(cli_cache_dir)
        assert any(cli_version_dir.glob("Grammar*.pickle"))
        assert any(cli_version_dir.glob("PatternGrammar*.pickle"))

    def test_cache_dir_option_with_no_cache_does_not_create_directory(
        self, tmp_path: Path
    ) -> None:
        cli_cache_dir = tmp_path / "cli-cache"
        source = tmp_path / "source.py"
        source.write_text("print('hello')", encoding="utf-8")

        invokeBlack([str(source), "--cache-dir", str(cli_cache_dir), "--no-cache"])

        assert not cli_cache_dir.exists()

    def test_relative_cache_dir_from_config_is_relative_to_config(
        self, tmp_path: Path
    ) -> None:
        project = tmp_path / "project"
        project.mkdir()
        source = project / "source.py"
        source.write_text("print('hello')", encoding="utf-8")
        config = project / "pyproject.toml"
        config.write_text(
            '[tool.black]\ncache-dir = ".black-cache"\n', encoding="utf-8"
        )

        with change_directory(tmp_path):
            result = BlackRunner().invoke(black.main, [str(source)])

        assert result.exit_code == 0
        project_cache_dir = get_cache_dir(project / ".black-cache")
        assert get_cache_file(DEFAULT_MODE, project_cache_dir).exists()
        assert not (tmp_path / ".black-cache").exists()

    def test_cache_dir_creation_error_disables_cache(self, tmp_path: Path) -> None:
        blocked_parent = tmp_path / "blocked-parent"
        blocked_parent.write_text("not a directory", encoding="utf-8")
        blocked_cache_dir = blocked_parent / "cache"
        source = tmp_path / "source.py"
        source.write_text("print('hello')", encoding="utf-8")

        with (
            patch.object(black.Cache, "read") as read_cache,
            patch.object(black.pygram, "initialize") as initialize_grammar,
        ):
            result = BlackRunner().invoke(
                black.main,
                [
                    "--verbose",
                    "--config",
                    str(THIS_DIR / "empty.toml"),
                    str(source),
                    "--cache-dir",
                    str(blocked_cache_dir),
                ],
                catch_exceptions=False,
            )

        assert result.exit_code == 0
        assert "Unable to use cache directory" in result.stderr
        assert "Disabling the cache" in result.stderr
        read_cache.assert_not_called()
        initialize_grammar.assert_not_called()

    def test_cache_file_length(self) -> None:
        cases = [
            DEFAULT_MODE,
            # all of the target versions
            Mode(target_versions=set(TargetVersion)),
            # all of the features
            Mode(enabled_features=set(Preview)),
            # all of the magics
            Mode(python_cell_magics={f"magic{i}" for i in range(500)}),
            # all of the things
            Mode(
                target_versions=set(TargetVersion),
                enabled_features=set(Preview),
                python_cell_magics={f"magic{i}" for i in range(500)},
            ),
        ]
        for case in cases:
            cache_file = get_cache_file(case, Path())
            # Some common file systems enforce a maximum path length
            # of 143 (issue #4174). We can't do anything if the directory
            # path is too long, but ensure the name of the cache file itself
            # doesn't get too crazy.
            assert len(cache_file.name) <= 96

    def test_cache_file_path_ignores_python_cell_magic_separators(self) -> None:
        mode = replace(DEFAULT_MODE, python_cell_magics={"../../../tmp/pwned"})
        with cache_dir() as workspace:
            cache_file = get_cache_file(mode, workspace)
            assert cache_file.parent == workspace
            assert "/" not in cache_file.name
            assert ".." not in cache_file.name
            assert "../../../tmp/pwned" not in mode.get_cache_key()

    def test_cache_broken_file(self) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            cache_file = get_cache_file(mode, workspace)
            cache_file.write_text("this is not a pickle", encoding="utf-8")
            assert black.Cache.read(mode, workspace).file_data == {}
            src = (workspace / "test.py").resolve()
            src.write_text("print('hello')", encoding="utf-8")
            invokeBlack([str(src)])
            cache = black.Cache.read(mode, workspace)
            assert not cache.is_changed(src)

    def test_cache_empty_file(self) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            cache_file = get_cache_file(mode, workspace)
            cache_file.touch()
            assert black.Cache.read(mode, workspace).file_data == {}

    def test_cache_unreadable_file_is_a_miss(self) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            cache_file = get_cache_file(mode, workspace)
            # A cache file that cannot be opened must be a cache miss, not a
            # formatting failure: the cache is only an optimization. On Windows
            # this happens when another Black process rewrites the file at the
            # same moment, and the open() then fails with a sharing violation.
            cache_file.mkdir()
            src = (workspace / "test.py").resolve()
            src.write_text("print('hello')", encoding="utf-8")
            assert black.Cache.read(mode, workspace).file_data == {}
            invokeBlack([str(src)])
            assert src.read_text(encoding="utf-8") == 'print("hello")\n'

    def test_cache_single_file_already_cached(self) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            src = (workspace / "test.py").resolve()
            src.write_text("print('hello')", encoding="utf-8")
            cache = black.Cache.read(mode, workspace)
            cache.write([src])
            invokeBlack([str(src)])
            assert src.read_text(encoding="utf-8") == "print('hello')"

    @event_loop()
    def test_cache_multiple_files(self) -> None:
        mode = DEFAULT_MODE
        with (
            cache_dir() as workspace,
            patch("concurrent.futures.ProcessPoolExecutor", new=ThreadPoolExecutor),
        ):
            one = (workspace / "one.py").resolve()
            one.write_text("print('hello')", encoding="utf-8")
            two = (workspace / "two.py").resolve()
            two.write_text("print('hello')", encoding="utf-8")
            cache = black.Cache.read(mode, workspace)
            cache.write([one])
            invokeBlack([str(workspace)])
            assert one.read_text(encoding="utf-8") == "print('hello')"
            assert two.read_text(encoding="utf-8") == 'print("hello")\n'
            cache = black.Cache.read(mode, workspace)
            assert not cache.is_changed(one)
            assert not cache.is_changed(two)

    @pytest.mark.incompatible_with_mypyc
    @pytest.mark.parametrize("color", [False, True], ids=["no-color", "with-color"])
    def test_no_cache_when_writeback_diff(self, color: bool) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            src = (workspace / "test.py").resolve()
            src.write_text("print('hello')", encoding="utf-8")
            with (
                patch.object(black.Cache, "read") as read_cache,
                patch.object(black.Cache, "write") as write_cache,
            ):
                cmd = [str(src), "--diff"]
                if color:
                    cmd.append("--color")
                invokeBlack(cmd)
                cache_file = get_cache_file(mode, workspace)
                assert cache_file.exists() is False
                read_cache.assert_called_once()
                write_cache.assert_not_called()

    @pytest.mark.parametrize("color", [False, True], ids=["no-color", "with-color"])
    def test_cache_written_when_writeback_diff_and_unmodified(
        self, color: bool
    ) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            src = (workspace / "test.py").resolve()
            src.write_text('print("hello")\n', encoding="utf-8")
            cmd = [str(src), "--diff"]
            if color:
                cmd.append("--color")
            invokeBlack(cmd)
            cache = black.Cache.read(mode, workspace)
            assert not cache.is_changed(src)

    @pytest.mark.parametrize("color", [False, True], ids=["no-color", "with-color"])
    def test_cache_used_when_writeback_diff_already_cached(self, color: bool) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            src = (workspace / "test.py").resolve()
            src.write_text("print('hello')", encoding="utf-8")
            cache = black.Cache.read(mode, workspace)
            cache.write([src])
            cmd = ["--config", str(THIS_DIR / "empty.toml"), str(src), "--diff"]
            if color:
                cmd.append("--color")
            result = BlackRunner().invoke(black.main, cmd)
            assert result.exit_code == 0
            assert "1 file would be left unchanged" in result.output
            assert "@@" not in result.output

    @pytest.mark.parametrize("color", [False, True], ids=["no-color", "with-color"])
    @event_loop()
    def test_cache_multiple_files_when_writeback_diff(self, color: bool) -> None:
        mode = DEFAULT_MODE
        with (
            cache_dir() as workspace,
            patch("concurrent.futures.ProcessPoolExecutor", new=ThreadPoolExecutor),
        ):
            one = (workspace / "one.py").resolve()
            one.write_text('print("hello")\n', encoding="utf-8")
            two = (workspace / "two.py").resolve()
            two.write_text("print('world')", encoding="utf-8")
            cache = black.Cache.read(mode, workspace)
            cache.write([one])
            cmd = ["--config", str(THIS_DIR / "empty.toml"), "--diff", str(workspace)]
            if color:
                cmd.append("--color")
            result = BlackRunner().invoke(black.main, cmd)
            assert result.exit_code == 0
            expected = "1 file would be reformatted, 1 file would be left unchanged."
            assert expected in result.output
            cache = black.Cache.read(mode, workspace)
            assert not cache.is_changed(one)
            assert cache.is_changed(two)

    @pytest.mark.parametrize("color", [False, True], ids=["no-color", "with-color"])
    @event_loop()
    def test_output_locking_when_writeback_diff(self, color: bool) -> None:
        with cache_dir() as workspace:
            for tag in range(0, 4):
                src = (workspace / f"test{tag}.py").resolve()
                src.write_text("print('hello')", encoding="utf-8")
            with patch(
                "black.concurrency.Manager", wraps=multiprocessing.Manager
            ) as mgr:
                cmd = ["--diff", str(workspace)]
                if color:
                    cmd.append("--color")
                invokeBlack(cmd, exit_code=0)
                # this isn't quite doing what we want, but if it _isn't_
                # called then we cannot be using the lock it provides
                mgr.assert_called()

    def test_no_cache_when_stdin(self) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            result = BlackRunner().invoke(
                black.main, ["-"], input=BytesIO(b"print('hello')")
            )
            assert not result.exit_code
            cache_file = get_cache_file(mode, workspace)
            assert not cache_file.exists()

    @pytest.mark.parametrize("check", [False, True], ids=["format", "check"])
    def test_no_cache_when_line_ranges(self, check: bool) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            src = (workspace / "test.py").resolve()
            # Only the first line is formatted.
            src.write_text("x = 1\ny  =  2\n", encoding="utf-8")
            args = [str(src), "--line-ranges=1-1"]
            if check:
                args.append("--check")
            invokeBlack(args)
            assert black.Cache.read(mode).is_changed(src)
            # A full check must still see the unformatted second line.
            invokeBlack([str(src), "--check"], exit_code=1)

    def test_no_cache_flag_prevents_writes(self) -> None:
        """--no-cache should neither read nor write the cache"""
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            src = (workspace / "test.py").resolve()
            src.write_text("print('hello')", encoding="utf-8")
            cache = black.Cache.read(mode, workspace)
            # Pre-populate cache so the file is considered cached
            cache.write([src])
            with (
                patch.object(black.Cache, "read") as read_cache,
                patch.object(black.Cache, "write") as write_cache,
            ):
                # Pass --no-cache; it should neither read nor write
                invokeBlack([str(src), "--no-cache"])
                read_cache.assert_not_called()
                write_cache.assert_not_called()

    def test_no_cache_with_multiple_files(self) -> None:
        """Formatting multiple files with --no-cache should not read or write cache
        and should format files normally."""
        mode = DEFAULT_MODE
        with (cache_dir() as workspace,):
            one = (workspace / "one.py").resolve()
            one.write_text("print('hello')", encoding="utf-8")
            two = (workspace / "two.py").resolve()
            two.write_text("print('hello')", encoding="utf-8")

            # Pre-populate cache for `one` so it would normally be skipped
            cache = black.Cache.read(mode, workspace)
            cache.write([one])

            with (
                patch.object(black.Cache, "read") as read_cache,
                patch.object(black.Cache, "write") as write_cache,
            ):
                # Run Black over the directory with --no-cache
                invokeBlack([str(workspace), "--no-cache"])

                # Cache should not be consulted or updated
                read_cache.assert_not_called()
                write_cache.assert_not_called()

            # Both files should have been formatted (double quotes + newline)
            assert one.read_text(encoding="utf-8") == 'print("hello")\n'
            assert two.read_text(encoding="utf-8") == 'print("hello")\n'

    def test_read_cache_no_cachefile(self) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            assert black.Cache.read(mode, workspace).file_data == {}

    def test_write_cache_read_cache(self) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            src = (workspace / "test.py").resolve()
            src.touch()
            write_cache = black.Cache.read(mode, workspace)
            write_cache.write([src])
            read_cache = black.Cache.read(mode, workspace)
            assert not read_cache.is_changed(src)

    @pytest.mark.incompatible_with_mypyc
    def test_filter_cached(self) -> None:
        with TemporaryDirectory() as workspace:
            path = Path(workspace)
            uncached = (path / "uncached").resolve()
            cached = (path / "cached").resolve()
            cached_but_changed = (path / "changed").resolve()
            uncached.touch()
            cached.touch()
            cached_but_changed.touch()
            cache = black.Cache.read(DEFAULT_MODE)

            orig_func = black.Cache.get_file_data

            def wrapped_func(path: Path) -> FileData:
                if path == cached:
                    return orig_func(path)
                if path == cached_but_changed:
                    return FileData(0.0, 0, "")
                raise AssertionError

            with patch.object(black.Cache, "get_file_data", side_effect=wrapped_func):
                cache.write([cached, cached_but_changed])
            todo, done = cache.filtered_cached({uncached, cached, cached_but_changed})
            assert todo == {uncached, cached_but_changed}
            assert done == {cached}

    def test_filter_cached_hash(self) -> None:
        with TemporaryDirectory() as workspace:
            path = Path(workspace)
            src = (path / "test.py").resolve()
            src.write_text("print('hello')", encoding="utf-8")
            st = src.stat()
            cache = black.Cache.read(DEFAULT_MODE)
            cache.write([src])
            cached_file_data = cache.file_data[str(src)]

            todo, done = cache.filtered_cached([src])
            assert todo == set()
            assert done == {src}
            assert cached_file_data.st_mtime == st.st_mtime

            # Modify st_mtime
            cached_file_data = cache.file_data[str(src)] = FileData(
                cached_file_data.st_mtime - 1,
                cached_file_data.st_size,
                cached_file_data.hash,
            )
            todo, done = cache.filtered_cached([src])
            assert todo == set()
            assert done == {src}
            assert cached_file_data.st_mtime < st.st_mtime
            assert cached_file_data.st_size == st.st_size
            assert cached_file_data.hash == black.Cache.hash_digest(src)

            # Modify contents
            src.write_text("print('hello world')", encoding="utf-8")
            new_st = src.stat()
            todo, done = cache.filtered_cached([src])
            assert todo == {src}
            assert done == set()
            assert cached_file_data.st_mtime < new_st.st_mtime
            assert cached_file_data.st_size != new_st.st_size
            assert cached_file_data.hash != black.Cache.hash_digest(src)

    def test_write_cache_creates_directory_if_needed(self) -> None:
        mode = DEFAULT_MODE
        with cache_dir(exists=False) as workspace:
            assert not workspace.exists()
            cache = black.Cache.read(mode, workspace)
            cache.write([])
            assert workspace.exists()

    @event_loop()
    def test_failed_formatting_does_not_get_cached(self) -> None:
        mode = DEFAULT_MODE
        with (
            cache_dir() as workspace,
            patch("concurrent.futures.ProcessPoolExecutor", new=ThreadPoolExecutor),
        ):
            failing = (workspace / "failing.py").resolve()
            failing.write_text("not actually python", encoding="utf-8")
            clean = (workspace / "clean.py").resolve()
            clean.write_text('print("hello")\n', encoding="utf-8")
            invokeBlack([str(workspace)], exit_code=123)
            cache = black.Cache.read(mode, workspace)
            assert cache.is_changed(failing)
            assert not cache.is_changed(clean)

    @pytest.mark.parametrize(
        "executor, workers",
        [("ProcessPoolExecutor", "2"), ("ThreadPoolExecutor", "1")],
        ids=["process-pool", "thread-pool"],
    )
    @pytest.mark.parametrize(
        "output", ["", "--check", "--diff"], ids=["format", "check", "diff"]
    )
    @event_loop()
    def test_interrupted_run_is_not_reported_as_success(
        self, output: str, executor: str, workers: str
    ) -> None:
        if sys.platform == "win32":
            pytest.skip("Signal handlers aren't supported on Windows")

        class InterruptingExecutor(Executor):
            def __init__(self, max_workers: int) -> None:
                self.submitted = 0

            def submit(
                self, fn: Callable[..., Any], /, *args: Any, **kwargs: Any
            ) -> Future[Any]:
                future: Future[Any] = Future()
                self.submitted += 1
                if self.submitted == 1:
                    future.set_result(fn(*args, **kwargs))
                else:
                    # Leave the file pending and interrupt Black like Ctrl+C would.
                    asyncio.get_running_loop().call_soon(
                        os.kill, os.getpid(), signal.SIGINT
                    )
                return future

        mode = DEFAULT_MODE
        with (
            cache_dir() as workspace,
            patch(f"black.concurrency.{executor}", new=InterruptingExecutor),
        ):
            clean = (workspace / "clean.py").resolve()
            clean.write_text('print("hello")\n', encoding="utf-8")
            pending = (workspace / "pending.py").resolve()
            pending.write_text("print('hello')\n", encoding="utf-8")
            args = ["--config", str(THIS_DIR / "empty.toml"), "--workers", workers]
            if output:
                args.append(output)
            result = BlackRunner().invoke(black.main, [*args, str(workspace)])
            assert result.exit_code == 1
            assert "Aborting..." in result.stderr
            assert "Aborted!" in result.stderr
            assert "All done!" not in result.stderr
            assert pending.read_text(encoding="utf-8") == "print('hello')\n"
            cache = black.Cache.read(mode, workspace)
            assert not cache.is_changed(clean)
            assert cache.is_changed(pending)

    def test_write_cache_write_fail(self) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            cache = black.Cache.read(mode, workspace)
            with patch.object(Path, "open") as mock:
                mock.side_effect = OSError
                cache.write([])

    def test_read_cache_line_lengths(self) -> None:
        mode = DEFAULT_MODE
        short_mode = replace(DEFAULT_MODE, line_length=1)
        with cache_dir() as workspace:
            path = (workspace / "file.py").resolve()
            path.touch()
            cache = black.Cache.read(mode, workspace)
            cache.write([path])
            one = black.Cache.read(mode, workspace)
            assert not one.is_changed(path)
            two = black.Cache.read(short_mode, workspace)
            assert two.is_changed(path)

    def test_cache_key(self) -> None:
        # Test that all members of the mode enum affect the cache key.
        for field in fields(Mode):
            values: list[Any]
            if field.name == "target_versions":
                values = [
                    {TargetVersion.PY312},
                    {TargetVersion.PY313},
                ]
            elif field.name == "python_cell_magics":
                values = [{"magic1"}, {"magic2"}]
            elif field.name == "enabled_features":
                # If you are looking to remove one of these features, just
                # replace it with any other feature.
                values = [
                    {Preview.wrap_comprehension_in},
                    {Preview.string_processing},
                ]
            elif field.type is bool:
                values = [True, False]
            elif field.type is int:
                values = [1, 2]
            else:
                raise AssertionError(
                    f"Unhandled field type: {field.type} for field {field.name}"
                )
            modes = [replace(DEFAULT_MODE, **{field.name: value}) for value in values]
            keys = [mode.get_cache_key() for mode in modes]
            assert len(set(keys)) == len(modes)


def symlink_or_skip(link: Path, target: Path | str) -> None:
    """Create a symlink, or skip the test where the platform forbids one.

    Windows refuses symlink creation unless the process is elevated or
    Developer Mode is enabled, so these tests cannot run for an ordinary
    Windows contributor. Same treatment as test_broken_symlink, which has
    guarded this since GH #287.
    """
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError) as e:
        pytest.skip(f"Can't create symlinks: {e}")


def assert_collected_sources(
    src: Sequence[str | Path],
    expected: Sequence[str | Path],
    *,
    root: Path | None = None,
    exclude: str | None = None,
    include: str | None = None,
    extend_exclude: str | None = None,
    force_exclude: str | None = None,
    stdin_filename: str | None = None,
) -> None:
    gs_src = tuple(str(Path(s)) for s in src)
    gs_expected = [Path(s) for s in expected]
    gs_exclude = None if exclude is None else compile_pattern(exclude)
    gs_include = DEFAULT_INCLUDE if include is None else compile_pattern(include)
    gs_extend_exclude = (
        None if extend_exclude is None else compile_pattern(extend_exclude)
    )
    gs_force_exclude = None if force_exclude is None else compile_pattern(force_exclude)
    collected = black.get_sources(
        root=root or THIS_DIR,
        src=gs_src,
        quiet=False,
        verbose=False,
        include=gs_include,
        exclude=gs_exclude,
        extend_exclude=gs_extend_exclude,
        force_exclude=gs_force_exclude,
        report=black.Report(),
        stdin_filename=stdin_filename,
    )
    assert sorted(collected) == sorted(gs_expected)


class TestFileCollection:
    def test_include_exclude(self) -> None:
        path = THIS_DIR / "data" / "include_exclude_tests"
        src = [path]
        expected = [
            Path(path / "b/dont_exclude/a.py"),
            Path(path / "b/dont_exclude/a.pyi"),
        ]
        assert_collected_sources(
            src,
            expected,
            include=r"\.pyi?$",
            exclude=r"/exclude/|/\.definitely_exclude/",
        )

    def test_gitignore_used_as_default(self) -> None:
        base = Path(DATA_DIR / "include_exclude_tests")
        expected = [
            base / "b/.definitely_exclude/a.py",
            base / "b/.definitely_exclude/a.pyi",
        ]
        src = [base / "b/"]
        assert_collected_sources(src, expected, root=base, extend_exclude=r"/exclude/")

    def test_gitignore_used_on_multiple_sources(self) -> None:
        root = Path(DATA_DIR / "gitignore_used_on_multiple_sources")
        expected = [
            root / "dir1" / "b.py",
            root / "dir2" / "b.py",
        ]
        src = [root / "dir1", root / "dir2"]
        assert_collected_sources(src, expected, root=root)

    @patch("black.find_project_root", lambda *args: (THIS_DIR.resolve(), None))
    def test_exclude_for_issue_1572(self) -> None:
        # Exclude shouldn't touch files that were explicitly given to Black through the
        # CLI. Exclude is supposed to only apply to the recursive discovery of files.
        # https://github.com/psf/black/issues/1572
        path = DATA_DIR / "include_exclude_tests"
        src = [path / "b/exclude/a.py"]
        expected = [path / "b/exclude/a.py"]
        assert_collected_sources(src, expected, include="", exclude=r"/exclude/|a\.py")

    def test_gitignore_exclude(self) -> None:
        path = THIS_DIR / "data" / "include_exclude_tests"
        include = re.compile(r"\.pyi?$")
        exclude = re.compile(r"")
        report = black.Report()
        gitignore = GitIgnoreSpec.from_lines(
            ["exclude/", ".definitely_exclude", "!exclude/still_exclude/"]
        )
        sources: list[Path] = []
        expected = [
            Path(path / "b/dont_exclude/a.py"),
            Path(path / "b/dont_exclude/a.pyi"),
        ]
        this_abs = THIS_DIR.resolve()
        sources.extend(
            black.gen_python_files(
                path.iterdir(),
                this_abs,
                include,
                exclude,
                None,
                None,
                report,
                {path: gitignore},
                verbose=False,
                quiet=False,
            )
        )
        assert sorted(expected) == sorted(sources)

    def test_gitignore_reinclude(self) -> None:
        path = THIS_DIR / "data" / "include_exclude_tests"
        include = re.compile(r"\.pyi?$")
        exclude = re.compile(r"")
        report = black.Report()
        gitignore = GitIgnoreSpec.from_lines(
            ["*/exclude/*", ".definitely_exclude", "!*/exclude/still_exclude/"]
        )
        sources: list[Path] = []
        expected = [
            Path(path / "b/dont_exclude/a.py"),
            Path(path / "b/dont_exclude/a.pyi"),
            Path(path / "b/exclude/still_exclude/a.py"),
            Path(path / "b/exclude/still_exclude/a.pyi"),
        ]
        this_abs = THIS_DIR.resolve()
        sources.extend(
            black.gen_python_files(
                path.iterdir(),
                this_abs,
                include,
                exclude,
                None,
                None,
                report,
                {path: gitignore},
                verbose=False,
                quiet=False,
            )
        )
        assert sorted(expected) == sorted(sources)

    def test_gitignore_reinclude_root(self) -> None:
        path = THIS_DIR / "data" / "include_exclude_tests" / "b"
        include = re.compile(r"\.pyi?$")
        exclude = re.compile(r"")
        report = black.Report()
        gitignore = GitIgnoreSpec.from_lines(
            ["exclude/*", ".definitely_exclude", "!exclude/still_exclude/"]
        )
        sources: list[Path] = []
        expected = [
            Path(path / "dont_exclude/a.py"),
            Path(path / "dont_exclude/a.pyi"),
            Path(path / "exclude/still_exclude/a.py"),
            Path(path / "exclude/still_exclude/a.pyi"),
        ]
        this_abs = THIS_DIR.resolve()
        sources.extend(
            black.gen_python_files(
                path.iterdir(),
                this_abs,
                include,
                exclude,
                None,
                None,
                report,
                {path: gitignore},
                verbose=False,
                quiet=False,
            )
        )
        assert sorted(expected) == sorted(sources)

    def test_nested_gitignore(self) -> None:
        path = Path(THIS_DIR / "data" / "nested_gitignore_tests")
        include = re.compile(r"\.pyi?$")
        exclude = re.compile(r"")
        root_gitignore = black.files.get_gitignore(path)
        report = black.Report()
        expected: list[Path] = [
            Path(path / "x.py"),
            Path(path / "root/b.py"),
            Path(path / "root/c.py"),
            Path(path / "root/child/c.py"),
        ]
        this_abs = THIS_DIR.resolve()
        sources = list(
            black.gen_python_files(
                path.iterdir(),
                this_abs,
                include,
                exclude,
                None,
                None,
                report,
                {path: root_gitignore},
                verbose=False,
                quiet=False,
            )
        )
        assert sorted(expected) == sorted(sources)

    def test_nested_gitignore_directly_in_source_directory(self) -> None:
        # https://github.com/psf/black/issues/2598
        path = Path(DATA_DIR / "nested_gitignore_tests")
        src = Path(path / "root" / "child")
        expected = [src / "a.py", src / "c.py"]
        assert_collected_sources([src], expected)

    def test_invalid_gitignore(self) -> None:
        path = THIS_DIR / "data" / "invalid_gitignore_tests"
        empty_config = path / "pyproject.toml"
        result = BlackRunner().invoke(
            black.main, ["--verbose", "--config", str(empty_config), str(path)]
        )
        assert result.exit_code == 1
        assert result.stderr_bytes is not None

        gitignore = path / ".gitignore"
        assert re.search(
            f"Could not parse {gitignore}".replace("\\", "\\\\"),
            result.stderr_bytes.decode(),
            re.IGNORECASE if isinstance(gitignore, WindowsPath) else 0,
        )

    def test_invalid_nested_gitignore(self) -> None:
        path = THIS_DIR / "data" / "invalid_nested_gitignore_tests"
        empty_config = path / "pyproject.toml"
        result = BlackRunner().invoke(
            black.main, ["--verbose", "--config", str(empty_config), str(path)]
        )
        assert result.exit_code == 1
        assert result.stderr_bytes is not None

        gitignore = path / "a" / ".gitignore"
        assert re.search(
            f"Could not parse {gitignore}".replace("\\", "\\\\"),
            result.stderr_bytes.decode(),
            re.IGNORECASE if isinstance(gitignore, WindowsPath) else 0,
        )

    def test_gitignore_that_ignores_subfolders(self) -> None:
        # If gitignore with */* is in root
        root = Path(DATA_DIR / "ignore_subfolders_gitignore_tests" / "subdir")
        expected = [root / "b.py"]
        assert_collected_sources([root], expected, root=root)

        # If .gitignore with */* is nested
        root = Path(DATA_DIR / "ignore_subfolders_gitignore_tests")
        expected = [
            root / "a.py",
            root / "subdir" / "b.py",
        ]
        assert_collected_sources([root], expected, root=root)

        # If command is executed from outer dir
        root = Path(DATA_DIR / "ignore_subfolders_gitignore_tests")
        target = root / "subdir"
        expected = [target / "b.py"]
        assert_collected_sources([target], expected, root=root)

    def test_gitignore_that_ignores_directory(self) -> None:
        # If gitignore with a directory is in root
        root = Path(DATA_DIR, "ignore_directory_gitignore_tests")
        expected = [root / "z.py"]
        assert_collected_sources([root], expected, root=root)

    def test_gitignore_with_utf8_bom(self) -> None:
        # Git skips a UTF-8 byte order mark at the start of a .gitignore, so the first
        # pattern still applies. Some Windows tools save files with one.
        with TemporaryDirectory() as tempdir:
            root = Path(tempdir).resolve()
            (root / ".gitignore").write_bytes("ignored/\n".encode("utf-8-sig"))
            (root / "ignored").mkdir()
            (root / "ignored" / "a.py").write_text("a = 1\n", encoding="utf-8")
            (root / "kept.py").write_text("b = 2\n", encoding="utf-8")
            nested = root / "nested"
            nested.mkdir()
            (nested / ".gitignore").write_bytes("skip.py\n".encode("utf-8-sig"))
            (nested / "skip.py").write_text("c = 3\n", encoding="utf-8")
            (nested / "kept.py").write_text("d = 4\n", encoding="utf-8")

            expected = [root / "kept.py", nested / "kept.py"]
            assert_collected_sources([root], expected, root=root)

    def test_empty_include(self) -> None:
        path = DATA_DIR / "include_exclude_tests"
        src = [path]
        expected = [
            Path(path / "b/exclude/a.pie"),
            Path(path / "b/exclude/a.py"),
            Path(path / "b/exclude/a.pyi"),
            Path(path / "b/exclude/still_exclude/a.pie"),
            Path(path / "b/exclude/still_exclude/a.py"),
            Path(path / "b/exclude/still_exclude/a.pyi"),
            Path(path / "b/dont_exclude/a.pie"),
            Path(path / "b/dont_exclude/a.py"),
            Path(path / "b/dont_exclude/a.pyi"),
            Path(path / "b/.definitely_exclude/a.pie"),
            Path(path / "b/.definitely_exclude/a.py"),
            Path(path / "b/.definitely_exclude/a.pyi"),
            Path(path / ".gitignore"),
            Path(path / "pyproject.toml"),
        ]
        # Setting exclude explicitly to an empty string to block .gitignore usage.
        assert_collected_sources(src, expected, include="", exclude="")

    def test_include_absolute_path(self) -> None:
        path = DATA_DIR / "include_exclude_tests"
        src = [path]
        expected = [
            Path(path / "b/dont_exclude/a.pie"),
        ]
        assert_collected_sources(
            src, expected, root=path, include=r"^/b/dont_exclude/a\.pie$", exclude=""
        )

    def test_exclude_absolute_path(self) -> None:
        path = DATA_DIR / "include_exclude_tests"
        src = [path]
        expected = [
            Path(path / "b/dont_exclude/a.py"),
            Path(path / "b/exclude/still_exclude/a.py"),
            Path(path / "b/.definitely_exclude/a.py"),
        ]
        assert_collected_sources(
            src, expected, root=path, include=r"\.py$", exclude=r"^/b/exclude/a\.py$"
        )

    def test_extend_exclude(self) -> None:
        path = DATA_DIR / "include_exclude_tests"
        src = [path]
        expected = [
            Path(path / "b/exclude/a.py"),
            Path(path / "b/exclude/still_exclude/a.py"),
            Path(path / "b/dont_exclude/a.py"),
        ]
        assert_collected_sources(
            src, expected, exclude=r"\.pyi$", extend_exclude=r"\.definitely_exclude"
        )

    @pytest.mark.incompatible_with_mypyc
    def test_symlinks(self) -> None:
        root = THIS_DIR.resolve()
        include = re.compile(black.DEFAULT_INCLUDES)
        exclude = re.compile(black.DEFAULT_EXCLUDES)
        report = black.Report()
        gitignore = GitIgnoreSpec.from_lines([])

        regular = MagicMock()
        regular.relative_to.return_value = Path("regular.py")
        regular.resolve.return_value = root / "regular.py"
        regular.is_dir.return_value = False
        regular.is_file.return_value = True

        outside_root_symlink = MagicMock()
        outside_root_symlink.relative_to.return_value = Path("symlink.py")
        outside_root_symlink.resolve.return_value = Path("/nowhere")
        outside_root_symlink.is_dir.return_value = False
        outside_root_symlink.is_file.return_value = True

        ignored_symlink = MagicMock()
        ignored_symlink.relative_to.return_value = Path(".mypy_cache") / "symlink.py"
        ignored_symlink.is_dir.return_value = False
        ignored_symlink.is_file.return_value = True

        # A symlink that has an excluded name, but points to an included name
        symlink_excluded_name = MagicMock()
        symlink_excluded_name.relative_to.return_value = Path("excluded_name")
        symlink_excluded_name.resolve.return_value = root / "included_name.py"
        symlink_excluded_name.is_dir.return_value = False
        symlink_excluded_name.is_file.return_value = True

        # A symlink that has an included name, but points to an excluded name
        symlink_included_name = MagicMock()
        symlink_included_name.relative_to.return_value = Path("included_name.py")
        symlink_included_name.resolve.return_value = root / "excluded_name"
        symlink_included_name.is_dir.return_value = False
        symlink_included_name.is_file.return_value = True

        path = MagicMock()
        path.iterdir.return_value = [
            regular,
            outside_root_symlink,
            ignored_symlink,
            symlink_excluded_name,
            symlink_included_name,
        ]

        files = list(
            black.gen_python_files(
                path.iterdir(),
                root,
                include,
                exclude,
                None,
                None,
                report,
                {path: gitignore},
                verbose=False,
                quiet=False,
            )
        )
        assert files == [regular, symlink_included_name]

        path.iterdir.assert_called_once()
        outside_root_symlink.resolve.assert_called_once()
        ignored_symlink.resolve.assert_not_called()

    def test_get_sources_symlink_and_force_exclude(self) -> None:
        with TemporaryDirectory() as tempdir:
            tmp = Path(tempdir).resolve()
            actual = tmp / "actual"
            actual.mkdir()
            symlink = tmp / "symlink"
            symlink_or_skip(symlink, actual)

            actual_proj = actual / "project"
            actual_proj.mkdir()
            (actual_proj / "module.py").write_text("print('hello')", encoding="utf-8")

            symlink_proj = symlink / "project"

            with change_directory(symlink_proj):
                assert_collected_sources(
                    src=["module.py"],
                    root=symlink_proj.resolve(),
                    expected=["module.py"],
                )

                absolute_module = symlink_proj / "module.py"
                assert_collected_sources(
                    src=[absolute_module],
                    root=symlink_proj.resolve(),
                    expected=[absolute_module],
                )

                # a few tricky tests for force_exclude
                flat_symlink = symlink_proj / "symlink_module.py"
                symlink_or_skip(flat_symlink, actual_proj / "module.py")
                assert_collected_sources(
                    src=[flat_symlink],
                    root=symlink_proj.resolve(),
                    force_exclude=r"/symlink_module.py",
                    expected=[],
                )

                target = actual_proj / "target"
                target.mkdir()
                (target / "another.py").write_text("print('hello')", encoding="utf-8")
                symlink_or_skip(symlink_proj / "nested", target)

                assert_collected_sources(
                    src=[symlink_proj / "nested" / "another.py"],
                    root=symlink_proj.resolve(),
                    force_exclude=r"nested",
                    expected=[],
                )
                assert_collected_sources(
                    src=[symlink_proj / "nested" / "another.py"],
                    root=symlink_proj.resolve(),
                    force_exclude=r"target",
                    expected=[symlink_proj / "nested" / "another.py"],
                )

    def test_get_sources_force_exclude_with_parent_dir_path(self) -> None:
        with TemporaryDirectory() as tempdir:
            root = Path(tempdir).resolve()
            (root / "pyproject.toml").write_text("[tool.black]", encoding="utf-8")
            (root / "src").mkdir()
            (root / "generated").mkdir()
            (root / "generated" / "gen.py").write_text("x = 1", encoding="utf-8")
            (root / "other").mkdir()
            (root / "other" / "ok.py").write_text("x = 1", encoding="utf-8")

            srcs: list[str | Path] = [
                "../generated/gen.py",
                root / "src" / ".." / "generated" / "gen.py",
            ]
            with change_directory(root / "src"):
                for src in srcs:
                    assert_collected_sources(
                        src=[src],
                        root=root,
                        force_exclude=r"^/generated/",
                        expected=[],
                    )
                assert_collected_sources(
                    src=["-"],
                    root=root,
                    force_exclude=r"^/generated/",
                    stdin_filename="../generated/gen.py",
                    expected=[],
                )
                assert_collected_sources(
                    src=["../other/ok.py"],
                    root=root,
                    force_exclude=r"^/generated/",
                    expected=["../other/ok.py"],
                )

    def test_get_sources_parent_dir_path_through_symlink(self) -> None:
        # link/../../a/x/mod.py is root/a/x/mod.py on disk, but collapsing the
        # ".." without following the symlink would leave the root.
        with TemporaryDirectory() as tempdir:
            root = Path(tempdir).resolve() / "root"
            (root / "a" / "b").mkdir(parents=True)
            (root / "a" / "x").mkdir()
            (root / "a" / "x" / "mod.py").write_text("x = 1", encoding="utf-8")
            (root / "pyproject.toml").write_text("[tool.black]", encoding="utf-8")
            symlink_or_skip(root / "link", root / "a" / "b")

            # Windows removes ".." before following symlinks, so there the path
            # points outside the root to a file that doesn't exist.
            src = "link/../../a/x/mod.py"
            expected = [] if sys.platform == "win32" else [src]
            with change_directory(root):
                assert_collected_sources(
                    src=[src],
                    root=root,
                    force_exclude=r"^/generated/",
                    expected=expected,
                )

    def test_get_sources_with_stdin_symlink_outside_root(
        self,
    ) -> None:
        with TemporaryDirectory() as tempdir:
            tmp = Path(tempdir).resolve()

            root = tmp / "root"
            root.mkdir()
            (root / "pyproject.toml").write_text("[tool.black]", encoding="utf-8")

            target = tmp / "outside_root" / "a.py"
            target.parent.mkdir()
            target.write_text("print('hello')", encoding="utf-8")
            symlink_or_skip(root / "a.py", target)

            stdin_filename = str(root / "a.py")
            assert_collected_sources(
                root=root,
                src=["-"],
                expected=[],
                stdin_filename=stdin_filename,
            )

    def test_get_sources_with_stdin(self) -> None:
        src = ["-"]
        expected = ["-"]
        assert_collected_sources(
            src,
            root=THIS_DIR.resolve(),
            expected=expected,
            include="",
            exclude=r"/exclude/|a\.py",
        )

    def test_get_sources_with_stdin_filename(self) -> None:
        src = ["-"]
        stdin_filename = str(THIS_DIR / "data/collections.py")
        expected = [f"__BLACK_STDIN_FILENAME__{stdin_filename}"]
        assert_collected_sources(
            src,
            root=THIS_DIR.resolve(),
            expected=expected,
            exclude=r"/exclude/a\.py",
            stdin_filename=stdin_filename,
        )

    def test_get_sources_with_stdin_filename_and_exclude(self) -> None:
        # Exclude shouldn't exclude stdin_filename since it is mimicking the
        # file being passed directly. This is the same as
        # test_exclude_for_issue_1572
        path = DATA_DIR / "include_exclude_tests"
        src = ["-"]
        stdin_filename = str(path / "b/exclude/a.py")
        expected = [f"__BLACK_STDIN_FILENAME__{stdin_filename}"]
        assert_collected_sources(
            src,
            root=THIS_DIR.resolve(),
            expected=expected,
            exclude=r"/exclude/|a\.py",
            stdin_filename=stdin_filename,
        )

    def test_get_sources_with_stdin_filename_and_extend_exclude(self) -> None:
        # Extend exclude shouldn't exclude stdin_filename since it is mimicking the
        # file being passed directly. This is the same as
        # test_exclude_for_issue_1572
        src = ["-"]
        path = THIS_DIR / "data" / "include_exclude_tests"
        stdin_filename = str(path / "b/exclude/a.py")
        expected = [f"__BLACK_STDIN_FILENAME__{stdin_filename}"]
        assert_collected_sources(
            src,
            root=THIS_DIR.resolve(),
            expected=expected,
            extend_exclude=r"/exclude/|a\.py",
            stdin_filename=stdin_filename,
        )

    def test_get_sources_with_stdin_filename_and_force_exclude(self) -> None:
        # Force exclude should exclude the file when passing it through
        # stdin_filename
        path = THIS_DIR / "data" / "include_exclude_tests"
        stdin_filename = str(path / "b/exclude/a.py")
        assert_collected_sources(
            src=["-"],
            root=THIS_DIR.resolve(),
            expected=[],
            force_exclude=r"/exclude/|a\.py",
            stdin_filename=stdin_filename,
        )

    def test_get_sources_with_stdin_filename_and_force_exclude_and_symlink(
        self,
    ) -> None:
        # Force exclude should exclude a symlink based on the symlink, not its target
        with TemporaryDirectory() as tempdir:
            tmp = Path(tempdir).resolve()
            (tmp / "exclude").mkdir()
            (tmp / "exclude" / "a.py").write_text("print('hello')", encoding="utf-8")
            symlink_or_skip(tmp / "symlink.py", tmp / "exclude" / "a.py")

            stdin_filename = str(tmp / "symlink.py")
            expected = [f"__BLACK_STDIN_FILENAME__{stdin_filename}"]
            with change_directory(tmp):
                assert_collected_sources(
                    src=["-"],
                    root=tmp,
                    expected=expected,
                    force_exclude=r"exclude/a\.py",
                    stdin_filename=stdin_filename,
                )


class TestDeFactoAPI:
    """Test that certain symbols that are commonly used externally keep working.

    We don't (yet) formally expose an API (see issue #779), but we should endeavor to
    keep certain functions that external users commonly rely on working.

    """

    def test_format_str(self) -> None:
        # format_str and Mode should keep working
        assert (
            black.format_str("print('hello')", mode=black.Mode()) == 'print("hello")\n'
        )

        # you can pass line length
        assert (
            black.format_str("print('hello')", mode=black.Mode(line_length=42))
            == 'print("hello")\n'
        )

        # invalid input raises InvalidInput
        with pytest.raises(black.InvalidInput):
            black.format_str("syntax error", mode=black.Mode())

    def test_format_file_contents(self) -> None:
        # You probably should be using format_str() instead, but let's keep
        # this one around since people do use it
        assert (
            black.format_file_contents("x=1", fast=True, mode=black.Mode()) == "x = 1\n"
        )

        with pytest.raises(black.NothingChanged):
            black.format_file_contents("x = 1\n", fast=True, mode=black.Mode())

    def test_subscript_chain_long_line_performance(self) -> None:
        # Issue #5270: consecutive subscript trailers should not trigger quadratic
        # RHS omit search. Without pruning unreachable omits, right_hand_split is
        # called quadratically (>2500 times for n=100). With prefix pruning, calls
        # remain linearly bounded (O(n)).
        n = 100
        code = "x = a" + "".join(f"[{i}]" for i in range(n))
        with patch(
            "black.linegen.right_hand_split", wraps=black.linegen.right_hand_split
        ) as mock_rhs:
            black.format_str(code, mode=black.Mode())
        assert mock_rhs.call_count < 2 * n


class TestASTSafety(BlackBaseTestCase):
    def check_ast_equivalence(
        self, source: str, dest: str, *, should_fail: bool = False
    ) -> None:
        # If we get a failure, make sure it's not because the code itself
        # is invalid, since that will also cause assert_equivalent() to throw
        # ASTSafetyError.
        source = textwrap.dedent(source)
        dest = textwrap.dedent(dest)
        black.parse_ast(source)
        black.parse_ast(dest)
        if should_fail:
            with self.assertRaises(ASTSafetyError):
                black.assert_equivalent(source, dest)
        else:
            black.assert_equivalent(source, dest)

    def test_assert_equivalent_basic(self) -> None:
        self.check_ast_equivalence("{}", "None", should_fail=True)
        self.check_ast_equivalence("1+2", "1    +   2")
        self.check_ast_equivalence("hi # comment", "hi")

    def test_assert_equivalent_del(self) -> None:
        self.check_ast_equivalence("del (a, b)", "del a, b")

    def test_assert_equivalent_strings(self) -> None:
        self.check_ast_equivalence('x = "x"', 'x = " x "', should_fail=True)
        self.check_ast_equivalence(
            '''
            """docstring  """
            ''',
            '''
            """docstring"""
            ''',
        )
        self.check_ast_equivalence(
            '''
            """docstring  """
            ''',
            '''
            """ddocstring"""
            ''',
            should_fail=True,
        )
        self.check_ast_equivalence(
            '''
            class A:
                """

                docstring


                """
            ''',
            '''
            class A:
                """docstring"""
            ''',
        )
        self.check_ast_equivalence(
            """
            def f():
                " docstring  "
            """,
            '''
            def f():
                """docstring"""
            ''',
        )
        self.check_ast_equivalence(
            """
            async def f():
                "   docstring  "
            """,
            '''
            async def f():
                """docstring"""
            ''',
        )
        self.check_ast_equivalence(
            """
            if __name__ == "__main__":
                "  docstring-like  "
            """,
            '''
            if __name__ == "__main__":
                """docstring-like"""
            ''',
        )
        self.check_ast_equivalence(r'def f(): r" \n "', r'def f(): "\\n"')
        self.check_ast_equivalence('try: pass\nexcept: " x "', 'try: pass\nexcept: "x"')

        self.check_ast_equivalence(
            'def foo(): return " x "', 'def foo(): return "x"', should_fail=True
        )

    def test_assert_equivalent_fstring(self) -> None:
        major, minor = sys.version_info[:2]
        if major < 3 or (major == 3 and minor < 12):
            pytest.skip("relies on 3.12+ syntax")
        # https://github.com/psf/black/issues/4268
        self.check_ast_equivalence(
            """print(f"{"|".join([a,b,c])}")""",
            """print(f"{" | ".join([a,b,c])}")""",
            should_fail=True,
        )
        self.check_ast_equivalence(
            """print(f"{"|".join(['a','b','c'])}")""",
            """print(f"{" | ".join(['a','b','c'])}")""",
            should_fail=True,
        )

    def test_equivalency_ast_parse_failure_includes_error(self) -> None:
        with pytest.raises(SourceASTParseError) as err:
            black.assert_equivalent("a«»a  = 1", "a«»a  = 1")

        err.match("--safe")
        # Unfortunately the SyntaxError message has changed in newer versions so we
        # can't match it directly.
        err.match("invalid character")
        err.match(r"\(<unknown>, line 1\)")

    def test_target_version_exceeds_runtime_warning(self) -> None:
        max_target = max(TargetVersion, key=lambda tv: tv.value)
        if sys.version_info[1] >= max_target.value:
            pytest.skip("no target version higher than runtime available")
        target_name = f"py3{sys.version_info[1] + 1}"
        code = "x = 1\n"
        args = ["--target-version", target_name, "--code", code]
        result = BlackRunner().invoke(black.main, args)
        stderr = result.stderr_bytes.decode() if result.stderr_bytes else ""
        assert "Warning:" in stderr

    def test_target_version_exceeds_runtime_no_warning_with_fast(self) -> None:
        max_target = max(TargetVersion, key=lambda tv: tv.value)
        if sys.version_info[1] >= max_target.value:
            pytest.skip("no target version higher than runtime available")
        target_name = f"py3{sys.version_info[1] + 1}"
        code = "x = 1\n"
        args = ["--fast", "--target-version", target_name, "--code", code]
        result = BlackRunner().invoke(black.main, args)
        stderr = result.stderr_bytes.decode() if result.stderr_bytes else ""
        assert "Warning:" not in stderr

    def test_target_version_at_runtime_no_warning(self) -> None:
        current_minor = sys.version_info[1]
        target_name = f"py3{current_minor}"
        code = "x = 1\n"
        args = ["--target-version", target_name, "--code", code]
        result = BlackRunner().invoke(black.main, args)
        stderr = result.stderr_bytes.decode() if result.stderr_bytes else ""
        assert "Warning:" not in stderr

    def test_mixed_target_versions_with_runtime_no_warning(self) -> None:
        """Regression test for #5164: no spurious warning when target includes
        the runtime version alongside higher versions."""
        current_minor = sys.version_info[1]
        higher_target = f"py3{current_minor + 1}"
        runtime_target = f"py3{current_minor}"
        code = "x = 1\n"
        args = [
            "--target-version",
            runtime_target,
            "--target-version",
            higher_target,
            "--code",
            code,
        ]
        result = BlackRunner().invoke(black.main, args)
        stderr = result.stderr_bytes.decode() if result.stderr_bytes else ""
        assert "Warning:" not in stderr

    @pytest.mark.incompatible_with_mypyc
    def test_target_version_exceeds_runtime_clear_error_message(self) -> None:
        max_target = max(TargetVersion, key=lambda tv: tv.value)
        if sys.version_info[1] >= max_target.value:
            pytest.skip("no target version higher than runtime available")
        future_target = TargetVersion[f"PY3{sys.version_info[1] + 1}"]
        mode = Mode(target_versions={future_target})
        with patch.object(
            black,
            "assert_equivalent",
            side_effect=ASTSafetyError("mocked parse failure"),
        ):
            with pytest.raises(ASTSafetyError) as exc_info:
                black.check_stability_and_equivalence("x = 1\n", "x = 1\n", mode=mode)
            assert "INTERNAL ERROR" not in str(exc_info.value)


try:
    with open(black.__file__, encoding="utf-8") as _bf:
        black_source_lines = _bf.readlines()
except UnicodeDecodeError:
    if not black.COMPILED:
        raise


def tracefunc(
    frame: types.FrameType, event: str, arg: Any
) -> Callable[[types.FrameType, str, Any], Any]:
    """Show function calls `from black/__init__.py` as they happen.

    Register this with `sys.settrace()` in a test you're debugging.
    """
    if event != "call":
        return tracefunc

    stack = len(inspect.stack()) - 19
    stack *= 2
    filename = frame.f_code.co_filename
    lineno = frame.f_lineno
    func_sig_lineno = lineno - 1
    funcname = black_source_lines[func_sig_lineno].strip()
    while funcname.startswith("@"):
        func_sig_lineno += 1
        funcname = black_source_lines[func_sig_lineno].strip()
    if "black/__init__.py" in filename:
        print(f"{' ' * stack}{lineno}:{funcname}")
    return tracefunc


def test_supports_feature_requires_target_version() -> None:
    from black.mode import Feature, supports_feature

    with pytest.raises(ValueError, match="At least one target Python version"):
        supports_feature(set(), Feature.TRAILING_COMMA_IN_CALL)


def test_cache_stat_error_is_a_miss(tmp_path: Path) -> None:
    """An OSError when checking the cache file (e.g. file name too long,
    see #4172 and #4174) must be a cache miss, not a formatting failure."""
    from unittest.mock import patch

    cache_file = get_cache_file(DEFAULT_MODE, tmp_path)
    with patch.object(type(cache_file), "exists", side_effect=OSError("too long")):
        cache = black.Cache.read(DEFAULT_MODE, tmp_path)
    assert cache.file_data == {}


def test_find_project_root_hg_directory(tmp_path: Path) -> None:
    """A .hg directory marks the project root, like .git (files.py 99-101)."""
    repo = tmp_path / "repo"
    src = repo / "src"
    src.mkdir(parents=True)
    (repo / ".hg").mkdir()
    src_file = src / "foo.py"
    src_file.touch()
    assert black.find_project_root((src_file,)) == (repo.resolve(), ".hg directory")


def test_symlink_outside_root_is_reported(tmp_path: Path) -> None:
    """A symlink outside the root is ignored and reported (files.py 300-305)."""
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside.py"
    outside.write_text("x = 1\n", encoding="utf-8")
    link = root / "link.py"
    symlink_or_skip(link, outside)
    report = MagicMock()
    assert black.files.resolves_outside_root_or_cannot_stat(link, root, report) is True
    report.path_ignored.assert_called_once_with(
        link, f"is a symbolic link that points outside {root}"
    )
    assert black.files.resolves_outside_root_or_cannot_stat(link, root) is True


def test_unresolvable_path_is_reported(tmp_path: Path) -> None:
    """A path that cannot be resolved is ignored as unreadable (files.py 292-297)."""
    report = MagicMock()
    with patch.object(Path, "resolve", side_effect=OSError("cannot stat")):
        assert (
            black.files.resolves_outside_root_or_cannot_stat(
                tmp_path / "f.py", tmp_path, report
            )
            is True
        )
    reason = report.path_ignored.call_args[0][1]
    assert reason.startswith("cannot be read because")
    with patch.object(Path, "resolve", side_effect=OSError("cannot stat")):
        assert (
            black.files.resolves_outside_root_or_cannot_stat(
                tmp_path / "g.py", tmp_path
            )
            is True
        )


def test_ipynb_skipped_without_jupyter_deps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A notebook is skipped without Jupyter dependencies (files.py 443-446)."""
    monkeypatch.setattr(
        "black.files.jupyter_dependencies_are_installed", lambda warn: False

import ast
import asyncio
import doctest
import inspect
import io
import itertools
import logging
import multiprocessing
import os
import pickle
import re
import signal
import subprocess
import sys
import textwrap
import types
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import Executor, Future, ThreadPoolExecutor
from contextlib import contextmanager, redirect_stderr
from dataclasses import fields, replace
from importlib.metadata import version as imp_version
from io import BytesIO
from pathlib import Path, WindowsPath
from platform import system
from tempfile import NamedTemporaryFile, TemporaryDirectory
from typing import Any, TypeVar
from unittest.mock import MagicMock, patch

import click
import pytest
from click import unstyle
from click.testing import CliRunner as _CliRunner
from packaging.version import Version
from pathspec import GitIgnoreSpec

import black
import black.files
from black import Feature, TargetVersion
from black import re_compile_maybe_verbose as compile_pattern
from black.cache import FileData, get_cache_dir, get_cache_file
from black.debug import DebugVisitor
from black.mode import Mode, Preview
from black.output import color_diff, diff
from black.parsing import ASTSafetyError, SourceASTParseError
from black.report import Report
from black.strings import lines_with_leading_tabs_expanded

# Import other test classes
from tests.util import (
    DATA_DIR,
    DEFAULT_MODE,
    DETERMINISTIC_HEADER,
    PROJECT_ROOT,
    PY36_VERSIONS,
    THIS_DIR,
    BlackBaseTestCase,
    assert_format,
    change_directory,
    dump_to_stderr,
    ff,
    fs,
    get_case_path,
    read_data,
    read_data_from_file,
)

THIS_FILE = Path(__file__)
EMPTY_CONFIG = THIS_DIR / "data" / "empty_pyproject.toml"
PY36_ARGS = [f"--target-version={version.name.lower()}" for version in PY36_VERSIONS]
DEFAULT_EXCLUDE = black.re_compile_maybe_verbose(black.const.DEFAULT_EXCLUDES)
DEFAULT_INCLUDE = black.re_compile_maybe_verbose(black.const.DEFAULT_INCLUDES)
T = TypeVar("T")
R = TypeVar("R")

# Match the time output in a diff, but nothing else
DIFF_TIME = re.compile(r"\t[\d\-:+\. ]+")


@contextmanager
def cache_dir(exists: bool = True) -> Iterator[Path]:
    with TemporaryDirectory() as workspace:
        cache_dir = Path(workspace)
        if not exists:
            cache_dir = cache_dir / "new"
        with patch("black.cache.CACHE_DIR", cache_dir):
            yield cache_dir


@contextmanager
def event_loop() -> Iterator[None]:
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        yield

    finally:
        loop.close()


class FakeContext(click.Context):
    """A fake click Context for when calling functions that need it."""

    def __init__(self) -> None:
        self.default_map: dict[str, Any] = {}
        self.params: dict[str, Any] = {}
        self.command: click.Command = black.main
        # Dummy root, since most of the tests don't care about it
        self.obj: dict[str, Any] = {"root": PROJECT_ROOT}


class BlackRunner(_CliRunner):
    """Make sure STDOUT and STDERR are kept separate when testing Black via its CLI."""

    def __init__(self) -> None:
        if Version(imp_version("click")) >= Version("8.2.0"):
            super().__init__()
        else:
            super().__init__(mix_stderr=False)  # type: ignore


def invokeBlack(
    args: list[str], exit_code: int = 0, ignore_config: bool = True
) -> None:
    runner = BlackRunner()
    if ignore_config:
        args = ["--verbose", "--config", str(THIS_DIR / "empty.toml"), *args]
    result = runner.invoke(black.main, args, catch_exceptions=False)
    assert result.stdout_bytes is not None
    assert result.stderr_bytes is not None
    msg = (
        f"Failed with args: {args}\n"
        f"stdout: {result.stdout_bytes.decode()!r}\n"
        f"stderr: {result.stderr_bytes.decode()!r}\n"
        f"exception: {result.exception}"
    )
    assert result.exit_code == exit_code, msg


def docstring_value(source: str) -> str:
    # Not ast.get_docstring(): its default clean=True runs inspect.cleandoc,
    # which trims exactly the whitespace these tests are about.
    node = ast.parse(source).body[0]
    assert isinstance(node, ast.FunctionDef)
    expr = node.body[0]
    assert isinstance(expr, ast.Expr)
    assert isinstance(expr.value, ast.Constant)
    return str(expr.value.value)


@pytest.mark.parametrize("preview", [False, True])
@pytest.mark.parametrize(
    ("filename", "attempted"),
    [("docstring_doctest_whitespace", 6), ("docstring_doctest_tabs", 18)],
)
def test_docstring_doctests_remain_executable(
    preview: bool, filename: str, attempted: int
) -> None:
    source, _ = read_data("cases", filename)
    formatted = black.format_str(source, mode=Mode(preview=preview))

    for code in (source, formatted):
        runner = doctest.DocTestRunner()
        output = io.StringIO()
        for node in ast.walk(ast.parse(code)):
            if isinstance(node, ast.FunctionDef):
                # clean=False preserves the whitespace being tested.
                docstring = ast.get_docstring(node, clean=False)
                assert docstring is not None
                test = doctest.DocTestParser().get_doctest(
                    docstring, {}, node.name, "example.py", 0
                )
                runner.run(test, out=output.write)
        assert runner.tries == attempted
        assert runner.failures == 0, output.getvalue()


def test_docstring_with_custom_doctest_option(monkeypatch: pytest.MonkeyPatch) -> None:
    source, expected = read_data("cases", "docstring_doctest_custom_option")
    process = subprocess.run(
        [
            sys.executable,
            "-m",
            "black",
            "--config",
            str(EMPTY_CONFIG),
            "--code",
            source,
        ],
        capture_output=True,
        encoding="utf-8",
        check=True,
    )
    formatted = process.stdout
    assert formatted == expected

    # An external runner can register options that the Black subprocess did not know.
    monkeypatch.setattr(
        doctest, "OPTIONFLAGS_BY_NAME", doctest.OPTIONFLAGS_BY_NAME.copy()
    )
    doctest.register_optionflag("BLACK_TEST_OPTION")
    for code in (source, formatted):
        test = doctest.DocTestParser().get_doctest(
            docstring_value(code),
            {},
            "f",
            "example.py",
            0,
        )
        output = io.StringIO()
        result = doctest.DocTestRunner().run(test, out=output.write)
        assert result.attempted == 1
        assert result.failed == 0, output.getvalue()


def test_fmt_off_reindent_reports_black_not_the_user(tmp_path: Path) -> None:
    """Black must own the error when its own output fails to parse.

    Reindenting to 4 spaces stops at a ``# fmt: off`` region, so the result can
    mix indent widths and fail the forced second pass. That parse failure is
    Black's, but it used to surface as ``cannot parse: <user file>:<line>``,
    which is exactly what a genuine syntax error in the user's source looks
    like.
    """
    source = tmp_path / "reindent.py"
    source.write_text(
        'if __name__ == "__main__":\n'
        "  foo = 3\n"
        "  # fmt: off\n"
        "  bar = 1\n"
        "  baz  =  2\n"
        "  # fmt: on\n"
        "  qux = 4\n",
        encoding="utf8",
    )
    # the file itself is valid Python; only Black's own output is not
    ast.parse(source.read_text(encoding="utf8"))

    result = BlackRunner().invoke(
        black.main, ["--config", str(THIS_DIR / "empty.toml"), str(source)]
    )

    assert result.exit_code == 123
    # the internal error must come first, so the parse location that follows is
    # read as part of it rather than as a syntax error in the user's file
    assert result.stderr.startswith("error: INTERNAL ERROR:")
    assert "produced invalid code" in result.stderr
    assert "https://github.com/psf/black/issues" in result.stderr
    # the parse location is kept, it points into Black's output
    assert f"cannot parse: {source}:" in result.stderr


def test_invalid_input_error_includes_path_location(tmp_path: Path) -> None:
    source = tmp_path / "invalid.py"
    source.write_text("return if you can\n", encoding="utf8")

    result = BlackRunner().invoke(
        black.main, ["--config", str(THIS_DIR / "empty.toml"), str(source)]
    )

    assert result.exit_code == 123
    assert (
        f"error: cannot parse: {source}:1:7\n"
        "    return if you can\n"
        "          ^\n"
        "ParseError: bad input\n"
        in result.stderr
    )

    second_source = tmp_path / "also_invalid.py"
    second_source.write_text("print(\n", encoding="utf8")
    result = BlackRunner().invoke(
        black.main,
        [
            "--config",
            str(THIS_DIR / "empty.toml"),
            str(source),
            str(second_source),
        ],
    )

    assert result.exit_code == 123
    assert f"error: cannot parse: {source}:1:7\n" in result.stderr
    assert f"error: cannot parse: {second_source}:1:6\n" in result.stderr


def test_invalid_input_error_line_number_with_leading_blank_lines(
    tmp_path: Path,
) -> None:
    source = tmp_path / "leading_blank.py"
    source.write_text("\n\n\ndef f(:\n    pass\n", encoding="utf8")

    result = BlackRunner().invoke(
        black.main, ["--config", str(THIS_DIR / "empty.toml"), str(source)]
    )

    assert result.exit_code == 123
    assert (
        f"error: cannot parse: {source}:4:6\n"
        "    def f(:\n"
        "         ^\n"
        "ParseError: bad input\n"
        in result.stderr
    )


def test_form_feed_on_first_line_is_retained() -> None:
    # The parse tree keeps line 1, so a standalone form feed there survives (#4021).
    source = "\f\n\nprint ( 'a' )\n"
    expected = '\f\nprint("a")\n'

    assert_format(source, expected)


class BlackTestCase(BlackBaseTestCase):
    invokeBlack = staticmethod(invokeBlack)

    def test_empty_ff(self) -> None:
        expected = ""
        tmp_file = Path(black.dump_to_file())
        try:
            self.assertFalse(ff(tmp_file, write_back=black.WriteBack.YES))
            actual = tmp_file.read_text(encoding="utf-8")
        finally:
            os.unlink(tmp_file)
        self.assertFormatEqual(expected, actual)

    @patch("black.dump_to_file", dump_to_stderr)
    def test_one_empty_line(self) -> None:
        for nl in ["\n", "\r\n"]:
            source = expected = nl
            assert_format(source, expected)

    def test_one_empty_line_ff(self) -> None:
        for nl in ["\n", "\r\n"]:
            expected = nl
            tmp_file = Path(black.dump_to_file(nl))
            if system() == "Windows":
                # Writing files in text mode automatically uses the system newline,
                # but in this case we don't want this for testing reasons. See:
                # https://github.com/psf/black/pull/3348
                with open(tmp_file, "wb") as f:
                    f.write(nl.encode("utf-8"))
            try:
                self.assertFalse(ff(tmp_file, write_back=black.WriteBack.YES))
                with open(tmp_file, "rb") as f:
                    actual = f.read().decode("utf-8")
            finally:
                os.unlink(tmp_file)
            self.assertFormatEqual(expected, actual)

    def test_piping(self) -> None:
        _, source, expected = read_data_from_file(
            PROJECT_ROOT / "src/black/__init__.py"
        )
        result = BlackRunner().invoke(
            black.main,
            [
                "-",
                "--fast",
                f"--line-length={black.DEFAULT_LINE_LENGTH}",
                f"--config={EMPTY_CONFIG}",
            ],
            input=BytesIO(source.encode("utf-8")),
        )
        self.assertEqual(result.exit_code, 0)
        self.assertFormatEqual(expected, result.stdout)
        if source != result.stdout:
            black.assert_equivalent(source, result.stdout)
            black.assert_stable(source, result.stdout, DEFAULT_MODE)

    def test_piping_diff(self) -> None:
        diff_header = re.compile(
            r"(STDIN|STDOUT)\t\d\d\d\d-\d\d-\d\d \d\d:\d\d:\d\d\.\d\d\d\d\d\d"
            r"\+\d\d:\d\d"
        )
        source, _ = read_data("cases", "expression.py")
        expected, _ = read_data("cases", "expression.diff")
        args = [
            "-",
            "--fast",
            f"--line-length={black.DEFAULT_LINE_LENGTH}",
            "--diff",
            f"--config={EMPTY_CONFIG}",
        ]
        result = BlackRunner().invoke(
            black.main, args, input=BytesIO(source.encode("utf-8"))
        )
        self.assertEqual(result.exit_code, 0)
        actual = diff_header.sub(DETERMINISTIC_HEADER, result.stdout)
        actual = actual.rstrip() + "\n"  # the diff output has a trailing space
        self.assertEqual(expected, actual)

    def test_piping_diff_with_color(self) -> None:
        source, _ = read_data("cases", "expression.py")
        args = [
            "-",
            "--fast",
            f"--line-length={black.DEFAULT_LINE_LENGTH}",
            "--diff",
            "--color",
            f"--config={EMPTY_CONFIG}",
        ]
        result = BlackRunner().invoke(
            black.main, args, input=BytesIO(source.encode("utf-8"))
        )
        actual = result.output
        # Again, the contents are checked in a different test, so only look for colors.
        self.assertIn("\033[1m", actual)
        self.assertIn("\033[36m", actual)
        self.assertIn("\033[32m", actual)
        self.assertIn("\033[31m", actual)
        self.assertIn("\033[0m", actual)

    def test_piping_diff_with_color_respects_no_color(self) -> None:
        source, _ = read_data("cases", "expression.py")
        args = [
            "-",
            "--fast",
            f"--line-length={black.DEFAULT_LINE_LENGTH}",
            "--diff",
            "--color",
            f"--config={EMPTY_CONFIG}",
        ]
        with patch.dict(os.environ, {"NO_COLOR": "1"}):
            result = BlackRunner().invoke(
                black.main, args, input=BytesIO(source.encode("utf-8"))
            )
        actual = result.output
        self.assertNotIn("\033[", actual)

    def test_pep_572_version_detection(self) -> None:
        source, _ = read_data("cases", "pep_572")
        root = black.lib2to3_parse(source)
        features = black.get_features_used(root)
        self.assertIn(black.Feature.ASSIGNMENT_EXPRESSIONS, features)
        versions = black.detect_target_versions(root)
        self.assertIn(black.TargetVersion.PY38, versions)

    def test_pep_695_version_detection(self) -> None:
        for file in ("type_aliases", "type_params"):
            source, _ = read_data("cases", file)
            root = black.lib2to3_parse(source)
            features = black.get_features_used(root)
            self.assertIn(black.Feature.TYPE_PARAMS, features)
            versions = black.detect_target_versions(root)
            self.assertIn(black.TargetVersion.PY312, versions)

    def test_pep_696_version_detection(self) -> None:
        source, _ = read_data("cases", "type_param_defaults")
        samples = [
            source,
            "type X[T=int] = float",
            "type X[T:int=int]=int",
            "type X[*Ts=int]=int",
            "type X[*Ts=*int]=int",
            "type X[**P=int]=int",
        ]
        for sample in samples:
            root = black.lib2to3_parse(sample)
            features = black.get_features_used(root)
            self.assertIn(black.Feature.TYPE_PARAM_DEFAULTS, features)

    def test_python315_version_detection(self) -> None:
        source, _ = read_data("cases", "python315")
        root = black.lib2to3_parse(source)
        features = black.get_features_used(root)
        self.assertIn(black.Feature.LAZY_IMPORTS, features)
        self.assertIn(black.Feature.UNPACKING_IN_COMPREHENSIONS, features)
        self.assertNotIn(
            black.Feature.LAZY_IMPORTS,
            black.get_features_used(black.lib2to3_parse("lazy = 1\n")),
        )
        versions = black.detect_target_versions(root)
        self.assertIn(black.TargetVersion.PY315, versions)
        self.assertIn(
            black.Feature.UNPACKING_IN_COMPREHENSIONS,
            black.get_features_used(black.lib2to3_parse("f(*x for x in y)\n")),
        )

    def test_expression_ff(self) -> None:
        source, expected = read_data("cases", "expression.py")
        tmp_file = Path(black.dump_to_file(source))
        try:
            self.assertTrue(ff(tmp_file, write_back=black.WriteBack.YES))
            actual = tmp_file.read_text(encoding="utf-8")
        finally:
            os.unlink(tmp_file)
        self.assertFormatEqual(expected, actual)
        with patch("black.dump_to_file", dump_to_stderr):
            black.assert_equivalent(source, actual)
            black.assert_stable(source, actual, DEFAULT_MODE)

    def test_expression_diff(self) -> None:
        source, _ = read_data("cases", "expression.py")
        expected, _ = read_data("cases", "expression.diff")
        tmp_file = Path(black.dump_to_file(source))
        diff_header = re.compile(
            rf"{re.escape(str(tmp_file))}\t\d\d\d\d-\d\d-\d\d "
            r"\d\d:\d\d:\d\d\.\d\d\d\d\d\d\+\d\d:\d\d"
        )
        try:
            result = BlackRunner().invoke(
                black.main, ["--diff", str(tmp_file), f"--config={EMPTY_CONFIG}"]
            )
            self.assertEqual(result.exit_code, 0)
        finally:
            os.unlink(tmp_file)
        actual = result.stdout
        actual = diff_header.sub(DETERMINISTIC_HEADER, actual)
        if expected != actual:
            dump = black.dump_to_file(actual)
            msg = (
                "Expected diff isn't equal to the actual. If you made changes to"
                " expression.py and this is an anticipated difference, overwrite"
                f" tests/data/cases/expression.diff with {dump}"
            )
            self.assertEqual(expected, actual, msg)

    def test_expression_diff_with_color(self) -> None:
        source, _ = read_data("cases", "expression.py")
        expected, _ = read_data("cases", "expression.diff")
        tmp_file = Path(black.dump_to_file(source))
        try:
            result = BlackRunner().invoke(
                black.main,
                ["--diff", "--color", str(tmp_file), f"--config={EMPTY_CONFIG}"],
            )
        finally:
            os.unlink(tmp_file)
        actual = result.output
        # We check the contents of the diff in `test_expression_diff`. All
        # we need to check here is that color codes exist in the result.
        self.assertIn("\033[1m", actual)
        self.assertIn("\033[36m", actual)
        self.assertIn("\033[32m", actual)
        self.assertIn("\033[31m", actual)
        self.assertIn("\033[0m", actual)

    def test_detect_pos_only_arguments(self) -> None:
        source, _ = read_data("cases", "pep_570")
        root = black.lib2to3_parse(source)
        features = black.get_features_used(root)
        self.assertIn(black.Feature.POS_ONLY_ARGUMENTS, features)
        versions = black.detect_target_versions(root)
        self.assertIn(black.TargetVersion.PY38, versions)

    def test_detect_debug_f_strings(self) -> None:
        root = black.lib2to3_parse("""f"{x=}" """)
        features = black.get_features_used(root)
        self.assertIn(black.Feature.DEBUG_F_STRINGS, features)
        versions = black.detect_target_versions(root)
        self.assertIn(black.TargetVersion.PY38, versions)

        root = black.lib2to3_parse(
            """f"{x}"\nf'{"="}'\nf'{(x:=5)}'\nf'{f(a="3=")}'\nf'{x:=10}'\n"""
        )
        features = black.get_features_used(root)
        self.assertNotIn(black.Feature.DEBUG_F_STRINGS, features)

        root = black.lib2to3_parse(
            """f"heard a rumour that { f'{1+1=}' } ... seems like it could be true" """
        )
        features = black.get_features_used(root)
        self.assertIn(black.Feature.DEBUG_F_STRINGS, features)

    @patch("black.dump_to_file", dump_to_stderr)
    def test_string_quotes(self) -> None:
        source, expected = read_data("miscellaneous", "string_quotes")
        mode = black.Mode(unstable=True)
        assert_format(source, expected, mode)
        mode = replace(mode, string_normalization=False)
        not_normalized = fs(source, mode=mode)
        self.assertFormatEqual(source.replace("\\\n", ""), not_normalized)
        black.assert_equivalent(source, not_normalized)
        black.assert_stable(source, not_normalized, mode=mode)

    def test_skip_source_first_line(self) -> None:
        source, _ = read_data("miscellaneous", "invalid_header")
        tmp_file = Path(black.dump_to_file(source))
        # Full source should fail (invalid syntax at header)
        self.invokeBlack([str(tmp_file), "--diff", "--check"], exit_code=123)
        # So, skipping the first line should work
        result = BlackRunner().invoke(
            black.main, [str(tmp_file), "-x", f"--config={EMPTY_CONFIG}"]
        )
        self.assertEqual(result.exit_code, 0)
        actual = tmp_file.read_text(encoding="utf-8")
        self.assertFormatEqual(source, actual)

    def test_skip_source_first_line_when_mixing_newlines(self) -> None:
        code_mixing_newlines = b"Header will be skipped\r\ni = [1,2,3]\nj = [1,2,3]\n"
        expected = b"Header will be skipped\r\ni = [1, 2, 3]\nj = [1, 2, 3]\n"
        with TemporaryDirectory() as workspace:
            test_file = Path(workspace) / "skip_header.py"
            test_file.write_bytes(code_mixing_newlines)
            mode = replace(DEFAULT_MODE, skip_source_first_line=True)
            ff(test_file, mode=mode, write_back=black.WriteBack.YES)
            self.assertEqual(test_file.read_bytes(), expected)

    def test_skip_source_first_line_with_crlf_newlines(self) -> None:
        code = b"Header will be skipped\r\ni = [1,2,3]\r\nj = [1,2,3]\r\n"
        expected = b"Header will be skipped\r\ni = [1, 2, 3]\r\nj = [1, 2, 3]\r\n"
        mode = replace(DEFAULT_MODE, skip_source_first_line=True)
        with TemporaryDirectory() as workspace:
            test_file = Path(workspace) / "skip_header.py"
            test_file.write_bytes(code)
            ff(test_file, mode=mode, write_back=black.WriteBack.YES)
            self.assertEqual(test_file.read_bytes(), expected)

            test_file.write_bytes(code)
            output = io.StringIO(newline="")
            with patch("sys.stdout", output):
                ff(test_file, mode=mode, write_back=black.WriteBack.DIFF)
            actual = output.getvalue()
            self.assertIn(" Header will be skipped\r\n-i = [1,2,3]\r\n", actual)
            self.assertNotIn("\r\r\n", actual)

    def test_skip_source_first_line_via_stdin(self) -> None:
        for nl in ["\n", "\r\n"]:
            code = nl.join(["This is not valid Python syntax", "i = [1,2,3]", ""])
            expected = nl.join(["This is not valid Python syntax", "i = [1, 2, 3]", ""])
            result = BlackRunner().invoke(
                black.main,
                ["-", "-x", f"--config={EMPTY_CONFIG}"],
                input=BytesIO(code.encode()),
            )
            self.assertEqual(result.exit_code, 0)
            self.assertEqual(result.stdout_bytes, expected.encode())

            result = BlackRunner().invoke(
                black.main,
                ["-", "-x", "--diff", f"--config={EMPTY_CONFIG}"],
                input=BytesIO(code.encode()),
            )
            self.assertEqual(result.exit_code, 0)
            self.assertIn(
                f" This is not valid Python syntax{nl}-i = [1,2,3]{nl}".encode(),
                result.stdout_bytes,
            )
            self.assertNotIn(b"\r\r\n", result.stdout_bytes)

    def test_skip_magic_trailing_comma(self) -> None:
        source, _ = read_data("cases", "expression")
        expected, _ = read_data(
            "miscellaneous", "expression_skip_magic_trailing_comma.diff"
        )
        tmp_file = Path(black.dump_to_file(source))
        diff_header = re.compile(
            rf"{re.escape(str(tmp_file))}\t\d\d\d\d-\d\d-\d\d "
            r"\d\d:\d\d:\d\d\.\d\d\d\d\d\d\+\d\d:\d\d"
        )
        try:
            result = BlackRunner().invoke(
                black.main, ["-C", "--diff", str(tmp_file), f"--config={EMPTY_CONFIG}"]
            )
            self.assertEqual(result.exit_code, 0)
        finally:
            os.unlink(tmp_file)
        actual = result.stdout
        actual = diff_header.sub(DETERMINISTIC_HEADER, actual)
        actual = actual.rstrip() + "\n"  # the diff output has a trailing space
        if expected != actual:
            dump = black.dump_to_file(actual)
            msg = (
                "Expected diff isn't equal to the actual. If you made changes to"
                " expression.py and this is an anticipated difference, overwrite"
                " tests/data/miscellaneous/expression_skip_magic_trailing_comma.diff"
                f" with {dump}"
            )
            self.assertEqual(expected, actual, msg)

    @patch("black.dump_to_file", dump_to_stderr)
    def test_python37(self) -> None:
        source_path = get_case_path("cases", "python37")
        _, source, expected = read_data_from_file(source_path)
        actual = fs(source)
        self.assertFormatEqual(expected, actual)
        black.assert_equivalent(source, actual)
        black.assert_stable(source, actual, DEFAULT_MODE)
        # ensure black can parse this when the target is 3.7
        self.invokeBlack([str(source_path), "--target-version", "py37"])

    @patch("black.dump_to_file", dump_to_stderr)
    def test_python315(self) -> None:
        source_path = get_case_path("cases", "python315")
        _, source, expected = read_data_from_file(source_path)
        actual = fs(source)
        self.assertFormatEqual(expected, actual)
        if sys.version_info >= (3, 15):
            black.assert_equivalent(source, actual)
        black.assert_stable(source, actual, DEFAULT_MODE)
        self.invokeBlack([str(source_path), "--target-version", "py315", "--fast"])

    def test_tab_comment_indentation(self) -> None:
        contents_tab = "if 1:\n\tif 2:\n\t\tpass\n\t# comment\n\tpass\n"
        contents_spc = "if 1:\n    if 2:\n        pass\n    # comment\n    pass\n"
        self.assertFormatEqual(contents_spc, fs(contents_spc))
        self.assertFormatEqual(contents_spc, fs(contents_tab))

        contents_tab = "if 1:\n\tif 2:\n\t\tpass\n\t\t# comment\n\tpass\n"
        contents_spc = "if 1:\n    if 2:\n        pass\n        # comment\n    pass\n"
        self.assertFormatEqual(contents_spc, fs(contents_spc))
        self.assertFormatEqual(contents_spc, fs(contents_tab))

    def test_false_positive_symlink_output_issue_3384(self) -> None:
        # Emulate the behavior when using the CLI (`black ./child  --verbose`), which
        # involves patching some `pathlib.Path` methods. In particular, `is_dir` is
        # patched only on its first call: when checking if "./child" is a directory it
        # should return True. The "./child" folder exists relative to the cwd when
        # running from CLI, but fails when running the tests because cwd is different
        project_root = Path(THIS_DIR / "data" / "nested_gitignore_tests")
        working_directory = project_root / "root"

        with change_directory(working_directory):
            # Note that the root folder (project_root) isn't the folder
            # named "root" (aka working_directory)
            report = MagicMock(verbose=True)
            black.get_sources(
                root=project_root,
                src=("./child",),
                quiet=False,
                verbose=True,
                include=DEFAULT_INCLUDE,
                exclude=None,
                report=report,
                extend_exclude=None,
                force_exclude=None,
                stdin_filename=None,
            )
        assert not any(
            mock_args[1].startswith("is a symbolic link that points outside")
            for _, mock_args, _ in report.path_ignored.mock_calls
        ), "A symbolic link was reported."
        report.path_ignored.assert_called_once_with(
            Path(working_directory, "child", "b.py"),
            "matches a .gitignore file content",
        )

    def test_report_verbose(self) -> None:
        report = Report(verbose=True)
        out_lines = []
        err_lines = []

        def out(msg: str, **kwargs: Any) -> None:
            out_lines.append(msg)

        def err(msg: str, **kwargs: Any) -> None:
            err_lines.append(msg)

        with patch("black.output._out", out), patch("black.output._err", err):
            report.done(Path("f1"), black.Changed.NO)
            self.assertEqual(len(out_lines), 1)
            self.assertEqual(len(err_lines), 0)
            self.assertEqual(out_lines[-1], "f1 already well formatted, good job.")
            self.assertEqual(unstyle(str(report)), "1 file left unchanged.")
            self.assertEqual(report.return_code, 0)
            report.done(Path("f2"), black.Changed.YES)
            self.assertEqual(len(out_lines), 2)
            self.assertEqual(len(err_lines), 0)
            self.assertEqual(out_lines[-1], "reformatted f2")
            self.assertEqual(
                unstyle(str(report)), "1 file reformatted, 1 file left unchanged."
            )
            report.done(Path("f3"), black.Changed.CACHED)
            self.assertEqual(len(out_lines), 3)
            self.assertEqual(len(err_lines), 0)
            self.assertEqual(
                out_lines[-1], "f3 wasn't modified on disk since last run."
            )
            self.assertEqual(
                unstyle(str(report)), "1 file reformatted, 2 files left unchanged."
            )
            self.assertEqual(report.return_code, 0)
            report.check = True
            self.assertEqual(report.return_code, 1)
            report.check = False
            report.failed(Path("e1"), Exception("boom"))
            self.assertEqual(len(out_lines), 3)
            self.assertEqual(len(err_lines), 1)
            self.assertEqual(err_lines[-1], "error: cannot format e1: boom")
            self.assertEqual(
                unstyle(str(report)),
                "1 file reformatted, 2 files left unchanged, 1 file failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.done(Path("f3"), black.Changed.YES)
            self.assertEqual(len(out_lines), 4)
            self.assertEqual(len(err_lines), 1)
            self.assertEqual(out_lines[-1], "reformatted f3")
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 2 files left unchanged, 1 file failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.failed(Path("e2"), Exception("boom"))
            self.assertEqual(len(out_lines), 4)
            self.assertEqual(len(err_lines), 2)
            self.assertEqual(err_lines[-1], "error: cannot format e2: boom")
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 2 files left unchanged, 2 files failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.path_ignored(Path("wat"), "no match")
            self.assertEqual(len(out_lines), 5)
            self.assertEqual(len(err_lines), 2)
            self.assertEqual(out_lines[-1], "wat ignored: no match")
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 2 files left unchanged, 2 files failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.done(Path("f4"), black.Changed.NO)
            self.assertEqual(len(out_lines), 6)
            self.assertEqual(len(err_lines), 2)
            self.assertEqual(out_lines[-1], "f4 already well formatted, good job.")
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 3 files left unchanged, 2 files failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.check = True
            self.assertEqual(
                unstyle(str(report)),
                "2 files would be reformatted, 3 files would be left unchanged, 2"
                " files would fail to reformat.",
            )
            report.check = False
            report.diff = True
            self.assertEqual(
                unstyle(str(report)),
                "2 files would be reformatted, 3 files would be left unchanged, 2"
                " files would fail to reformat.",
            )

    def test_report_quiet(self) -> None:
        report = Report(quiet=True)
        out_lines = []
        err_lines = []

        def out(msg: str, **kwargs: Any) -> None:
            out_lines.append(msg)

        def err(msg: str, **kwargs: Any) -> None:
            err_lines.append(msg)

        with patch("black.output._out", out), patch("black.output._err", err):
            report.done(Path("f1"), black.Changed.NO)
            self.assertEqual(len(out_lines), 0)
            self.assertEqual(len(err_lines), 0)
            self.assertEqual(unstyle(str(report)), "1 file left unchanged.")
            self.assertEqual(report.return_code, 0)
            report.done(Path("f2"), black.Changed.YES)
            self.assertEqual(len(out_lines), 0)
            self.assertEqual(len(err_lines), 0)
            self.assertEqual(
                unstyle(str(report)), "1 file reformatted, 1 file left unchanged."
            )
            report.done(Path("f3"), black.Changed.CACHED)
            self.assertEqual(len(out_lines), 0)
            self.assertEqual(len(err_lines), 0)
            self.assertEqual(
                unstyle(str(report)), "1 file reformatted, 2 files left unchanged."
            )
            self.assertEqual(report.return_code, 0)
            report.check = True
            self.assertEqual(report.return_code, 1)
            report.check = False
            report.failed(Path("e1"), Exception("boom"))
            self.assertEqual(len(out_lines), 0)
            self.assertEqual(len(err_lines), 1)
            self.assertEqual(err_lines[-1], "error: cannot format e1: boom")
            self.assertEqual(
                unstyle(str(report)),
                "1 file reformatted, 2 files left unchanged, 1 file failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.done(Path("f3"), black.Changed.YES)
            self.assertEqual(len(out_lines), 0)
            self.assertEqual(len(err_lines), 1)
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 2 files left unchanged, 1 file failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.failed(Path("e2"), Exception("boom"))
            self.assertEqual(len(out_lines), 0)
            self.assertEqual(len(err_lines), 2)
            self.assertEqual(err_lines[-1], "error: cannot format e2: boom")
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 2 files left unchanged, 2 files failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.path_ignored(Path("wat"), "no match")
            self.assertEqual(len(out_lines), 0)
            self.assertEqual(len(err_lines), 2)
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 2 files left unchanged, 2 files failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.done(Path("f4"), black.Changed.NO)
            self.assertEqual(len(out_lines), 0)
            self.assertEqual(len(err_lines), 2)
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 3 files left unchanged, 2 files failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.check = True
            self.assertEqual(
                unstyle(str(report)),
                "2 files would be reformatted, 3 files would be left unchanged, 2"
                " files would fail to reformat.",
            )
            report.check = False
            report.diff = True
            self.assertEqual(
                unstyle(str(report)),
                "2 files would be reformatted, 3 files would be left unchanged, 2"
                " files would fail to reformat.",
            )

    def test_report_write_github_outputs(self) -> None:
        with TemporaryDirectory() as workspace:
            output_file = Path(workspace) / "github_output"
            report = Report()
            report.done(Path("f1"), black.Changed.NO)
            report.write_github_outputs(output_file)
            content = output_file.read_text(encoding="utf-8")
            self.assertIn("is_formatted=false\n", content)
            self.assertIn("change_count=0\n", content)
            self.assertIn("same_count=1\n", content)
            self.assertIn("failure_count=0\n", content)

            output_file.unlink()
            report_quiet = Report(quiet=True)
            report_quiet.done(Path("f2"), black.Changed.YES)
            report_quiet.write_github_outputs(output_file)
            content_quiet = output_file.read_text(encoding="utf-8")
            self.assertIn("is_formatted=true\n", content_quiet)
            self.assertIn("change_count=1\n", content_quiet)

    def test_github_output_in_cli(self) -> None:
        with TemporaryDirectory() as workspace:
            output_file = Path(workspace) / "github_output"
            src = Path(workspace) / "test.py"
            src.write_text("x = 1\n", encoding="utf-8")
            with patch.dict(os.environ, {"GITHUB_OUTPUT": str(output_file)}):
                self.invokeBlack([str(src)])
            content = output_file.read_text(encoding="utf-8")
            self.assertIn("is_formatted=false\n", content)

            output_file.unlink()
            src.write_text("x =   1\n", encoding="utf-8")
            with patch.dict(os.environ, {"GITHUB_OUTPUT": str(output_file)}):
                self.invokeBlack([str(src), "--quiet"])
            content = output_file.read_text(encoding="utf-8")
            self.assertIn("is_formatted=true\n", content)

            output_file.unlink()
            src.write_text("x =   1\n", encoding="utf-8")
            with patch.dict(os.environ, {"GITHUB_OUTPUT": str(output_file)}):
                self.invokeBlack([str(src), "--check"], exit_code=1)
            content = output_file.read_text(encoding="utf-8")
            self.assertIn("is_formatted=true\n", content)

    def test_report_normal(self) -> None:
        report = black.Report()
        out_lines = []
        err_lines = []

        def out(msg: str, **kwargs: Any) -> None:
            out_lines.append(msg)

        def err(msg: str, **kwargs: Any) -> None:
            err_lines.append(msg)

        with patch("black.output._out", out), patch("black.output._err", err):
            report.done(Path("f1"), black.Changed.NO)
            self.assertEqual(len(out_lines), 0)
            self.assertEqual(len(err_lines), 0)
            self.assertEqual(unstyle(str(report)), "1 file left unchanged.")
            self.assertEqual(report.return_code, 0)
            report.done(Path("f2"), black.Changed.YES)
            self.assertEqual(len(out_lines), 1)
            self.assertEqual(len(err_lines), 0)
            self.assertEqual(out_lines[-1], "reformatted f2")
            self.assertEqual(
                unstyle(str(report)), "1 file reformatted, 1 file left unchanged."
            )
            report.done(Path("f3"), black.Changed.CACHED)
            self.assertEqual(len(out_lines), 1)
            self.assertEqual(len(err_lines), 0)
            self.assertEqual(out_lines[-1], "reformatted f2")
            self.assertEqual(
                unstyle(str(report)), "1 file reformatted, 2 files left unchanged."
            )
            self.assertEqual(report.return_code, 0)
            report.check = True
            self.assertEqual(report.return_code, 1)
            report.check = False
            report.failed(Path("e1"), Exception("boom"))
            self.assertEqual(len(out_lines), 1)
            self.assertEqual(len(err_lines), 1)
            self.assertEqual(err_lines[-1], "error: cannot format e1: boom")
            self.assertEqual(
                unstyle(str(report)),
                "1 file reformatted, 2 files left unchanged, 1 file failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.done(Path("f3"), black.Changed.YES)
            self.assertEqual(len(out_lines), 2)
            self.assertEqual(len(err_lines), 1)
            self.assertEqual(out_lines[-1], "reformatted f3")
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 2 files left unchanged, 1 file failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.failed(Path("e2"), Exception("boom"))
            self.assertEqual(len(out_lines), 2)
            self.assertEqual(len(err_lines), 2)
            self.assertEqual(err_lines[-1], "error: cannot format e2: boom")
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 2 files left unchanged, 2 files failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.path_ignored(Path("wat"), "no match")
            self.assertEqual(len(out_lines), 2)
            self.assertEqual(len(err_lines), 2)
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 2 files left unchanged, 2 files failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.done(Path("f4"), black.Changed.NO)
            self.assertEqual(len(out_lines), 2)
            self.assertEqual(len(err_lines), 2)
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 3 files left unchanged, 2 files failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.check = True
            self.assertEqual(
                unstyle(str(report)),
                "2 files would be reformatted, 3 files would be left unchanged, 2"
                " files would fail to reformat.",
            )
            report.check = False
            report.diff = True
            self.assertEqual(
                unstyle(str(report)),
                "2 files would be reformatted, 3 files would be left unchanged, 2"
                " files would fail to reformat.",
            )

    def test_report_respects_no_color(self) -> None:
        report = Report()
        report.done(Path("f1"), black.Changed.YES)
        with patch.dict(os.environ, {"NO_COLOR": "1"}):
            output = str(report)
        self.assertEqual(output, unstyle(output))

    def test_lib2to3_parse(self) -> None:
        with self.assertRaises(black.InvalidInput) as exc_info:
            black.lib2to3_parse("invalid syntax")
        error = exc_info.exception
        restored_error = pickle.loads(pickle.dumps(error))
        self.assertEqual((error.lineno, error.column), (1, 8))
        self.assertEqual(str(restored_error), str(error))
        self.assertEqual(
            (error.lineno, error.column),
            (restored_error.lineno, restored_error.column),
        )

        straddling = "x + y"
        black.lib2to3_parse(straddling)
        black.lib2to3_parse(straddling, {TargetVersion.PY36})

        py2_only = "print x"
        with self.assertRaises(black.InvalidInput):
            black.lib2to3_parse(py2_only, {TargetVersion.PY36})

        py3_only = "exec(x, end=y)"
        black.lib2to3_parse(py3_only)
        black.lib2to3_parse(py3_only, {TargetVersion.PY36})

    def test_get_features_used_decorator(self) -> None:
        # Test the feature detection of new decorator syntax
        # since this makes some test cases of test_get_features_used()
        # fails if it fails, this is tested first so that a useful case
        # is identified
        simples, relaxed = read_data("miscellaneous", "decorators")
        # skip explanation comments at the top of the file
        for simple_test in simples.split("##")[1:]:
            node = black.lib2to3_parse(simple_test)
            decorator = str(node.children[0].children[0]).strip()
            self.assertNotIn(
                Feature.RELAXED_DECORATORS,
                black.get_features_used(node),
                msg=(
                    f"decorator '{decorator}' follows python<=3.8 syntax"
                    "but is detected as 3.9+"
                    # f"The full node is\n{node!r}"
                ),
            )
        # skip the '# output' comment at the top of the output part
        for relaxed_test in relaxed.split("##")[1:]:
            node = black.lib2to3_parse(relaxed_test)
            decorator = str(node.children[0].children[0]).strip()
            self.assertIn(
                Feature.RELAXED_DECORATORS,
                black.get_features_used(node),
                msg=(
                    f"decorator '{decorator}' uses python3.9+ syntax"
                    "but is detected as python<=3.8"
                    # f"The full node is\n{node!r}"
                ),
            )

    def test_get_features_used(self) -> None:
        self.check_features_used("def f(*, arg): ...\n", set())
        self.check_features_used(
            "def f(*, arg,): ...\n", {Feature.TRAILING_COMMA_IN_DEF}
        )
        self.check_features_used("f(*arg,)\n", {Feature.TRAILING_COMMA_IN_CALL})
        self.check_features_used("def f(*, arg): f'string'\n", {Feature.F_STRINGS})
        self.check_features_used("123_456\n", {Feature.NUMERIC_UNDERSCORES})
        self.check_features_used("123456\n", set())

        source, expected = read_data("cases", "function")
        expected_features = {
            Feature.TRAILING_COMMA_IN_CALL,
            Feature.TRAILING_COMMA_IN_DEF,
            Feature.F_STRINGS,
        }
        self.check_features_used(source, expected_features)
        self.check_features_used(expected, expected_features)

        source, expected = read_data("cases", "expression")
        self.check_features_used(source, set())
        self.check_features_used(expected, set())

        self.check_features_used("lambda a, /, b: ...\n", {Feature.POS_ONLY_ARGUMENTS})
        self.check_features_used("def fn(a, /, b): ...", {Feature.POS_ONLY_ARGUMENTS})

        self.check_features_used("def fn(): yield a, b", set())
        self.check_features_used("def fn(): return a, b", set())
        self.check_features_used("def fn(): yield *b, c", {Feature.UNPACKING_ON_FLOW})
        self.check_features_used(
            "def fn(): return a, *b, c", {Feature.UNPACKING_ON_FLOW}
        )
        self.check_features_used("x = a, *b, c", set())

        self.check_features_used("x: Any = regular", set())
        self.check_features_used("x: Any = (regular, regular)", set())
        self.check_features_used("x: Any = Complex(Type(1))[something]", set())
        self.check_features_used(
            "x: Tuple[int, ...] = a, b, c", {Feature.ANN_ASSIGN_EXTENDED_RHS}
        )

        self.check_features_used("try: pass\nexcept Something: pass", set())
        self.check_features_used("try: pass\nexcept (*Something,): pass", set())
        self.check_features_used(
            "try: pass\nexcept *Group: pass", {Feature.EXCEPT_STAR}
        )

        self.check_features_used("a[*b]", {Feature.VARIADIC_GENERICS})
        self.check_features_used("a[x, *y(), z] = t", {Feature.VARIADIC_GENERICS})
        self.check_features_used("a[*b or c]", {Feature.VARIADIC_GENERICS})
        self.check_features_used("a[x, *y if y else z]", {Feature.VARIADIC_GENERICS})
        self.check_features_used("def fn(*args: *T): pass", {Feature.VARIADIC_GENERICS})
        self.check_features_used(
            "def fn(*args: *tuple[*T]): pass", {Feature.VARIADIC_GENERICS}
        )

        self.check_features_used("with a: pass", set())
        self.check_features_used("with a, b: pass", set())
        self.check_features_used("with a as b: pass", set())
        self.check_features_used("with a as b, c as d: pass", set())
        self.check_features_used("with (a): pass", set())
        self.check_features_used("with (a, b): pass", set())
        self.check_features_used("with (a, b) as (c, d): pass", set())
        self.check_features_used(
            "with (a as b): pass", {Feature.PARENTHESIZED_CONTEXT_MANAGERS}
        )
        self.check_features_used(
            "with ((a as b)): pass", {Feature.PARENTHESIZED_CONTEXT_MANAGERS}
        )
        self.check_features_used(
            "with (a, b as c): pass", {Feature.PARENTHESIZED_CONTEXT_MANAGERS}
        )
        self.check_features_used(
            "with (a, (b as c)): pass", {Feature.PARENTHESIZED_CONTEXT_MANAGERS}
        )
        self.check_features_used(
            "with ((a, ((b as c)))): pass", {Feature.PARENTHESIZED_CONTEXT_MANAGERS}
        )
        self.check_features_used(
            "x = t'foo {f'bar'}'", {Feature.T_STRINGS, Feature.F_STRINGS}
        )

    def check_features_used(self, source: str, expected: set[Feature]) -> None:
        node = black.lib2to3_parse(source)
        actual = black.get_features_used(node)
        msg = f"Expected {expected} but got {actual} for {source!r}"
        try:
            self.assertEqual(actual, expected, msg=msg)
        except AssertionError:
            DebugVisitor.show(node)
            raise

    def test_get_features_used_for_future_flags(self) -> None:
        for src, features in [
            ("from __future__ import annotations", {Feature.FUTURE_ANNOTATIONS}),
            (
                "from __future__ import (other, annotations)",
                {Feature.FUTURE_ANNOTATIONS},
            ),
            ("a = 1 + 2\nfrom something import annotations", set()),
            ("from __future__ import x, y", set()),
        ]:
            with self.subTest(src=src, features=sorted(f.value for f in features)):
                node = black.lib2to3_parse(src)
                future_imports = black.get_future_imports(node)
                self.assertEqual(
                    black.get_features_used(node, future_imports=future_imports),
                    features,
                )

    def test_get_future_imports(self) -> None:
        node = black.lib2to3_parse("\n")
        self.assertEqual(set(), black.get_future_imports(node))
        node = black.lib2to3_parse("from __future__ import black\n")
        self.assertEqual({"black"}, black.get_future_imports(node))
        node = black.lib2to3_parse("from __future__ import multiple, imports\n")
        self.assertEqual({"multiple", "imports"}, black.get_future_imports(node))
        node = black.lib2to3_parse("from __future__ import (parenthesized, imports)\n")
        self.assertEqual({"parenthesized", "imports"}, black.get_future_imports(node))
        node = black.lib2to3_parse(
            "from __future__ import multiple\nfrom __future__ import imports\n"
        )
        self.assertEqual({"multiple", "imports"}, black.get_future_imports(node))
        node = black.lib2to3_parse("# comment\nfrom __future__ import black\n")
        self.assertEqual({"black"}, black.get_future_imports(node))
        node = black.lib2to3_parse('"""docstring"""\nfrom __future__ import black\n')
        self.assertEqual({"black"}, black.get_future_imports(node))
        node = black.lib2to3_parse("some(other, code)\nfrom __future__ import black\n")
        self.assertEqual(set(), black.get_future_imports(node))
        node = black.lib2to3_parse("from some.module import black\n")
        self.assertEqual(set(), black.get_future_imports(node))
        node = black.lib2to3_parse(
            "from __future__ import unicode_literals as _unicode_literals"
        )
        self.assertEqual({"unicode_literals"}, black.get_future_imports(node))
        node = black.lib2to3_parse(
            "from __future__ import unicode_literals as _lol, print"
        )
        self.assertEqual({"unicode_literals", "print"}, black.get_future_imports(node))

    @pytest.mark.incompatible_with_mypyc
    def test_debug_visitor(self) -> None:
        source, _ = read_data("miscellaneous", "debug_visitor")
        expected, _ = read_data("miscellaneous", "debug_visitor.out")
        out_lines = []
        err_lines = []

        def out(msg: str, **kwargs: Any) -> None:
            out_lines.append(msg)

        def err(msg: str, **kwargs: Any) -> None:
            err_lines.append(msg)

        with patch("black.debug.out", out):
            DebugVisitor.show(source)
        actual = "\n".join(out_lines) + "\n"
        log_name = ""
        if expected != actual:
            log_name = black.dump_to_file(*out_lines)
        self.assertEqual(
            expected,
            actual,
            f"AST print out is different. Actual version dumped to {log_name}",
        )

    def test_format_file_contents(self) -> None:
        mode = DEFAULT_MODE
        empty = ""
        with self.assertRaises(black.NothingChanged):
            black.format_file_contents(empty, mode=mode, fast=False)
        just_nl = "\n"
        with self.assertRaises(black.NothingChanged):
            black.format_file_contents(just_nl, mode=mode, fast=False)
        same = "j = [1, 2, 3]\n"
        with self.assertRaises(black.NothingChanged):
            black.format_file_contents(same, mode=mode, fast=False)
        different = "j = [1,2,3]"
        expected = same
        actual = black.format_file_contents(different, mode=mode, fast=False)
        self.assertEqual(expected, actual)
        invalid = "return if you can"
        with self.assertRaises(black.InvalidInput) as e:
            black.format_file_contents(invalid, mode=mode, fast=False)
        self.assertEqual(
            str(e.exception),
            "cannot parse: 1:7\n"
            "    return if you can\n"
            "          ^\n"
            "ParseError: bad input",
        )
        just_crlf = "\r\n"
        with self.assertRaises(black.NothingChanged):
            black.format_file_contents(just_crlf, mode=mode, fast=False)
        just_whitespace_nl = "\n\t\n \n\t \n \t\n\n"
        actual = black.format_file_contents(just_whitespace_nl, mode=mode, fast=False)
        self.assertEqual("\n", actual)
        just_whitespace_crlf = "\r\n\t\r\n \r\n\t \r\n \t\r\n\r\n"
        actual = black.format_file_contents(just_whitespace_crlf, mode=mode, fast=False)
        self.assertEqual("\r\n", actual)

    def test_endmarker(self) -> None:
        n = black.lib2to3_parse("\n")
        self.assertEqual(n.type, black.syms.file_input)
        self.assertEqual(len(n.children), 1)
        self.assertEqual(n.children[0].type, black.token.ENDMARKER)

    @patch("tests.conftest.PRINT_FULL_TREE", True)
    @patch("tests.conftest.PRINT_TREE_DIFF", False)
    @pytest.mark.incompatible_with_mypyc
    def test_assertFormatEqual_print_full_tree(self) -> None:
        out_lines = []
        err_lines = []

        def out(msg: str, **kwargs: Any) -> None:
            out_lines.append(msg)

        def err(msg: str, **kwargs: Any) -> None:
            err_lines.append(msg)

        with patch("black.output._out", out), patch("black.output._err", err):
            with self.assertRaises(AssertionError):
                self.assertFormatEqual("j = [1, 2, 3]", "j = [1, 2, 3,]")

        out_str = "".join(out_lines)
        self.assertIn("Expected tree:", out_str)
        self.assertIn("Actual tree:", out_str)
        self.assertEqual("".join(err_lines), "")

    @patch("tests.conftest.PRINT_FULL_TREE", False)
    @patch("tests.conftest.PRINT_TREE_DIFF", True)
    @pytest.mark.incompatible_with_mypyc
    def test_assertFormatEqual_print_tree_diff(self) -> None:
        out_lines = []
        err_lines = []

        def out(msg: str, **kwargs: Any) -> None:
            out_lines.append(msg)

        def err(msg: str, **kwargs: Any) -> None:
            err_lines.append(msg)

        with patch("black.output._out", out), patch("black.output._err", err):
            with self.assertRaises(AssertionError):
                self.assertFormatEqual("j = [1, 2, 3]\n", "j = [1, 2, 3,]\n")

        out_str = "".join(out_lines)
        self.assertIn("Tree Diff:", out_str)
        self.assertIn("+          COMMA", out_str)
        self.assertIn("+ ','", out_str)
        self.assertEqual("".join(err_lines), "")

    @event_loop()
    @patch("concurrent.futures.ProcessPoolExecutor", MagicMock(side_effect=OSError))
    def test_works_in_mono_process_only_environment(self) -> None:
        with cache_dir() as workspace:
            for f in [
                (workspace / "one.py").resolve(),
                (workspace / "two.py").resolve(),
            ]:
                f.write_text('print("hello")\n', encoding="utf-8")
            self.invokeBlack([str(workspace)])

    @event_loop()
    def test_invalid_black_num_workers(self) -> None:
        for workers in ["abc", "0", "-1"]:
            with (
                cache_dir() as workspace,
                patch.dict(os.environ, {"BLACK_NUM_WORKERS": workers}),
            ):
                for f in [
                    (workspace / "one.py").resolve(),
                    (workspace / "two.py").resolve(),
                ]:
                    f.write_text('print("hello")\n', encoding="utf-8")

                result = BlackRunner().invoke(black.main, [str(workspace)])

            assert result.exit_code == 2
            assert result.exception is not None
            assert "BLACK_NUM_WORKERS" in result.stderr
            assert "Traceback" not in result.stderr

    @event_loop()
    def test_check_diff_use_together(self) -> None:
        with cache_dir():
            # Files which will be reformatted.
            src1 = get_case_path("miscellaneous", "string_quotes")
            self.invokeBlack([str(src1), "--diff", "--check"], exit_code=1)
            # Files which will not be reformatted.
            src2 = get_case_path("cases", "composition")
            self.invokeBlack([str(src2), "--diff", "--check"])
            # Multi file command.
            self.invokeBlack([str(src1), str(src2), "--diff", "--check"], exit_code=1)

    def test_no_src_fails(self) -> None:
        with cache_dir():
            self.invokeBlack([], exit_code=1)

    def test_src_and_code_fails(self) -> None:
        with cache_dir():
            self.invokeBlack([".", "-c", "0"], exit_code=1)

    def test_broken_symlink(self) -> None:
        with cache_dir() as workspace:
            symlink = workspace / "broken_link.py"
            try:
                symlink.symlink_to("nonexistent.py")
            except (OSError, NotImplementedError) as e:
                self.skipTest(f"Can't create symlinks: {e}")
            self.invokeBlack([str(workspace.resolve())])

    def test_single_file_force_pyi(self) -> None:
        pyi_mode = replace(DEFAULT_MODE, is_pyi=True)
        contents, expected = read_data("miscellaneous", "force_pyi")
        with cache_dir() as workspace:
            path = (workspace / "file.py").resolve()
            path.write_text(contents, encoding="utf-8")
            self.invokeBlack([str(path), "--pyi"])
            actual = path.read_text(encoding="utf-8")
            # verify cache with --pyi is separate
            pyi_cache = black.Cache.read(pyi_mode, workspace)
            assert not pyi_cache.is_changed(path)
            normal_cache = black.Cache.read(DEFAULT_MODE, workspace)
            assert normal_cache.is_changed(path)
        self.assertFormatEqual(expected, actual)
        black.assert_equivalent(contents, actual)
        black.assert_stable(contents, actual, pyi_mode)

    @event_loop()
    def test_multi_file_force_pyi(self) -> None:
        reg_mode = DEFAULT_MODE
        pyi_mode = replace(DEFAULT_MODE, is_pyi=True)
        contents, expected = read_data("miscellaneous", "force_pyi")
        with cache_dir() as workspace:
            paths = [
                (workspace / "file1.py").resolve(),
                (workspace / "file2.py").resolve(),
            ]
            for path in paths:
                path.write_text(contents, encoding="utf-8")
            self.invokeBlack([str(p) for p in paths] + ["--pyi"])
            for path in paths:
                actual = path.read_text(encoding="utf-8")
                self.assertEqual(actual, expected)
            # verify cache with --pyi is separate
            pyi_cache = black.Cache.read(pyi_mode, workspace)
            normal_cache = black.Cache.read(reg_mode, workspace)
            for path in paths:
                assert not pyi_cache.is_changed(path)
                assert normal_cache.is_changed(path)

    def test_pipe_force_pyi(self) -> None:
        source, expected = read_data("miscellaneous", "force_pyi")
        result = BlackRunner().invoke(
            black.main, ["-", "-q", "--pyi"], input=BytesIO(source.encode("utf-8"))
        )
        self.assertEqual(result.exit_code, 0)
        actual = result.output
        self.assertFormatEqual(actual, expected)

    def test_single_file_force_py36(self) -> None:
        reg_mode = DEFAULT_MODE
        py36_mode = replace(DEFAULT_MODE, target_versions=PY36_VERSIONS)
        source, expected = read_data("miscellaneous", "force_py36")
        with cache_dir() as workspace:
            path = (workspace / "file.py").resolve()
            path.write_text(source, encoding="utf-8")
            self.invokeBlack([str(path), *PY36_ARGS])
            actual = path.read_text(encoding="utf-8")
            # verify cache with --target-version is separate
            py36_cache = black.Cache.read(py36_mode, workspace)
            assert not py36_cache.is_changed(path)
            normal_cache = black.Cache.read(reg_mode, workspace)
            assert normal_cache.is_changed(path)
        self.assertEqual(actual, expected)

    @event_loop()
    def test_multi_file_force_py36(self) -> None:
        reg_mode = DEFAULT_MODE
        py36_mode = replace(DEFAULT_MODE, target_versions=PY36_VERSIONS)
        source, expected = read_data("miscellaneous", "force_py36")
        with cache_dir() as workspace:
            paths = [
                (workspace / "file1.py").resolve(),
                (workspace / "file2.py").resolve(),
            ]
            for path in paths:
                path.write_text(source, encoding="utf-8")
            self.invokeBlack([str(p) for p in paths] + PY36_ARGS)
            for path in paths:
                actual = path.read_text(encoding="utf-8")
                self.assertEqual(actual, expected)
            # verify cache with --target-version is separate
            pyi_cache = black.Cache.read(py36_mode, workspace)
            normal_cache = black.Cache.read(reg_mode, workspace)
            for path in paths:
                assert not pyi_cache.is_changed(path)
                assert normal_cache.is_changed(path)

    def test_pipe_force_py36(self) -> None:
        source, expected = read_data("miscellaneous", "force_py36")
        result = BlackRunner().invoke(
            black.main,
            ["-", "-q", "--target-version=py36"],
            input=BytesIO(source.encode("utf-8")),
        )
        self.assertEqual(result.exit_code, 0)
        actual = result.output
        self.assertFormatEqual(actual, expected)

    @pytest.mark.incompatible_with_mypyc
    def test_reformat_one_with_stdin(self) -> None:
        with patch(
            "black.format_stdin_to_stdout",
            return_value=lambda *args, **kwargs: black.Changed.YES,
        ) as fsts:
            report = MagicMock()
            path = Path("-")
            black.reformat_one(
                path,
                fast=True,
                write_back=black.WriteBack.YES,
                mode=DEFAULT_MODE,
                report=report,
            )
            fsts.assert_called_once()
            report.done.assert_called_with(path, black.Changed.YES)

    @pytest.mark.incompatible_with_mypyc
    def test_reformat_one_with_stdin_filename(self) -> None:
        with patch(
            "black.format_stdin_to_stdout",
            return_value=lambda *args, **kwargs: black.Changed.YES,
        ) as fsts:
            report = MagicMock()
            p = "foo.py"
            path = Path(f"__BLACK_STDIN_FILENAME__{p}")
            expected = Path(p)
            black.reformat_one(
                path,
                fast=True,
                write_back=black.WriteBack.YES,
                mode=DEFAULT_MODE,
                report=report,
            )
            fsts.assert_called_once_with(
                fast=True, write_back=black.WriteBack.YES, mode=DEFAULT_MODE, lines=()
            )
            # __BLACK_STDIN_FILENAME__ should have been stripped
            report.done.assert_called_with(expected, black.Changed.YES)

    @pytest.mark.incompatible_with_mypyc
    def test_reformat_one_with_stdin_filename_pyi(self) -> None:
        with patch(
            "black.format_stdin_to_stdout",
            return_value=lambda *args, **kwargs: black.Changed.YES,
        ) as fsts:
            report = MagicMock()
            p = "foo.pyi"
            path = Path(f"__BLACK_STDIN_FILENAME__{p}")
            expected = Path(p)
            black.reformat_one(
                path,
                fast=True,
                write_back=black.WriteBack.YES,
                mode=DEFAULT_MODE,
                report=report,
            )
            fsts.assert_called_once_with(
                fast=True,
                write_back=black.WriteBack.YES,
                mode=replace(DEFAULT_MODE, is_pyi=True),
                lines=(),
            )
            # __BLACK_STDIN_FILENAME__ should have been stripped
            report.done.assert_called_with(expected, black.Changed.YES)

    @pytest.mark.incompatible_with_mypyc
    def test_reformat_one_with_stdin_filename_ipynb(self) -> None:
        with patch(
            "black.format_stdin_to_stdout",
            return_value=lambda *args, **kwargs: black.Changed.YES,
        ) as fsts:
            report = MagicMock()
            p = "foo.ipynb"
            path = Path(f"__BLACK_STDIN_FILENAME__{p}")
            expected = Path(p)
            black.reformat_one(
                path,
                fast=True,
                write_back=black.WriteBack.YES,
                mode=DEFAULT_MODE,
                report=report,
            )
            fsts.assert_called_once_with(
                fast=True,
                write_back=black.WriteBack.YES,
                mode=replace(DEFAULT_MODE, is_ipynb=True),
                lines=(),
            )
            # __BLACK_STDIN_FILENAME__ should have been stripped
            report.done.assert_called_with(expected, black.Changed.YES)

    @pytest.mark.incompatible_with_mypyc
    def test_reformat_one_with_stdin_and_existing_path(self) -> None:
        with patch(
            "black.format_stdin_to_stdout",
            return_value=lambda *args, **kwargs: black.Changed.YES,
        ) as fsts:
            report = MagicMock()
            # Even with an existing file, since we are forcing stdin, black
            # should output to stdout and not modify the file inplace
            p = THIS_DIR / "data" / "cases" / "collections.py"
            # Make sure is_file actually returns True
            self.assertTrue(p.is_file())
            path = Path(f"__BLACK_STDIN_FILENAME__{p}")
            expected = Path(p)
            black.reformat_one(
                path,
                fast=True,
                write_back=black.WriteBack.YES,
                mode=DEFAULT_MODE,
                report=report,
            )
            fsts.assert_called_once()
            # __BLACK_STDIN_FILENAME__ should have been stripped
            report.done.assert_called_with(expected, black.Changed.YES)

    def test_reformat_one_with_stdin_empty(self) -> None:
        cases = [
            ("", ""),
            ("\n", "\n"),
            ("\r\n", "\r\n"),
            (" \t", ""),
            (" \t\n\t ", "\n"),
            (" \t\r\n\t ", "\r\n"),
        ]

        def _new_wrapper(
            output: io.StringIO, io_TextIOWrapper: type[io.TextIOWrapper]
        ) -> Callable[[Any, Any], io.StringIO | io.TextIOWrapper]:
            def get_output(*args: Any, **kwargs: Any) -> io.StringIO | io.TextIOWrapper:
                if args == (sys.stdout.buffer,):
                    # It's `format_stdin_to_stdout()` calling `io.TextIOWrapper()`,
                    # return our mock object.
                    return output
                # It's something else (i.e. `decode_bytes()`) calling
                # `io.TextIOWrapper()`, pass through to the original implementation.
                # See discussion in https://github.com/psf/black/pull/2489
                return io_TextIOWrapper(*args, **kwargs)

            return get_output

        for content, expected in cases:
            output = io.StringIO()
            io_TextIOWrapper = io.TextIOWrapper

            with patch("io.TextIOWrapper", _new_wrapper(output, io_TextIOWrapper)):
                try:
                    black.format_stdin_to_stdout(
                        fast=True,
                        content=content,
                        write_back=black.WriteBack.YES,
                        mode=DEFAULT_MODE,
                    )
                except io.UnsupportedOperation:
                    pass  # StringIO does not support detach
                assert (
                    output.getvalue() == expected
                ), f"incorrect formatting of {repr(content)}"

    def test_format_stdin_to_stdout_without_buffer(self) -> None:
        # Text streams aren't required to expose `.buffer` (e.g. ipykernel's
        # OutStream in Jupyter), see #2516.
        src = "print ( 'hello' )"
        for write_back, expected in (
            (black.WriteBack.YES, 'print("hello")\n'),
            (black.WriteBack.CHECK, ""),
            (black.WriteBack.NO, ""),
        ):
            output = io.StringIO()
            assert not hasattr(output, "buffer")
            with patch("sys.stdout", output):
                changed = black.format_stdin_to_stdout(
                    fast=True, content=src, write_back=write_back, mode=DEFAULT_MODE
                )
            self.assertTrue(changed)
            self.assertEqual(output.getvalue(), expected)
            self.assertFalse(output.closed)

        for write_back in (black.WriteBack.DIFF, black.WriteBack.COLOR_DIFF):
            output = io.StringIO()
            with patch("sys.stdout", output):
                black.format_stdin_to_stdout(
                    fast=True, content=src, write_back=write_back, mode=DEFAULT_MODE
                )
            actual = unstyle(output.getvalue())
            self.assertIn("-print ( 'hello' )\n", actual)
            self.assertIn('+print("hello")\n', actual)
            self.assertFalse(output.closed)

    def test_reformat_code_without_stdout_buffer(self) -> None:
        output = io.StringIO()
        report = MagicMock()
        with patch("sys.stdout", output):
            black.reformat_code(
                "x = ( 1 )",
                fast=True,
                write_back=black.WriteBack.YES,
                mode=DEFAULT_MODE,
                report=report,
            )
        self.assertEqual(output.getvalue(), "x = 1\n")
        report.failed.assert_not_called()

    def test_format_file_in_place_diff_without_stdout_buffer(self) -> None:
        for nl in ("\n", "\r\n"):
            with TemporaryDirectory() as workspace:
                test_file = Path(workspace) / "test.py"
                test_file.write_bytes(f"x = ( 1 ){nl}".encode())
                output = io.StringIO(newline="")
                with patch("sys.stdout", output):
                    changed = black.format_file_in_place(
                        test_file,
                        fast=True,
                        mode=DEFAULT_MODE,
                        write_back=black.WriteBack.DIFF,
                    )
                self.assertTrue(changed)
                actual = output.getvalue()
                self.assertIn(f"-x = ( 1 ){nl}", actual)
                self.assertIn(f"+x = 1{nl}", actual)
                if nl == "\n":
                    self.assertNotIn("\r\n", actual)
                self.assertFalse(output.closed)
                # The file itself is left untouched.
                self.assertEqual(test_file.read_bytes(), f"x = ( 1 ){nl}".encode())

    def test_cli_unstable(self) -> None:
        self.invokeBlack(["--unstable", "-c", "0"], exit_code=0)
        self.invokeBlack(["--preview", "-c", "0"], exit_code=0)
        # Must also pass --preview
        self.invokeBlack(
            ["--enable-unstable-feature", "string_processing", "-c", "0"], exit_code=1
        )
        self.invokeBlack(
            ["--preview", "--enable-unstable-feature", "string_processing", "-c", "0"],
            exit_code=0,
        )
        self.invokeBlack(
            ["--unstable", "--enable-unstable-feature", "string_processing", "-c", "0"],
            exit_code=0,
        )

    def test_invalid_cli_regex(self) -> None:
        for option in ["--include", "--exclude", "--extend-exclude", "--force-exclude"]:
            self.invokeBlack(["-", option, "**()(!!*)"], exit_code=2)

    def test_required_version_matches_version(self) -> None:
        self.invokeBlack(
            ["--required-version", black.__version__, "-c", "0"],
            exit_code=0,
            ignore_config=True,
        )

    def test_required_version_matches_partial_version(self) -> None:
        self.invokeBlack(
            ["--required-version", black.__version__.split(".")[0], "-c", "0"],
            exit_code=0,
            ignore_config=True,
        )

    def test_required_version_does_not_match_on_minor_version(self) -> None:
        self.invokeBlack(
            ["--required-version", black.__version__.split(".")[0] + ".999", "-c", "0"],
            exit_code=1,
            ignore_config=True,
        )

    def test_required_version_does_not_match_version(self) -> None:
        result = BlackRunner().invoke(
            black.main,
            ["--required-version", "20.99b", "-c", "0"],
        )
        self.assertEqual(result.exit_code, 1)
        self.assertIn("required version", result.stderr)

    def test_preserves_line_endings(self) -> None:
        with TemporaryDirectory() as workspace:
            test_file = Path(workspace) / "test.py"
            for nl in ["\n", "\r\n"]:
                contents = nl.join(["def f(  ):", "    pass"])
                test_file.write_bytes(contents.encode())
                ff(test_file, write_back=black.WriteBack.YES)
                updated_contents: bytes = test_file.read_bytes()
                self.assertIn(nl.encode(), updated_contents)
                if nl == "\n":
                    self.assertNotIn(b"\r\n", updated_contents)

    def test_preserves_line_endings_via_stdin(self) -> None:
        for nl in ["\n", "\r\n"]:
            contents = nl.join(["def f(  ):", "    pass"])
            runner = BlackRunner()
            result = runner.invoke(
                black.main, ["-", "--fast"], input=BytesIO(contents.encode("utf-8"))
            )
            self.assertEqual(result.exit_code, 0)
            output = result.stdout_bytes
            self.assertIn(nl.encode("utf-8"), output)
            if nl == "\n":
                self.assertNotIn(b"\r\n", output)

    def test_preserves_line_endings_via_stdin_when_echoing_the_source(self) -> None:
        # Black writes the source back to stdout when it cannot format it, so a
        # formatting pipeline does not lose the file. That happens through the same
        # trailing-newline fixup as a successful run, which must add "\n" and not
        # the detected "\r\n" (the stream translates "\n" itself).
        contents = b"def f(:\r\n    pass"
        result = BlackRunner().invoke(black.main, ["-"], input=BytesIO(contents))
        self.assertEqual(result.exit_code, 123)
        self.assertEqual(result.stdout_bytes, contents + b"\r\n")

    def test_force_excluded_stdin_is_echoed_unchanged(self) -> None:
        # Content passed through stdin for a file that `--force-exclude` excludes is
        # written back byte for byte, whatever its line endings or encoding.
        args = [
            "--config",
            str(THIS_DIR / "empty.toml"),
            "--force-exclude",
            r"excluded\.py",
            "--stdin-filename",
            "excluded.py",
        ]
        for contents in (
            b"x  =  1\ny = 2\n",
            b"x  =  1\r\ny = 2\r\n",
            b"# -*- coding: latin-1 -*-\ns  =  '\xe9t\xe9'\n",
        ):
            runner = BlackRunner()
            result = runner.invoke(black.main, [*args, "-"], input=BytesIO(contents))
            self.assertEqual(result.exit_code, 0, result.stderr_bytes)
            self.assertEqual(result.stdout_bytes, contents)

        # Like an unchanged file, an excluded one produces no output when checking.
        for options in (["--check"], ["--diff"], ["--check", "--diff"]):
            runner = BlackRunner()
            result = runner.invoke(
                black.main,
                [*args, *options, "-"],
                input=BytesIO(b"x  =  1\n"),
            )
            self.assertEqual(result.exit_code, 0, result.stderr_bytes)
            self.assertEqual(result.stdout_bytes, b"")

    def test_normalize_line_endings(self) -> None:
        with TemporaryDirectory() as workspace:
            test_file = Path(workspace) / "test.py"
            for data, expected in (
                (b"c\r\nc\n ", b"c\r\nc\r\n"),
                (b"l\nl\r\n ", b"l\nl\n"),
            ):
                test_file.write_bytes(data)
                ff(test_file, write_back=black.WriteBack.YES)
                self.assertEqual(test_file.read_bytes(), expected)

    def test_root_logger_not_used_directly(self) -> None:
        def fail(*args: Any, **kwargs: Any) -> None:
            self.fail("Record created with root logger")

        with patch.multiple(
            logging.root,
            debug=fail,
            info=fail,
            warning=fail,
            error=fail,
            critical=fail,
            log=fail,
        ):
            ff(THIS_DIR / "util.py")

    def test_invalid_config_return_code(self) -> None:
        tmp_file = Path(black.dump_to_file())
        try:
            tmp_config = Path(black.dump_to_file())
            tmp_config.unlink()
            args = ["--config", str(tmp_config), str(tmp_file)]
            self.invokeBlack(args, exit_code=2, ignore_config=False)
        finally:
            tmp_file.unlink()

    def test_parse_pyproject_toml(self) -> None:
        test_toml_file = THIS_DIR / "test.toml"
        config = black.parse_pyproject_toml(str(test_toml_file))
        self.assertEqual(config["verbose"], 1)
        self.assertEqual(config["check"], "no")
        self.assertEqual(config["diff"], "y")
        self.assertEqual(config["color"], True)
        self.assertEqual(config["line_length"], 79)
        self.assertEqual(config["target_version"], ["py36", "py37", "py38"])
        self.assertEqual(config["python_cell_magics"], ["custom1", "custom2"])
        self.assertEqual(config["exclude"], r"\.pyi?$")
        self.assertEqual(config["include"], r"\.py?$")

    def test_cli_rejects_non_table_config(self) -> None:
        values = ('["--line-length", "88"]', '"line-length = 88"', "88", "false")
        configs = [(f"[tool]\nblack = {value}\n", "tool.black") for value in values]
        configs.append(("tool = 42\n", "tool"))
        configs.append(("project = 42\n\n[tool.black]\nline-length = 88\n", "project"))
        for contents, key in configs:
            for explicit_config in (True, False):
                with self.subTest(contents=contents, explicit_config=explicit_config):
                    with TemporaryDirectory() as workspace:
                        root = Path(workspace)
                        (root / ".git").mkdir()
                        config = root / "pyproject.toml"
                        config.write_text(contents, encoding="utf-8")
                        source = root / "example.py"
                        source.write_text("x=1\n", encoding="utf-8")
                        args = [str(source)]
                        if explicit_config:
                            args = ["--config", str(config), *args]

                        result = BlackRunner().invoke(
                            black.main, args, catch_exceptions=False
                        )

                        assert result.exit_code == 1
                        assert "Error reading configuration file" in result.stderr
                        assert f"Config key {key} must be a table" in result.stderr
                        assert source.read_text(encoding="utf-8") == "x=1\n"

    def test_cli_skips_non_table_tool_during_config_discovery(self) -> None:
        with TemporaryDirectory() as workspace, change_directory(Path(workspace)):
            Path("pyproject.toml").write_text(
                "[tool.black]\nskip-string-normalization = true\n", encoding="utf-8"
            )
            child = Path("child")
            child.mkdir()
            (child / "pyproject.toml").write_text('tool = "black"\n', encoding="utf-8")
            source = child / "example.py"
            source.write_text("value='hello'\n", encoding="utf-8")

            result = BlackRunner().invoke(
                black.main, [str(source)], catch_exceptions=False
            )

            assert result.exit_code == 0
            assert source.read_text(encoding="utf-8") == "value = 'hello'\n"

    def test_cli_rejects_malformed_pyproject_toml_without_traceback(self) -> None:
        cases: list[tuple[str, bytes]] = [
            ("malformed_black", b"[tool.black\nline-length = 88\n"),
            ("malformed_project", b'[project\nname = "example"\n'),
            ("invalid_utf8", b"# \xff\n"),
        ]
        for label, content in cases:
            for explicit_config in (False, True):
                with (
                    self.subTest(label=label, explicit_config=explicit_config),
                    TemporaryDirectory() as workspace,
                ):
                    root = Path(workspace)
                    config = root / "pyproject.toml"
                    config.write_bytes(content)
                    source = root / "example.py"
                    source.write_text("x=1\n", encoding="utf-8")
                    args = ["--check", str(source)]
                    if explicit_config:
                        args = ["--config", str(config), *args]

                    result = BlackRunner().invoke(
                        black.main, args, catch_exceptions=False
                    )

                    assert result.exit_code == 1
                    assert "Error reading configuration file:" in result.stderr
                    assert "Traceback" not in result.stderr
                    assert source.read_text(encoding="utf-8") == "x=1\n"

    def test_cli_with_explicit_valid_config_ignores_malformed_project_toml(
        self,
    ) -> None:
        with TemporaryDirectory() as workspace:
            root = Path(workspace)
            (root / "pyproject.toml").write_text(
                "[tool.black\nline-length = 88\n", encoding="utf-8"
            )
            valid_config = root / "valid.toml"
            valid_config.write_text(
                "[tool.black]\nline-length = 88\n", encoding="utf-8"
            )
            source = root / "example.py"
            source.write_text("x = 1\n", encoding="utf-8")

            result = BlackRunner().invoke(
                black.main,
                ["--config", str(valid_config), "--check", str(source)],
                catch_exceptions=False,
            )

            assert result.exit_code == 0

    def test_spellcheck_pyproject_toml(self) -> None:
        test_toml_file = THIS_DIR / "data" / "incorrect_spelling.toml"
        result = BlackRunner().invoke(
            black.main,
            [
                "--code=print('hello world')",
                "--verbose",
                f"--config={str(test_toml_file)}",
            ],
        )

        assert (
            r"Invalid config keys detected: 'ine_length', 'target_ersion' (in"
            rf" {test_toml_file})" in result.stderr
        )

    def test_parse_pyproject_toml_project_metadata(self) -> None:
        for test_toml, expected in [
            ("only_black_pyproject.toml", ["py310"]),
            ("only_metadata_pyproject.toml", ["py37", "py38", "py39", "py310"]),
            ("neither_pyproject.toml", None),
            ("both_pyproject.toml", ["py310"]),
        ]:
            test_toml_file = THIS_DIR / "data" / "project_metadata" / test_toml
            config = black.parse_pyproject_toml(str(test_toml_file))
            self.assertEqual(config.get("target_version"), expected)

    def test_infer_target_version(self) -> None:
        for version, expected in [
            ("3.6", [TargetVersion.PY36]),
            ("3.11.0rc1", [TargetVersion.PY311]),
            (
                ">=3.10",
                [
                    TargetVersion.PY310,
                    TargetVersion.PY311,
                    TargetVersion.PY312,
                    TargetVersion.PY313,
                    TargetVersion.PY314,
                    TargetVersion.PY315,
                ],
            ),
            (
                ">=3.10.6",
                [
                    TargetVersion.PY310,
                    TargetVersion.PY311,
                    TargetVersion.PY312,
                    TargetVersion.PY313,
                    TargetVersion.PY314,
                    TargetVersion.PY315,
                ],
            ),
            ("<3.6", [TargetVersion.PY33, TargetVersion.PY34, TargetVersion.PY35]),
            (">3.7,<3.10", [TargetVersion.PY38, TargetVersion.PY39]),
            (
                ">3.7,!=3.8,!=3.9",
                [
                    TargetVersion.PY310,
                    TargetVersion.PY311,
                    TargetVersion.PY312,
                    TargetVersion.PY313,
                    TargetVersion.PY314,
                    TargetVersion.PY315,
                ],
            ),
            (
                "> 3.9.4, != 3.10.3",
                [
                    TargetVersion.PY39,
                    TargetVersion.PY310,
                    TargetVersion.PY311,
                    TargetVersion.PY312,
                    TargetVersion.PY313,
                    TargetVersion.PY314,
                    TargetVersion.PY315,
                ],
            ),
            (
                "!=3.3,!=3.4",
                [
                    TargetVersion.PY35,
                    TargetVersion.PY36,
                    TargetVersion.PY37,
                    TargetVersion.PY38,
                    TargetVersion.PY39,
                    TargetVersion.PY310,
                    TargetVersion.PY311,
                    TargetVersion.PY312,
                    TargetVersion.PY313,
                    TargetVersion.PY314,
                    TargetVersion.PY315,
                ],
            ),
            (
                "==3.*",
                [
                    TargetVersion.PY33,
                    TargetVersion.PY34,
                    TargetVersion.PY35,
                    TargetVersion.PY36,
                    TargetVersion.PY37,
                    TargetVersion.PY38,
                    TargetVersion.PY39,
                    TargetVersion.PY310,
                    TargetVersion.PY311,
                    TargetVersion.PY312,
                    TargetVersion.PY313,
                    TargetVersion.PY314,
                    TargetVersion.PY315,
                ],
            ),
            ("==3.8.*", [TargetVersion.PY38]),
            (None, None),
            ("", None),
            ("invalid", None),
            ("==invalid", None),
            (">3.9,!=invalid", None),
            ("3", None),
            ("3.2", None),
            ("2.7.18", None),
            ("==2.7", None),
            (">3.10,<3.11", None),
        ]:
            test_toml = {"project": {"requires-python": version}}
            result = black.files.infer_target_version(test_toml)
            self.assertEqual(result, expected)

    def test_read_pyproject_toml(self) -> None:
        test_toml_file = THIS_DIR / "test.toml"
        fake_ctx = FakeContext()
        black.read_pyproject_toml(fake_ctx, None, str(test_toml_file))
        config = fake_ctx.default_map
        self.assertEqual(config["verbose"], "1")
        self.assertEqual(config["check"], "no")
        self.assertEqual(config["diff"], "y")
        self.assertEqual(config["color"], "True")
        self.assertEqual(config["line_length"], "79")
        self.assertEqual(config["target_version"], ["py36", "py37", "py38"])
        self.assertEqual(config["exclude"], r"\.pyi?$")
        self.assertEqual(config["include"], r"\.py?$")

    def test_read_pyproject_toml_rejects_non_string_regex_configs(self) -> None:
        for config_key, option_name in [
            ("include", "include"),
            ("force-exclude", "force-exclude"),
        ]:
            with self.subTest(config_key=config_key):
                with TemporaryDirectory() as workspace:
                    config = Path(workspace) / "pyproject.toml"
                    config.write_text(
                        f'[tool.black]\n{config_key} = ["not", "a", "regex"]\n',
                        encoding="utf-8",
                    )

                    fake_ctx = FakeContext()
                    with pytest.raises(click.BadOptionUsage) as exc_info:
                        black.read_pyproject_toml(fake_ctx, None, str(config))

                    assert exc_info.value.option_name == option_name
                    assert "must be a string" in exc_info.value.message

    def test_cli_rejects_non_string_pyproject_regex_configs(self) -> None:
        for config_key in ["include", "force-exclude"]:
            with self.subTest(config_key=config_key):
                with TemporaryDirectory() as workspace:
                    config = Path(workspace) / "pyproject.toml"
                    config.write_text(
                        f'[tool.black]\n{config_key} = ["not", "a", "regex"]\n',
                        encoding="utf-8",
                    )

                    result = BlackRunner().invoke(
                        black.main, ["--config", str(config), "--code", "print(1)"]
                    )

                    assert result.exit_code == 2
                    assert f"Config key {config_key} must be a string" in result.stderr

    def test_read_pyproject_toml_from_stdin(self) -> None:
        with TemporaryDirectory() as workspace:
            root = Path(workspace)

            src_dir = root / "src"
            src_dir.mkdir()

            src_pyproject = src_dir / "pyproject.toml"
            src_pyproject.touch()

            test_toml_content = (THIS_DIR / "test.toml").read_text(encoding="utf-8")
            src_pyproject.write_text(test_toml_content, encoding="utf-8")

            src_python = src_dir / "foo.py"
            src_python.touch()

            fake_ctx = FakeContext()
            fake_ctx.params["src"] = ("-",)
            fake_ctx.params["stdin_filename"] = str(src_python)

            with change_directory(root):
                black.read_pyproject_toml(fake_ctx, None, None)

            config = fake_ctx.default_map
            self.assertEqual(config["verbose"], "1")
            self.assertEqual(config["check"], "no")
            self.assertEqual(config["diff"], "y")
            self.assertEqual(config["color"], "True")
            self.assertEqual(config["line_length"], "79")
            self.assertEqual(config["target_version"], ["py36", "py37", "py38"])
            self.assertEqual(config["exclude"], r"\.pyi?$")
            self.assertEqual(config["include"], r"\.py?$")

    @pytest.mark.incompatible_with_mypyc
    def test_find_project_root(self) -> None:
        with TemporaryDirectory() as workspace:
            root = Path(workspace)
            test_dir = root / "test"
            test_dir.mkdir()

            src_dir = root / "src"
            src_dir.mkdir()

            root_pyproject = root / "pyproject.toml"
            root_pyproject.write_text("[tool.black]", encoding="utf-8")
            src_pyproject = src_dir / "pyproject.toml"
            src_pyproject.write_text("[tool.black]", encoding="utf-8")
            src_python = src_dir / "foo.py"
            src_python.touch()

            self.assertEqual(
                black.find_project_root((src_dir, test_dir)),
                (root.resolve(), "pyproject.toml"),
            )
            self.assertEqual(
                black.find_project_root((src_dir,)),
                (src_dir.resolve(), "pyproject.toml"),
            )
            self.assertEqual(
                black.find_project_root((src_python,)),
                (src_dir.resolve(), "pyproject.toml"),
            )

            with change_directory(test_dir):
                self.assertEqual(
                    black.find_project_root(("-",), stdin_filename="../src/a.py"),
                    (src_dir.resolve(), "pyproject.toml"),
                )

            src_sub = src_dir / "sub"
            src_sub.mkdir()

            src_sub_pyproject = src_sub / "pyproject.toml"
            src_sub_pyproject.touch()  # empty

            src_sub_python = src_sub / "bar.py"

            # we skip src_sub_pyproject since it is missing the [tool.black] section
            self.assertEqual(
                black.find_project_root((src_sub_python,)),
                (src_dir.resolve(), "pyproject.toml"),
            )

    @pytest.mark.incompatible_with_mypyc
    def test_find_project_root_no_common_parent(self) -> None:
        # Absolute vs relative paths share no parents on any platform. That is
        # the same empty-intersection situation as C:\... and D:\... on Windows.
        cases: list[tuple[str, ...]] = [("/work/app/a.py", "tmp/b.py")]
        if sys.platform == "win32":
            cases.append((r"C:\work\app\a.py", r"D:\tmp\b.py"))

        for srcs in cases:
            parents = [set(Path(src).parents) for src in srcs]
            self.assertFalse(set.intersection(*parents))
            with self.subTest(srcs=srcs):
                self.assertEqual(
                    black.files._find_project_root_cached(srcs), (None, None)
                )

        if sys.platform == "win32":
            self.assertEqual(
                black.find_project_root((r"C:\work\app\a.py", r"D:\tmp\b.py")),
                (None, None),
            )

    def test_is_filesystem_root(self) -> None:
        root = Path("/").resolve()
        self.assertTrue(black.files.is_filesystem_root(root))
        self.assertTrue(black.files.is_filesystem_root(Path("/")))
        with TemporaryDirectory() as workspace:
            self.assertFalse(black.files.is_filesystem_root(Path(workspace)))
            self.assertFalse(
                black.files.is_filesystem_root(Path(workspace) / "file.py")
            )

    @pytest.mark.incompatible_with_mypyc
    def test_is_filesystem_root_error_handling(self) -> None:
        with patch.object(Path, "resolve", side_effect=OSError("permission denied")):
            self.assertFalse(black.files.is_filesystem_root(Path("/")))
        with patch.object(Path, "resolve", side_effect=RuntimeError("symlink loop")):
            self.assertFalse(black.files.is_filesystem_root(Path("/")))

    @pytest.mark.incompatible_with_mypyc
    def test_warn_on_reformatting_root(self) -> None:
        runner = BlackRunner()
        root_path = str(Path("/").resolve())
        with patch("black.get_sources", return_value=set()):
            result = runner.invoke(black.main, [root_path])
            self.assertIn(
                "Warning: formatting the filesystem root can affect files outside your"
                " project.",
                result.stderr,
            )
            result_multi = runner.invoke(black.main, [root_path, root_path])
            self.assertEqual(
                result_multi.stderr.count(
                    "Warning: formatting the filesystem root can affect files outside"
                    " your project."
                ),
                1,
            )

        with TemporaryDirectory() as workspace:
            result = runner.invoke(black.main, [workspace])
            self.assertNotIn(
                "Warning: formatting the filesystem root can affect files outside your"
                " project.",
                result.stderr,
            )

        result = runner.invoke(black.main, ["-"], input=b"x = 1\n")
        self.assertNotIn(
            "Warning: formatting the filesystem root can affect files outside your"
            " project.",
            result.stderr,
        )

    @pytest.mark.incompatible_with_mypyc
    @patch("black.files.find_user_pyproject_toml")
    def test_find_pyproject_toml_no_common_parent(
        self, find_user_pyproject_toml: MagicMock
    ) -> None:
        if system() != "Windows":
            return

        with TemporaryDirectory() as workspace:
            user_config = Path(workspace) / "user-pyproject.toml"
            user_config.write_text("[tool.black]", encoding="utf-8")
            find_user_pyproject_toml.return_value = user_config

            # Sources on different drives share no project root, so the
            # project-level config is skipped and the user-level config
            # applies, same as when the project root has no pyproject.toml.
            result = black.files.find_pyproject_toml(
                (r"C:\work\app\a.py", r"D:\tmp\b.py")
            )
            self.assertEqual(result, str(user_config))

    @pytest.mark.incompatible_with_mypyc
    @patch("black.files.find_user_pyproject_toml")
    @patch("black.files.find_project_root")
    @patch("black.find_project_root")
    def test_no_common_parent_warns_and_formats(
        self,
        find_project_root: MagicMock,
        files_find_project_root: MagicMock,
        find_user_pyproject_toml: MagicMock,
    ) -> None:
        find_project_root.return_value = (None, None)
        files_find_project_root.return_value = (None, None)
        find_user_pyproject_toml.return_value = Path("does-not-exist")

        runner = BlackRunner()
        with TemporaryDirectory() as workspace:
            root = Path(workspace)
            project1 = root / "project1"
            project2 = root / "project2"
            project1.mkdir()
            project2.mkdir()
            (project1 / "a.py").write_text("x=1\n", encoding="utf-8")
            (project2 / "b.py").write_text("y=2\n", encoding="utf-8")

            def invoke(args: list[str]) -> tuple[int, str]:
                for path in (project1 / "a.py", project2 / "b.py"):
                    path.write_text("x=1\n", encoding="utf-8")
                result = runner.invoke(
                    black.main,
                    [str(project1), str(project2), *args],
                    catch_exceptions=False,
                )
                return result.exit_code, result.output

            exit_code, output = invoke([])
            assert exit_code == 0, output
            assert "No project root could be identified" in output
            assert "reformatted" in output
            assert "a.py" in output and "b.py" in output

            exit_code, output = invoke(["--quiet"])
            assert exit_code == 0, output
            assert "No project root could be identified" not in output

            exit_code, output = invoke(["--config", str(THIS_DIR / "empty.toml")])
            assert exit_code == 0, output
            assert "No project root could be identified" not in output
            assert "reformatted" in output

    @patch(
        "black.files.find_user_pyproject_toml",
    )
    def test_find_pyproject_toml(self, find_user_pyproject_toml: MagicMock) -> None:
        find_user_pyproject_toml.side_effect = RuntimeError()

        with redirect_stderr(io.StringIO()) as stderr:
            result = black.files.find_pyproject_toml(
                path_search_start=(str(Path.cwd().root),)
            )

        assert result is None
        err = stderr.getvalue()
        assert "Ignoring user configuration" in err

    @patch(
        "black.files.find_user_pyproject_toml",
        black.files.find_user_pyproject_toml.__wrapped__,
    )
    def test_find_user_pyproject_toml_linux(self) -> None:
        if system() == "Windows":
            return

        # Test if XDG_CONFIG_HOME is checked
        with TemporaryDirectory() as workspace:
            tmp_user_config = Path(workspace) / "black"
            with patch.dict("os.environ", {"XDG_CONFIG_HOME": workspace}):
                self.assertEqual(
                    black.files.find_user_pyproject_toml(), tmp_user_config.resolve()
                )

        # Test fallback for XDG_CONFIG_HOME
        with patch.dict("os.environ"):
            os.environ.pop("XDG_CONFIG_HOME", None)
            fallback_user_config = Path("~/.config").expanduser() / "black"
            self.assertEqual(
                black.files.find_user_pyproject_toml(), fallback_user_config.resolve()
            )

    def test_find_user_pyproject_toml_windows(self) -> None:
        if system() != "Windows":
            return

        user_config_path = Path.home() / ".black"
        self.assertEqual(
            black.files.find_user_pyproject_toml(), user_config_path.resolve()
        )

    def test_bpo_33660_workaround(self) -> None:
        if system() == "Windows":
            return

        root = Path("/")
        path = Path("workspace") / "project"
        report = black.Report(verbose=True)
        resolves_outside = black.resolves_outside_root_or_cannot_stat(
            path, root, report
        )
        self.assertIs(resolves_outside, False)

    def test_normalize_path_ignore_windows_junctions_outside_of_root(self) -> None:
        if system() != "Windows":
            return

        with TemporaryDirectory() as workspace:
            root = Path(workspace)
            junction_dir = root / "junction"
            junction_target_outside_of_root = root / ".."
            os.system(f"mklink /J {junction_dir} {junction_target_outside_of_root}")

            report = black.Report(verbose=True)
            resolves_outside = black.resolves_outside_root_or_cannot_stat(
                junction_dir, root, report
            )
            # Manually delete for Python < 3.8
            os.system(f"rmdir {junction_dir}")

            self.assertIs(resolves_outside, True)

    def test_newline_comment_interaction(self) -> None:
        source = "class A:\\\r\n# type: ignore\n pass\n"
        output = black.format_str(source, mode=DEFAULT_MODE)
        black.assert_stable(source, output, mode=DEFAULT_MODE)

    def test_bpo_2142_workaround(self) -> None:
        # https://bugs.python.org/issue2142

        source, _ = read_data("miscellaneous", "missing_final_newline")
        # read_data adds a trailing newline
        source = source.rstrip()
        expected, _ = read_data("miscellaneous", "missing_final_newline.diff")
        tmp_file = Path(black.dump_to_file(source, ensure_final_newline=False))
        diff_header = re.compile(
            rf"{re.escape(str(tmp_file))}\t\d\d\d\d-\d\d-\d\d "
            r"\d\d:\d\d:\d\d\.\d\d\d\d\d\d\+\d\d:\d\d"
        )
        try:
            result = BlackRunner().invoke(black.main, ["--diff", str(tmp_file)])
            self.assertEqual(result.exit_code, 0)
        finally:
            os.unlink(tmp_file)
        actual = result.stdout
        actual = diff_header.sub(DETERMINISTIC_HEADER, actual)
        self.assertEqual(actual, expected)

    @staticmethod
    def compare_results(
        result: click.testing.Result, expected_value: str, expected_exit_code: int
    ) -> None:
        """Helper method to test the value and exit code of a click Result."""
        assert (
            result.stdout == expected_value
        ), "The output did not match the expected value."
        assert result.exit_code == expected_exit_code, "The exit code is incorrect."

    def test_code_option(self) -> None:
        """Test the code option with no changes."""
        code = 'print("Hello world")\n'
        args = ["--code", code]
        result = BlackRunner().invoke(black.main, args)

        self.compare_results(result, code, 0)

    def test_code_option_changed(self) -> None:
        """Test the code option when changes are required."""
        code = "print('hello world')"
        formatted = black.format_str(code, mode=DEFAULT_MODE)

        args = ["--code", code]
        result = BlackRunner().invoke(black.main, args)

        self.compare_results(result, formatted, 0)

    def test_code_option_check(self) -> None:
        """Test the code option when check is passed."""
        args = ["--check", "--code", 'print("Hello world")\n']
        result = BlackRunner().invoke(black.main, args)
        self.compare_results(result, "", 0)

    def test_code_option_check_changed(self) -> None:
        """Test the code option when changes are required, and check is passed."""
        args = ["--check", "--code", "print('hello world')"]
        result = BlackRunner().invoke(black.main, args)
        self.compare_results(result, "", 1)

    def test_code_option_diff(self) -> None:
        """Test the code option when diff is passed."""
        code = "print('hello world')"
        formatted = black.format_str(code, mode=DEFAULT_MODE)
        result_diff = diff(code, formatted, "STDIN", "STDOUT")

        args = ["--diff", "--code", code]
        result = BlackRunner().invoke(black.main, args)

        # Remove time from diff
        output = DIFF_TIME.sub("", result.output)

        assert output == result_diff, "The output did not match the expected value."
        assert result.exit_code == 0, "The exit code is incorrect."

    def test_code_option_color_diff(self) -> None:
        """Test the code option when color and diff are passed."""
        code = "print('hello world')"
        formatted = black.format_str(code, mode=DEFAULT_MODE)

        result_diff = diff(code, formatted, "STDIN", "STDOUT")
        result_diff = color_diff(result_diff)

        args = ["--diff", "--color", "--code", code]
        result = BlackRunner().invoke(black.main, args)

        # Remove time from diff
        output = DIFF_TIME.sub("", result.output)

        assert output == result_diff, "The output did not match the expected value."
        assert result.exit_code == 0, "The exit code is incorrect."

    @pytest.mark.incompatible_with_mypyc
    def test_code_option_safe(self) -> None:
        """Test that the code option throws an error when the sanity checks fail."""
        # Patch black.assert_equivalent to ensure the sanity checks fail
        with patch.object(black, "assert_equivalent", side_effect=AssertionError):
            code = 'print("Hello world")'
            error_msg = f"{code}\nerror: cannot format <string>: \n"

            args = ["--safe", "--code", code]
            result = BlackRunner().invoke(black.main, args)

            assert error_msg == result.output
            assert result.exit_code == 123

    def test_code_option_fast(self) -> None:
        """Test that the code option ignores errors when the sanity checks fail."""
        # Patch black.assert_equivalent to ensure the sanity checks fail
        with patch.object(black, "assert_equivalent", side_effect=AssertionError):
            code = 'print("Hello world")'
            formatted = black.format_str(code, mode=DEFAULT_MODE)

            args = ["--fast", "--code", code]
            result = BlackRunner().invoke(black.main, args)

            self.compare_results(result, formatted, 0)

    @pytest.mark.incompatible_with_mypyc
    def test_code_option_config(self) -> None:
        """
        Test that the code option finds the pyproject.toml in the current directory.
        """
        with patch.object(black, "parse_pyproject_toml", return_value={}) as parse:
            args = ["--code", "print"]
            # This is the only directory known to contain a pyproject.toml
            with change_directory(PROJECT_ROOT):
                BlackRunner().invoke(black.main, args)
                pyproject_path = Path(Path.cwd(), "pyproject.toml").resolve()

            assert (
                len(parse.mock_calls) >= 1
            ), "Expected config parse to be called with the current directory."

            _, call_args, _ = parse.mock_calls[0]
            assert (
                call_args[0].lower() == str(pyproject_path).lower()
            ), "Incorrect config loaded."

    @pytest.mark.incompatible_with_mypyc
    def test_code_option_parent_config(self) -> None:
        """
        Test that the code option finds the pyproject.toml in the parent directory.
        """
        with patch.object(black, "parse_pyproject_toml", return_value={}) as parse:
            with change_directory(THIS_DIR):
                args = ["--code", "print"]
                BlackRunner().invoke(black.main, args)

                pyproject_path = Path(Path().cwd().parent, "pyproject.toml").resolve()
                assert (
                    len(parse.mock_calls) >= 1
                ), "Expected config parse to be called with the current directory."

                _, call_args, _ = parse.mock_calls[0]
                assert (
                    call_args[0].lower() == str(pyproject_path).lower()
                ), "Incorrect config loaded."

    def test_for_handled_unexpected_eof_error(self) -> None:
        """
        Test that an unexpected EOF SyntaxError is nicely presented.
        """
        with pytest.raises(black.parsing.InvalidInput) as exc_info:
            black.lib2to3_parse("print(", {})

        exc_info.match(
            re.escape(
                "cannot parse: 1:6\n"
                "    print(\n"
                "         ^\n"
                "TokenError: Unexpected EOF in multi-line statement"
            )
        )

    def test_line_ranges_with_code_option(self) -> None:
        code = textwrap.dedent("""\
            if  a  ==  b:
                print  ( "OK" )
            """)
        args = ["--line-ranges=1-1", "--code", code]
        result = BlackRunner().invoke(black.main, args)

        expected = textwrap.dedent("""\
            if a == b:
                print  ( "OK" )
            """)
        self.compare_results(result, expected, expected_exit_code=0)

    def test_line_ranges_with_stdin(self) -> None:
        code = textwrap.dedent("""\
            if  a  ==  b:
                print  ( "OK" )
            """)
        runner = BlackRunner()
        result = runner.invoke(
            black.main, ["--line-ranges=1-1", "-"], input=BytesIO(code.encode("utf-8"))
        )

        expected = textwrap.dedent("""\
            if a == b:
                print  ( "OK" )
            """)
        self.compare_results(result, expected, expected_exit_code=0)

    def test_line_ranges_with_source(self) -> None:
        with TemporaryDirectory() as workspace:
            test_file = Path(workspace) / "test.py"
            test_file.write_text(
                textwrap.dedent("""\
            if  a  ==  b:
                print  ( "OK" )
            """),
                encoding="utf-8",
            )
            args = ["--line-ranges=1-1", str(test_file)]
            result = BlackRunner().invoke(black.main, args)
            assert not result.exit_code

            formatted = test_file.read_text(encoding="utf-8")
            expected = textwrap.dedent("""\
            if a == b:
                print  ( "OK" )
            """)
            assert expected == formatted

    def test_line_ranges_do_not_format_later_identical_lines(self) -> None:
        original_line = 'print ( "format me" )\n'
        formatted_line = 'print("format me")\n'
        source = original_line * 5
        expected = original_line + formatted_line * 2 + original_line * 2

        assert (
            black.format_str(source, mode=black.FileMode(), lines=[(2, 3)]) == expected
        )

    def test_disjoint_line_ranges_leave_repeated_middle_line_unchanged(self) -> None:
        original_line = 'print ( "format me" )\n'
        formatted_line = 'print("format me")\n'
        source = original_line * 3
        expected = formatted_line + original_line + formatted_line

        assert (
            black.format_str(source, mode=black.FileMode(), lines=[(1, 1), (3, 3)])
            == expected
        )

    def test_line_ranges_at_start_of_file_stay_inside_joined_statement(self) -> None:
        # Regression for https://github.com/psf/black/issues/4052: the lines that
        # are joined away in the first pass must not select the lines below.
        source = (
            "def restrict_to_this_line(arg1,\n"
            "  arg2,\n"
            "  arg3):\n"
            '  print  ( "This should not be formatted." )\n'
            '  print  ( "This should not be formatted." )\n'
        )

        expected = (
            "def restrict_to_this_line(arg1, arg2, arg3):\n"
            '    print  ( "This should not be formatted." )\n'
            '    print  ( "This should not be formatted." )\n'
        )

        assert (
            black.format_str(source, mode=black.FileMode(), lines=[(1, 3)]) == expected
        )

    def test_line_ranges_removed_at_start_of_file_stay_unformatted(self) -> None:
        # Regression for https://github.com/psf/black/issues/4052: the leading lines
        # that the first pass removes must not make the second pass format the file.
        source = "\n\nx  =  1\n"
        expected = "x  =  1\n"

        assert (
            black.format_str(source, mode=black.FileMode(), lines=[(2, 2)]) == expected
        )

    def test_line_ranges_after_leading_blank_lines_target_the_right_lines(self) -> None:
        # The parse tree must carry the file's real line numbers, so a range
        # selects the same line it would select without the leading blank
        # lines. It used to be off by the number of stripped leading lines,
        # silently reformatting an unrelated line further down the file.
        source = (
            "\n\n\n"
            'print ( "a" )\n'
            'print ( "b" )\n'
            'print ( "c" )\n'
            'print ( "d" )\n'
            'print ( "e" )\n'
            'print ( "f" )\n'
        )

        expected = (
            'print ( "a" )\n'
            'print("b")\n'
            'print ( "c" )\n'
            'print ( "d" )\n'
            'print ( "e" )\n'
            'print ( "f" )\n'
        )

        assert (
            black.format_str(source, mode=black.FileMode(), lines=[(5, 5)]) == expected
        )

    def test_line_ranges_fmt_off_prefix_comment_indentation_is_stable(self) -> None:
        expected = textwrap.dedent("""\
            def f():
                x = 1
                # note
                y = [  # fmt: off
                ]  # fmt: on
            """)
        source = expected.replace("x = 1", "x=1")
        mode = black.Mode()
        lines = [(2, 2)]

        formatted = black.format_str(source, mode=mode, lines=lines)
        assert formatted == expected
        assert black.format_str(formatted, mode=mode, lines=lines) == expected

    def test_line_ranges_preserves_unselected_prefix_trailing_whitespace(self) -> None:
        # This regression stays inline because it requires literal trailing spaces,
        # which would fail `git diff --check` in a data case file.
        source = (
            "   #  format whitespace   \n"
            'print( "format me" )   \n'
            "      \n"
            "\n"
            "   #  don't format whitespace   \n"
            'print("don\'t format me"  )     \n'
            "      \n"
        )

        expected = (
            "#  format whitespace\n"
            'print("format me")\n'
            "\n"
            "\n"
            "   #  don't format whitespace   \n"
            'print("don\'t format me"  )     \n'
            "      \n"
        )

        assert (
            black.format_str(source, mode=black.FileMode(), lines=[(1, 3)]) == expected
        )

    def test_line_ranges_blank_lines_after_imports(self) -> None:
        source = "import os\n\n\nx = 1\n"
        assert black.format_str(source, mode=black.FileMode(), lines=[(1, 1)]) == source

        source_class = "import os\n\n\n\nclass Foo:\n    pass\n"
        assert (
            black.format_str(
                source_class, mode=black.FileMode(preview=True), lines=[(1, 1)]
            )
            == source_class
        )

        source_unselected_import = "import os\nx =  1\n"
        assert (
            black.format_str(
                source_unselected_import, mode=black.FileMode(), lines=[(2, 2)]
            )
            == "import os\n\nx = 1\n"
        )

        source_two_unselected = "import os\nx = 1\ny =  2\n"
        assert (
            black.format_str(
                source_two_unselected, mode=black.FileMode(), lines=[(3, 3)]
            )
            == "import os\nx = 1\ny = 2\n"
        )

    def test_line_ranges_remove_selected_trailing_blank_lines(self) -> None:
        # Selecting up to the last line lets Black drop the extra trailing blank
        # lines there, the same way a full-file run does. Blank lines past the
        # requested range are left alone.
        source = "x  =  1\n\n"
        assert (
            black.format_str(source, mode=black.FileMode(), lines=[(1, 2)]) == "x = 1\n"
        )
        assert (
            black.format_str(source, mode=black.FileMode(), lines=[(1, 1)])
            == "x = 1\n\n"
        )

        source_multiple = "x  =  1\n\n\n"
        assert (
            black.format_str(source_multiple, mode=black.FileMode(), lines=[(1, 3)])
            == "x = 1\n"
        )

    def test_line_ranges_with_multiple_sources(self) -> None:
        with TemporaryDirectory() as workspace:
            test1_file = Path(workspace) / "test1.py"
            test1_file.write_text("", encoding="utf-8")
            test2_file = Path(workspace) / "test2.py"
            test2_file.write_text("", encoding="utf-8")
            args = ["--line-ranges=1-1", str(test1_file), str(test2_file)]
            result = BlackRunner().invoke(black.main, args)
            assert result.exit_code == 1
            assert result.stderr_bytes is not None
            assert (
                "Cannot use --line-ranges to format multiple files"
                in result.stderr_bytes.decode()
            )

    def test_line_ranges_with_ipynb(self) -> None:
        with TemporaryDirectory() as workspace:
            test_file = Path(workspace) / "test.ipynb"
            test_file.write_text("{}", encoding="utf-8")
            args = ["--line-ranges=1-1", "--ipynb", str(test_file)]
            result = BlackRunner().invoke(black.main, args)
            assert result.stderr_bytes is not None
            assert (
                "Cannot use --line-ranges with ipynb files"
                in result.stderr_bytes.decode()
            )
            assert result.exit_code == 1

    def test_line_ranges_in_pyproject_toml(self) -> None:
        config = THIS_DIR / "data" / "invalid_line_ranges.toml"
        result = BlackRunner().invoke(
            black.main, ["--code", "print()", "--config", str(config)]
        )
        assert result.exit_code == 2
        assert result.stderr_bytes is not None
        assert (
            b"Cannot use line-ranges in the pyproject.toml file." in result.stderr_bytes
        )

    def test_code_in_pyproject_toml(self) -> None:
        config = THIS_DIR / "data" / "invalid_code.toml"
        result = BlackRunner().invoke(black.main, [".", "--config", str(config)])
        assert result.exit_code == 2
        assert result.stderr_bytes is not None
        assert b"Cannot use code in the pyproject.toml file." in result.stderr_bytes

    def test_lines_with_leading_tabs_expanded(self) -> None:
        # See CVE-2024-21503. Mostly test that this completes in a reasonable
        # time.
        payload = "\t" * 10_000
        assert lines_with_leading_tabs_expanded(payload) == [payload]

        tab = " " * 4
        assert lines_with_leading_tabs_expanded("\tx") == [f"{tab}x"]
        assert lines_with_leading_tabs_expanded("\t\tx") == [f"{tab}{tab}x"]
        assert lines_with_leading_tabs_expanded("\tx\n  y") == [f"{tab}x", "  y"]

    def test_carriage_return_edge_cases(self) -> None:
        # These tests are here instead of in the normal cases because
        # of git's newline normalization and because it's hard to
        # get `\r` vs `\r\n` vs `\n` to display properly
        assert (
            black.format_str(
                "try:\\\r# type: ignore\n pass\nfinally:\n pass\n",
                mode=black.FileMode(),
            )
            == "try:  # type: ignore\r    pass\rfinally:\r    pass\r"
        )
        assert black.format_str("{\r}", mode=black.FileMode()) == "{}\r"
        assert black.format_str("pass #\r#\n", mode=black.FileMode()) == "pass  #\r#\r"

        assert black.format_str("x=\\\r\n1", mode=black.FileMode()) == "x = 1\r\n"
        assert black.format_str("x=\\\n1", mode=black.FileMode()) == "x = 1\n"
        assert black.format_str("x=\\\r1", mode=black.FileMode()) == "x = 1\r"
        assert (
            black.format_str("class A\\\r\n:...", mode=black.FileMode())
            == "class A: ...\r\n"
        )
        assert (
            black.format_str("class A\\\n:...", mode=black.FileMode())
            == "class A: ...\n"
        )
        assert (
            black.format_str("class A\\\r:...", mode=black.FileMode())
            == "class A: ...\r"
        )

    def test_docstring_with_non_newline_line_break(self) -> None:
        # These tests are here instead of in the normal cases because a form feed
        # and the Unicode separators are invisible in a diff.
        #
        # Only \n, \r and \r\n end a line for the Python parser, so the other
        # characters str.splitlines() breaks on are ordinary characters of a
        # docstring's value. Reformatting must not turn one of them into a
        # newline, which would change the value of the docstring.
        for line_break in ("\x0c", "\x0b", "\x85", "\u2028", "\u2029"):
            for source in (
                f'def f():\n    """a{line_break}b\n    c"""\n',
                f'def f():\n    """a\n    b{line_break}c"""\n',
            ):
                formatted = black.format_str(source, mode=black.FileMode())
                # Black's own AST check normalizes docstring whitespace away, so
                # the docstring's value has to be compared directly here.
                before = docstring_value(source)
                after = docstring_value(formatted)
                assert before == after, f"{line_break!r}: {source!r} -> {formatted!r}"
                assert black.format_str(formatted, mode=black.FileMode()) == formatted

    def test_docstring_still_splits_on_real_line_breaks(self) -> None:
        # The counterpart to the test above: CR and CRLF *are* line breaks for
        # the Python parser, so they must keep being treated as line endings.
        # Without this, narrowing the split to LF alone passes the whole suite.
        quotes = chr(34) * 3
        for newline in ("\n", "\r\n", "\r"):
            docstring = quotes + "a" + newline + "    b" + quotes
            source = "def f():" + newline + "    " + docstring + newline
            formatted = black.format_str(source, mode=black.FileMode())
            value = docstring_value(formatted)
            # Two docstring lines, not one: the break survived the round trip.
            assert value.count("\n") == 1, f"{newline!r}: {value!r}"
            assert formatted == black.format_str(formatted, mode=black.FileMode())

    def test_newline_type_detection(self) -> None:
        mode = Mode()
        newline_types = ["A\n", "A\r\n", "A\r"]
        for test_case in itertools.permutations(newline_types):
            assert black.format_str("".join(test_case), mode=mode) == test_case[0] * 3

    def test_decode_with_encoding(self) -> None:
        # This uses temporary files since some editors (including GitHub)
        # struggle with displaying and/or editing non utf-8 data
        # \xfc is iso-8859-1 for ü
        with NamedTemporaryFile(delete=False) as first_line:
            first_line.write(
                b"# -*- coding: iso-8859-1 -*-\n"
                b"# 2002-11-22 J\xfcrgen Hermann <jh@web.de>\n"
            )
            first_line.close()
            self.assertFalse(
                ff(Path(first_line.name)),
                "Failed to properly detect encoding",
            )

        with NamedTemporaryFile(delete=False) as second_line:
            second_line.write(
                b"#! /usr/bin/env python3\n"
                b"# -*- coding: iso-8859-1 -*-\n"
                b"# 2002-11-22 J\xfcrgen Hermann <jh@web.de>\n"
            )
            second_line.close()
            self.assertFalse(
                ff(Path(second_line.name)),
                "Failed to properly detect encoding on second line",
            )

    def test_ignored_encoding_declaration_stays_ignored(self) -> None:
        # Python ignores an encoding declaration below the second line. Removing
        # all the blank lines before it would move it onto the first two lines
        # and change how the file is decoded, so up to two lines are retained.
        for source, expected in (
            (
                "\n\n# -*- coding: latin-1 -*-\nx  =  1\n",
                "\n\n# -*- coding: latin-1 -*-\nx = 1\n",
            ),
            (
                "\n\n\n\n# -*- coding: latin-1 -*-\nx  =  1\n",
                "\n\n# -*- coding: latin-1 -*-\nx = 1\n",
            ),
            (
                "\n\n# comment\n# vim: set fileencoding=cp1252 :\nx  =  1\n",
                "\n# comment\n# vim: set fileencoding=cp1252 :\nx = 1\n",
            ),
            (
                "\n\n# coding: unknown-encoding\nx  =  1\n",
                "\n\n# coding: unknown-encoding\nx = 1\n",
            ),
        ):
            self.assertEqual(
                black.format_file_contents(source, fast=False, mode=DEFAULT_MODE),
                expected,
            )

    def test_ignored_encoding_declaration_stays_ignored_in_file(self) -> None:
        # The file is written with the encoding it was read with, so the value
        # of non-ASCII text only stays the same if the declaration stays ignored.
        for prefix in (b"", b"\xef\xbb\xbf"):
            source = '\n\n# -*- coding: latin-1 -*-\nx  =  "\xe9"\n'.encode()
            expected = '\n\n# -*- coding: latin-1 -*-\nx = "\xe9"\n'.encode()
            with TemporaryDirectory() as workspace:
                path = Path(workspace) / "encoding.py"
                path.write_bytes(prefix + source)
                self.assertTrue(
                    black.format_file_in_place(
                        path,
                        fast=False,
                        mode=DEFAULT_MODE,
                        write_back=black.WriteBack.YES,
                    )
                )
                self.assertEqual(path.read_bytes(), prefix + expected)

    def test_encoding_declaration_moved_without_effect(self) -> None:
        # Leading blank lines are still removed when moving the declaration
        # doesn't change how Python decodes the file.
        for source, expected in (
            (
                "\n\n# -*- coding: utf-8 -*-\nx  =  1\n",
                "# -*- coding: utf-8 -*-\nx = 1\n",
            ),
            (
                "\n# -*- coding: latin-1 -*-\nx  =  1\n",
                "# -*- coding: latin-1 -*-\nx = 1\n",
            ),
            ("\n\nx  =  1\n", "x = 1\n"),
        ):
            self.assertEqual(
                black.format_file_contents(source, fast=False, mode=DEFAULT_MODE),
                expected,
            )

    def test_fmt_off_unclosed_trailing_blank_lines(self) -> None:
        cases = [
            '# fmt: off\n\nprint("hello")\n\n',
            "# fmt: off\nx = 1\n# tail comment\n\n",
            "# fmt: off\nx = 1\n\n\n\n",
            "def f():\n    # fmt: off\n    x = 1\n\n",
            "def f():\n    # fmt: off\n    x = 1\n    # tail comment\n\n",
            "def f():\n    if condition:\n        # fmt: off\n        x = 1\n\n\n",
            (
                "def f():\n"
                "    if condition:\n"
                "        # fmt: off\n"
                "        x = 1\n"
                "        # inner tail\n"
                "    # outer tail\n\n\n"
            ),
        ]
        for src in cases:
            for nl in ("\n", "\r\n"):
                source = src.replace("\n", nl)
                with self.subTest(source=source):
                    with TemporaryDirectory() as workspace:
                        path = Path(workspace) / "test.py"
                        path.write_bytes(source.encode("utf-8"))
                        changed = black.format_file_in_place(
                            path,
                            fast=False,
                            mode=DEFAULT_MODE,
                            write_back=black.WriteBack.YES,
                        )
                        self.assertFalse(changed)
                        self.assertEqual(path.read_bytes(), source.encode("utf-8"))

    def test_fmt_off_closed_trailing_blank_lines_are_normalized(self) -> None:
        cases = [
            (
                "# fmt: off\nx = 1\n# fmt: on\n\n\n",
                "# fmt: off\nx = 1\n# fmt: on\n",
            ),
            (
                "def f():\n    # fmt: off\n    x = 1\n    # fmt: on\n\n\n",
                "def f():\n    # fmt: off\n    x = 1\n    # fmt: on\n",
            ),
            (
                "def f():\n    # fmt: off\n    x = 1\n    # fmt: on\n    y = 2\n\n\n",
                "def f():\n    # fmt: off\n    x = 1\n    # fmt: on\n    y = 2\n",
            ),
        ]
        for src, expected in cases:
            self.assertEqual(
                black.format_file_contents(src, fast=False, mode=DEFAULT_MODE),
                expected,
            )

    def test_fmt_off_unclosed_formats_preceding_code_and_preserves_trailing(
        self,
    ) -> None:
        source = "def f(  a,  b  ):\n    # fmt: off\n    x =    1   + 2\n\n\n"
        expected = "def f(a, b):\n    # fmt: off\n    x =    1   + 2\n\n\n"
        self.assertEqual(
            black.format_file_contents(source, fast=False, mode=DEFAULT_MODE),
            expected,
        )


class TestCaching:
    def test_get_cache_dir(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # Create multiple cache directories
        workspace1 = tmp_path / "ws1"
        workspace1.mkdir()
        workspace2 = tmp_path / "ws2"
        workspace2.mkdir()

        # Force user_cache_dir to use the temporary directory for easier assertions
        patch_user_cache_dir = patch(
            target="black.cache.user_cache_dir",
            autospec=True,
            return_value=str(workspace1),
        )

        # If BLACK_CACHE_DIR is not set, use user_cache_dir
        monkeypatch.delenv("BLACK_CACHE_DIR", raising=False)
        with patch_user_cache_dir:
            assert get_cache_dir().parent == workspace1

        # If it is set, use the path provided in the env var.
        monkeypatch.setenv("BLACK_CACHE_DIR", str(workspace2))
        assert get_cache_dir().parent == workspace2

        # An explicit directory takes precedence over BLACK_CACHE_DIR.
        workspace3 = tmp_path / "ws3"
        assert get_cache_dir(workspace3).parent == workspace3

    @pytest.mark.parametrize("multiple_files", [False, True])
    def test_cache_dir_option(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        multiple_files: bool,
    ) -> None:
        env_cache_dir = tmp_path / "env-cache"
        cli_cache_dir = tmp_path / "cli-cache"
        source_dir = tmp_path / "src"
        source_dir.mkdir()
        sources = [source_dir / "one.py"]
        if multiple_files:
            sources.append(source_dir / "two.py")
        for source in sources:
            source.write_text("print('hello')", encoding="utf-8")

        monkeypatch.setenv("BLACK_CACHE_DIR", str(env_cache_dir))
        target = source_dir if multiple_files else sources[0]
        with patch("concurrent.futures.ProcessPoolExecutor", new=ThreadPoolExecutor):
            invokeBlack([str(target), "--cache-dir", str(cli_cache_dir)])

        cli_cache_file = get_cache_file(DEFAULT_MODE, get_cache_dir(cli_cache_dir))
        env_cache_file = get_cache_file(DEFAULT_MODE, get_cache_dir())
        assert cli_cache_file.exists()
        assert any(cli_cache_file.parent.glob("Grammar*.pickle"))
        assert any(cli_cache_file.parent.glob("PatternGrammar*.pickle"))
        assert not env_cache_file.exists()

    def test_cache_dir_option_does_not_write_grammar_cache_to_env(
        self, tmp_path: Path
    ) -> None:
        env_cache_dir = tmp_path / "env-cache"
        cli_cache_dir = tmp_path / "cli-cache"
        env_version_dir = get_cache_dir(env_cache_dir)
        env_version_dir.mkdir(parents=True)
        source = tmp_path / "source.py"
        source.write_text("print('hello')", encoding="utf-8")
        env = os.environ.copy()
        env["BLACK_CACHE_DIR"] = str(env_cache_dir)

        subprocess.run(
            [
                sys.executable,
                "-m",
                "black",
                str(source),
                "--cache-dir",
                str(cli_cache_dir),
            ],
            env=env,
            check=True,
            capture_output=True,
        )

        assert not list(env_version_dir.glob("*Grammar*.pickle"))
        cli_version_dir = get_cache_dir(cli_cache_dir)
        assert any(cli_version_dir.glob("Grammar*.pickle"))
        assert any(cli_version_dir.glob("PatternGrammar*.pickle"))

    def test_cache_dir_option_with_no_cache_does_not_create_directory(
        self, tmp_path: Path
    ) -> None:
        cli_cache_dir = tmp_path / "cli-cache"
        source = tmp_path / "source.py"
        source.write_text("print('hello')", encoding="utf-8")

        invokeBlack([str(source), "--cache-dir", str(cli_cache_dir), "--no-cache"])

        assert not cli_cache_dir.exists()

    def test_relative_cache_dir_from_config_is_relative_to_config(
        self, tmp_path: Path
    ) -> None:
        project = tmp_path / "project"
        project.mkdir()
        source = project / "source.py"
        source.write_text("print('hello')", encoding="utf-8")
        config = project / "pyproject.toml"
        config.write_text(
            '[tool.black]\ncache-dir = ".black-cache"\n', encoding="utf-8"
        )

        with change_directory(tmp_path):
            result = BlackRunner().invoke(black.main, [str(source)])

        assert result.exit_code == 0
        project_cache_dir = get_cache_dir(project / ".black-cache")
        assert get_cache_file(DEFAULT_MODE, project_cache_dir).exists()
        assert not (tmp_path / ".black-cache").exists()

    def test_cache_dir_creation_error_disables_cache(self, tmp_path: Path) -> None:
        blocked_parent = tmp_path / "blocked-parent"
        blocked_parent.write_text("not a directory", encoding="utf-8")
        blocked_cache_dir = blocked_parent / "cache"
        source = tmp_path / "source.py"
        source.write_text("print('hello')", encoding="utf-8")

        with (
            patch.object(black.Cache, "read") as read_cache,
            patch.object(black.pygram, "initialize") as initialize_grammar,
        ):
            result = BlackRunner().invoke(
                black.main,
                [
                    "--verbose",
                    "--config",
                    str(THIS_DIR / "empty.toml"),
                    str(source),
                    "--cache-dir",
                    str(blocked_cache_dir),
                ],
                catch_exceptions=False,
            )

        assert result.exit_code == 0
        assert "Unable to use cache directory" in result.stderr
        assert "Disabling the cache" in result.stderr
        read_cache.assert_not_called()
        initialize_grammar.assert_not_called()

    def test_cache_file_length(self) -> None:
        cases = [
            DEFAULT_MODE,
            # all of the target versions
            Mode(target_versions=set(TargetVersion)),
            # all of the features
            Mode(enabled_features=set(Preview)),
            # all of the magics
            Mode(python_cell_magics={f"magic{i}" for i in range(500)}),
            # all of the things
            Mode(
                target_versions=set(TargetVersion),
                enabled_features=set(Preview),
                python_cell_magics={f"magic{i}" for i in range(500)},
            ),
        ]
        for case in cases:
            cache_file = get_cache_file(case, Path())
            # Some common file systems enforce a maximum path length
            # of 143 (issue #4174). We can't do anything if the directory
            # path is too long, but ensure the name of the cache file itself
            # doesn't get too crazy.
            assert len(cache_file.name) <= 96

    def test_cache_file_path_ignores_python_cell_magic_separators(self) -> None:
        mode = replace(DEFAULT_MODE, python_cell_magics={"../../../tmp/pwned"})
        with cache_dir() as workspace:
            cache_file = get_cache_file(mode, workspace)
            assert cache_file.parent == workspace
            assert "/" not in cache_file.name
            assert ".." not in cache_file.name
            assert "../../../tmp/pwned" not in mode.get_cache_key()

    def test_cache_broken_file(self) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            cache_file = get_cache_file(mode, workspace)
            cache_file.write_text("this is not a pickle", encoding="utf-8")
            assert black.Cache.read(mode, workspace).file_data == {}
            src = (workspace / "test.py").resolve()
            src.write_text("print('hello')", encoding="utf-8")
            invokeBlack([str(src)])
            cache = black.Cache.read(mode, workspace)
            assert not cache.is_changed(src)

    def test_cache_empty_file(self) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            cache_file = get_cache_file(mode, workspace)
            cache_file.touch()
            assert black.Cache.read(mode, workspace).file_data == {}

    def test_cache_unreadable_file_is_a_miss(self) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            cache_file = get_cache_file(mode, workspace)
            # A cache file that cannot be opened must be a cache miss, not a
            # formatting failure: the cache is only an optimization. On Windows
            # this happens when another Black process rewrites the file at the
            # same moment, and the open() then fails with a sharing violation.
            cache_file.mkdir()
            src = (workspace / "test.py").resolve()
            src.write_text("print('hello')", encoding="utf-8")
            assert black.Cache.read(mode, workspace).file_data == {}
            invokeBlack([str(src)])
            assert src.read_text(encoding="utf-8") == 'print("hello")\n'

    def test_cache_single_file_already_cached(self) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            src = (workspace / "test.py").resolve()
            src.write_text("print('hello')", encoding="utf-8")
            cache = black.Cache.read(mode, workspace)
            cache.write([src])
            invokeBlack([str(src)])
            assert src.read_text(encoding="utf-8") == "print('hello')"

    @event_loop()
    def test_cache_multiple_files(self) -> None:
        mode = DEFAULT_MODE
        with (
            cache_dir() as workspace,
            patch("concurrent.futures.ProcessPoolExecutor", new=ThreadPoolExecutor),
        ):
            one = (workspace / "one.py").resolve()
            one.write_text("print('hello')", encoding="utf-8")
            two = (workspace / "two.py").resolve()
            two.write_text("print('hello')", encoding="utf-8")
            cache = black.Cache.read(mode, workspace)
            cache.write([one])
            invokeBlack([str(workspace)])
            assert one.read_text(encoding="utf-8") == "print('hello')"
            assert two.read_text(encoding="utf-8") == 'print("hello")\n'
            cache = black.Cache.read(mode, workspace)
            assert not cache.is_changed(one)
            assert not cache.is_changed(two)

    @pytest.mark.incompatible_with_mypyc
    @pytest.mark.parametrize("color", [False, True], ids=["no-color", "with-color"])
    def test_no_cache_when_writeback_diff(self, color: bool) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            src = (workspace / "test.py").resolve()
            src.write_text("print('hello')", encoding="utf-8")
            with (
                patch.object(black.Cache, "read") as read_cache,
                patch.object(black.Cache, "write") as write_cache,
            ):
                cmd = [str(src), "--diff"]
                if color:
                    cmd.append("--color")
                invokeBlack(cmd)
                cache_file = get_cache_file(mode, workspace)
                assert cache_file.exists() is False
                read_cache.assert_called_once()
                write_cache.assert_not_called()

    @pytest.mark.parametrize("color", [False, True], ids=["no-color", "with-color"])
    def test_cache_written_when_writeback_diff_and_unmodified(
        self, color: bool
    ) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            src = (workspace / "test.py").resolve()
            src.write_text('print("hello")\n', encoding="utf-8")
            cmd = [str(src), "--diff"]
            if color:
                cmd.append("--color")
            invokeBlack(cmd)
            cache = black.Cache.read(mode, workspace)
            assert not cache.is_changed(src)

    @pytest.mark.parametrize("color", [False, True], ids=["no-color", "with-color"])
    def test_cache_used_when_writeback_diff_already_cached(self, color: bool) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            src = (workspace / "test.py").resolve()
            src.write_text("print('hello')", encoding="utf-8")
            cache = black.Cache.read(mode, workspace)
            cache.write([src])
            cmd = ["--config", str(THIS_DIR / "empty.toml"), str(src), "--diff"]
            if color:
                cmd.append("--color")
            result = BlackRunner().invoke(black.main, cmd)
            assert result.exit_code == 0
            assert "1 file would be left unchanged" in result.output
            assert "@@" not in result.output

    @pytest.mark.parametrize("color", [False, True], ids=["no-color", "with-color"])
    @event_loop()
    def test_cache_multiple_files_when_writeback_diff(self, color: bool) -> None:
        mode = DEFAULT_MODE
        with (
            cache_dir() as workspace,
            patch("concurrent.futures.ProcessPoolExecutor", new=ThreadPoolExecutor),
        ):
            one = (workspace / "one.py").resolve()
            one.write_text('print("hello")\n', encoding="utf-8")
            two = (workspace / "two.py").resolve()
            two.write_text("print('world')", encoding="utf-8")
            cache = black.Cache.read(mode, workspace)
            cache.write([one])
            cmd = ["--config", str(THIS_DIR / "empty.toml"), "--diff", str(workspace)]
            if color:
                cmd.append("--color")
            result = BlackRunner().invoke(black.main, cmd)
            assert result.exit_code == 0
            expected = "1 file would be reformatted, 1 file would be left unchanged."
            assert expected in result.output
            cache = black.Cache.read(mode, workspace)
            assert not cache.is_changed(one)
            assert cache.is_changed(two)

    @pytest.mark.parametrize("color", [False, True], ids=["no-color", "with-color"])
    @event_loop()
    def test_output_locking_when_writeback_diff(self, color: bool) -> None:
        with cache_dir() as workspace:
            for tag in range(0, 4):
                src = (workspace / f"test{tag}.py").resolve()
                src.write_text("print('hello')", encoding="utf-8")
            with patch(
                "black.concurrency.Manager", wraps=multiprocessing.Manager
            ) as mgr:
                cmd = ["--diff", str(workspace)]
                if color:
                    cmd.append("--color")
                invokeBlack(cmd, exit_code=0)
                # this isn't quite doing what we want, but if it _isn't_
                # called then we cannot be using the lock it provides
                mgr.assert_called()

    def test_no_cache_when_stdin(self) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            result = BlackRunner().invoke(
                black.main, ["-"], input=BytesIO(b"print('hello')")
            )
            assert not result.exit_code
            cache_file = get_cache_file(mode, workspace)
            assert not cache_file.exists()

    @pytest.mark.parametrize("check", [False, True], ids=["format", "check"])
    def test_no_cache_when_line_ranges(self, check: bool) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            src = (workspace / "test.py").resolve()
            # Only the first line is formatted.
            src.write_text("x = 1\ny  =  2\n", encoding="utf-8")
            args = [str(src), "--line-ranges=1-1"]
            if check:
                args.append("--check")
            invokeBlack(args)
            assert black.Cache.read(mode).is_changed(src)
            # A full check must still see the unformatted second line.
            invokeBlack([str(src), "--check"], exit_code=1)

    def test_no_cache_flag_prevents_writes(self) -> None:
        """--no-cache should neither read nor write the cache"""
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            src = (workspace / "test.py").resolve()
            src.write_text("print('hello')", encoding="utf-8")
            cache = black.Cache.read(mode, workspace)
            # Pre-populate cache so the file is considered cached
            cache.write([src])
            with (
                patch.object(black.Cache, "read") as read_cache,
                patch.object(black.Cache, "write") as write_cache,
            ):
                # Pass --no-cache; it should neither read nor write
                invokeBlack([str(src), "--no-cache"])
                read_cache.assert_not_called()
                write_cache.assert_not_called()

    def test_no_cache_with_multiple_files(self) -> None:
        """Formatting multiple files with --no-cache should not read or write cache
        and should format files normally."""
        mode = DEFAULT_MODE
        with (cache_dir() as workspace,):
            one = (workspace / "one.py").resolve()
            one.write_text("print('hello')", encoding="utf-8")
            two = (workspace / "two.py").resolve()
            two.write_text("print('hello')", encoding="utf-8")

            # Pre-populate cache for `one` so it would normally be skipped
            cache = black.Cache.read(mode, workspace)
            cache.write([one])

            with (
                patch.object(black.Cache, "read") as read_cache,
                patch.object(black.Cache, "write") as write_cache,
            ):
                # Run Black over the directory with --no-cache
                invokeBlack([str(workspace), "--no-cache"])

                # Cache should not be consulted or updated
                read_cache.assert_not_called()
                write_cache.assert_not_called()

            # Both files should have been formatted (double quotes + newline)
            assert one.read_text(encoding="utf-8") == 'print("hello")\n'
            assert two.read_text(encoding="utf-8") == 'print("hello")\n'

    def test_read_cache_no_cachefile(self) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            assert black.Cache.read(mode, workspace).file_data == {}

    def test_write_cache_read_cache(self) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            src = (workspace / "test.py").resolve()
            src.touch()
            write_cache = black.Cache.read(mode, workspace)
            write_cache.write([src])
            read_cache = black.Cache.read(mode, workspace)
            assert not read_cache.is_changed(src)

    @pytest.mark.incompatible_with_mypyc
    def test_filter_cached(self) -> None:
        with TemporaryDirectory() as workspace:
            path = Path(workspace)
            uncached = (path / "uncached").resolve()
            cached = (path / "cached").resolve()
            cached_but_changed = (path / "changed").resolve()
            uncached.touch()
            cached.touch()
            cached_but_changed.touch()
            cache = black.Cache.read(DEFAULT_MODE)

            orig_func = black.Cache.get_file_data

            def wrapped_func(path: Path) -> FileData:
                if path == cached:
                    return orig_func(path)
                if path == cached_but_changed:
                    return FileData(0.0, 0, "")
                raise AssertionError

            with patch.object(black.Cache, "get_file_data", side_effect=wrapped_func):
                cache.write([cached, cached_but_changed])
            todo, done = cache.filtered_cached({uncached, cached, cached_but_changed})
            assert todo == {uncached, cached_but_changed}
            assert done == {cached}

    def test_filter_cached_hash(self) -> None:
        with TemporaryDirectory() as workspace:
            path = Path(workspace)
            src = (path / "test.py").resolve()
            src.write_text("print('hello')", encoding="utf-8")
            st = src.stat()
            cache = black.Cache.read(DEFAULT_MODE)
            cache.write([src])
            cached_file_data = cache.file_data[str(src)]

            todo, done = cache.filtered_cached([src])
            assert todo == set()
            assert done == {src}
            assert cached_file_data.st_mtime == st.st_mtime

            # Modify st_mtime
            cached_file_data = cache.file_data[str(src)] = FileData(
                cached_file_data.st_mtime - 1,
                cached_file_data.st_size,
                cached_file_data.hash,
            )
            todo, done = cache.filtered_cached([src])
            assert todo == set()
            assert done == {src}
            assert cached_file_data.st_mtime < st.st_mtime
            assert cached_file_data.st_size == st.st_size
            assert cached_file_data.hash == black.Cache.hash_digest(src)

            # Modify contents
            src.write_text("print('hello world')", encoding="utf-8")
            new_st = src.stat()
            todo, done = cache.filtered_cached([src])
            assert todo == {src}
            assert done == set()
            assert cached_file_data.st_mtime < new_st.st_mtime
            assert cached_file_data.st_size != new_st.st_size
            assert cached_file_data.hash != black.Cache.hash_digest(src)

    def test_write_cache_creates_directory_if_needed(self) -> None:
        mode = DEFAULT_MODE
        with cache_dir(exists=False) as workspace:
            assert not workspace.exists()
            cache = black.Cache.read(mode, workspace)
            cache.write([])
            assert workspace.exists()

    @event_loop()
    def test_failed_formatting_does_not_get_cached(self) -> None:
        mode = DEFAULT_MODE
        with (
            cache_dir() as workspace,
            patch("concurrent.futures.ProcessPoolExecutor", new=ThreadPoolExecutor),
        ):
            failing = (workspace / "failing.py").resolve()
            failing.write_text("not actually python", encoding="utf-8")
            clean = (workspace / "clean.py").resolve()
            clean.write_text('print("hello")\n', encoding="utf-8")
            invokeBlack([str(workspace)], exit_code=123)
            cache = black.Cache.read(mode, workspace)
            assert cache.is_changed(failing)
            assert not cache.is_changed(clean)

    @pytest.mark.parametrize(
        "executor, workers",
        [("ProcessPoolExecutor", "2"), ("ThreadPoolExecutor", "1")],
        ids=["process-pool", "thread-pool"],
    )
    @pytest.mark.parametrize(
        "output", ["", "--check", "--diff"], ids=["format", "check", "diff"]
    )
    @event_loop()
    def test_interrupted_run_is_not_reported_as_success(
        self, output: str, executor: str, workers: str
    ) -> None:
        if sys.platform == "win32":
            pytest.skip("Signal handlers aren't supported on Windows")

        class InterruptingExecutor(Executor):
            def __init__(self, max_workers: int) -> None:
                self.submitted = 0

            def submit(
                self, fn: Callable[..., Any], /, *args: Any, **kwargs: Any
            ) -> Future[Any]:
                future: Future[Any] = Future()
                self.submitted += 1
                if self.submitted == 1:
                    future.set_result(fn(*args, **kwargs))
                else:
                    # Leave the file pending and interrupt Black like Ctrl+C would.
                    asyncio.get_running_loop().call_soon(
                        os.kill, os.getpid(), signal.SIGINT
                    )
                return future

        mode = DEFAULT_MODE
        with (
            cache_dir() as workspace,
            patch(f"black.concurrency.{executor}", new=InterruptingExecutor),
        ):
            clean = (workspace / "clean.py").resolve()
            clean.write_text('print("hello")\n', encoding="utf-8")
            pending = (workspace / "pending.py").resolve()
            pending.write_text("print('hello')\n", encoding="utf-8")
            args = ["--config", str(THIS_DIR / "empty.toml"), "--workers", workers]
            if output:
                args.append(output)
            result = BlackRunner().invoke(black.main, [*args, str(workspace)])
            assert result.exit_code == 1
            assert "Aborting..." in result.stderr
            assert "Aborted!" in result.stderr
            assert "All done!" not in result.stderr
            assert pending.read_text(encoding="utf-8") == "print('hello')\n"
            cache = black.Cache.read(mode, workspace)
            assert not cache.is_changed(clean)
            assert cache.is_changed(pending)

    def test_write_cache_write_fail(self) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            cache = black.Cache.read(mode, workspace)
            with patch.object(Path, "open") as mock:
                mock.side_effect = OSError
                cache.write([])

    def test_read_cache_line_lengths(self) -> None:
        mode = DEFAULT_MODE
        short_mode = replace(DEFAULT_MODE, line_length=1)
        with cache_dir() as workspace:
            path = (workspace / "file.py").resolve()
            path.touch()
            cache = black.Cache.read(mode, workspace)
            cache.write([path])
            one = black.Cache.read(mode, workspace)
            assert not one.is_changed(path)
            two = black.Cache.read(short_mode, workspace)
            assert two.is_changed(path)

    def test_cache_key(self) -> None:
        # Test that all members of the mode enum affect the cache key.
        for field in fields(Mode):
            values: list[Any]
            if field.name == "target_versions":
                values = [
                    {TargetVersion.PY312},
                    {TargetVersion.PY313},
                ]
            elif field.name == "python_cell_magics":
                values = [{"magic1"}, {"magic2"}]
            elif field.name == "enabled_features":
                # If you are looking to remove one of these features, just
                # replace it with any other feature.
                values = [
                    {Preview.wrap_comprehension_in},
                    {Preview.string_processing},
                ]
            elif field.type is bool:
                values = [True, False]
            elif field.type is int:
                values = [1, 2]
            else:
                raise AssertionError(
                    f"Unhandled field type: {field.type} for field {field.name}"
                )
            modes = [replace(DEFAULT_MODE, **{field.name: value}) for value in values]
            keys = [mode.get_cache_key() for mode in modes]
            assert len(set(keys)) == len(modes)


def symlink_or_skip(link: Path, target: Path | str) -> None:
    """Create a symlink, or skip the test where the platform forbids one.

    Windows refuses symlink creation unless the process is elevated or
    Developer Mode is enabled, so these tests cannot run for an ordinary
    Windows contributor. Same treatment as test_broken_symlink, which has
    guarded this since GH #287.
    """
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError) as e:
        pytest.skip(f"Can't create symlinks: {e}")


def assert_collected_sources(
    src: Sequence[str | Path],
    expected: Sequence[str | Path],
    *,
    root: Path | None = None,
    exclude: str | None = None,
    include: str | None = None,
    extend_exclude: str | None = None,
    force_exclude: str | None = None,
    stdin_filename: str | None = None,
) -> None:
    gs_src = tuple(str(Path(s)) for s in src)
    gs_expected = [Path(s) for s in expected]
    gs_exclude = None if exclude is None else compile_pattern(exclude)
    gs_include = DEFAULT_INCLUDE if include is None else compile_pattern(include)
    gs_extend_exclude = (
        None if extend_exclude is None else compile_pattern(extend_exclude)
    )
    gs_force_exclude = None if force_exclude is None else compile_pattern(force_exclude)
    collected = black.get_sources(
        root=root or THIS_DIR,
        src=gs_src,
        quiet=False,
        verbose=False,
        include=gs_include,
        exclude=gs_exclude,
        extend_exclude=gs_extend_exclude,
        force_exclude=gs_force_exclude,
        report=black.Report(),
        stdin_filename=stdin_filename,
    )
    assert sorted(collected) == sorted(gs_expected)


class TestFileCollection:
    def test_include_exclude(self) -> None:
        path = THIS_DIR / "data" / "include_exclude_tests"
        src = [path]
        expected = [
            Path(path / "b/dont_exclude/a.py"),
            Path(path / "b/dont_exclude/a.pyi"),
        ]
        assert_collected_sources(
            src,
            expected,
            include=r"\.pyi?$",
            exclude=r"/exclude/|/\.definitely_exclude/",
        )

    def test_gitignore_used_as_default(self) -> None:
        base = Path(DATA_DIR / "include_exclude_tests")
        expected = [
            base / "b/.definitely_exclude/a.py",
            base / "b/.definitely_exclude/a.pyi",
        ]
        src = [base / "b/"]
        assert_collected_sources(src, expected, root=base, extend_exclude=r"/exclude/")

    def test_gitignore_used_on_multiple_sources(self) -> None:
        root = Path(DATA_DIR / "gitignore_used_on_multiple_sources")
        expected = [
            root / "dir1" / "b.py",
            root / "dir2" / "b.py",
        ]
        src = [root / "dir1", root / "dir2"]
        assert_collected_sources(src, expected, root=root)

    @patch("black.find_project_root", lambda *args: (THIS_DIR.resolve(), None))
    def test_exclude_for_issue_1572(self) -> None:
        # Exclude shouldn't touch files that were explicitly given to Black through the
        # CLI. Exclude is supposed to only apply to the recursive discovery of files.
        # https://github.com/psf/black/issues/1572
        path = DATA_DIR / "include_exclude_tests"
        src = [path / "b/exclude/a.py"]
        expected = [path / "b/exclude/a.py"]
        assert_collected_sources(src, expected, include="", exclude=r"/exclude/|a\.py")

    def test_gitignore_exclude(self) -> None:
        path = THIS_DIR / "data" / "include_exclude_tests"
        include = re.compile(r"\.pyi?$")
        exclude = re.compile(r"")
        report = black.Report()
        gitignore = GitIgnoreSpec.from_lines(
            ["exclude/", ".definitely_exclude", "!exclude/still_exclude/"]
        )
        sources: list[Path] = []
        expected = [
            Path(path / "b/dont_exclude/a.py"),
            Path(path / "b/dont_exclude/a.pyi"),
        ]
        this_abs = THIS_DIR.resolve()
        sources.extend(
            black.gen_python_files(
                path.iterdir(),
                this_abs,
                include,
                exclude,
                None,
                None,
                report,
                {path: gitignore},
                verbose=False,
                quiet=False,
            )
        )
        assert sorted(expected) == sorted(sources)

    def test_gitignore_reinclude(self) -> None:
        path = THIS_DIR / "data" / "include_exclude_tests"
        include = re.compile(r"\.pyi?$")
        exclude = re.compile(r"")
        report = black.Report()
        gitignore = GitIgnoreSpec.from_lines(
            ["*/exclude/*", ".definitely_exclude", "!*/exclude/still_exclude/"]
        )
        sources: list[Path] = []
        expected = [
            Path(path / "b/dont_exclude/a.py"),
            Path(path / "b/dont_exclude/a.pyi"),
            Path(path / "b/exclude/still_exclude/a.py"),
            Path(path / "b/exclude/still_exclude/a.pyi"),
        ]
        this_abs = THIS_DIR.resolve()
        sources.extend(
            black.gen_python_files(
                path.iterdir(),
                this_abs,
                include,
                exclude,
                None,
                None,
                report,
                {path: gitignore},
                verbose=False,
                quiet=False,
            )
        )
        assert sorted(expected) == sorted(sources)

    def test_gitignore_reinclude_root(self) -> None:
        path = THIS_DIR / "data" / "include_exclude_tests" / "b"
        include = re.compile(r"\.pyi?$")
        exclude = re.compile(r"")
        report = black.Report()
        gitignore = GitIgnoreSpec.from_lines(
            ["exclude/*", ".definitely_exclude", "!exclude/still_exclude/"]
        )
        sources: list[Path] = []
        expected = [
            Path(path / "dont_exclude/a.py"),
            Path(path / "dont_exclude/a.pyi"),
            Path(path / "exclude/still_exclude/a.py"),
            Path(path / "exclude/still_exclude/a.pyi"),
        ]
        this_abs = THIS_DIR.resolve()
        sources.extend(
            black.gen_python_files(
                path.iterdir(),
                this_abs,
                include,
                exclude,
                None,
                None,
                report,
                {path: gitignore},
                verbose=False,
                quiet=False,
            )
        )
        assert sorted(expected) == sorted(sources)

    def test_nested_gitignore(self) -> None:
        path = Path(THIS_DIR / "data" / "nested_gitignore_tests")
        include = re.compile(r"\.pyi?$")
        exclude = re.compile(r"")
        root_gitignore = black.files.get_gitignore(path)
        report = black.Report()
        expected: list[Path] = [
            Path(path / "x.py"),
            Path(path / "root/b.py"),
            Path(path / "root/c.py"),
            Path(path / "root/child/c.py"),
        ]
        this_abs = THIS_DIR.resolve()
        sources = list(
            black.gen_python_files(
                path.iterdir(),
                this_abs,
                include,
                exclude,
                None,
                None,
                report,
                {path: root_gitignore},
                verbose=False,
                quiet=False,
            )
        )
        assert sorted(expected) == sorted(sources)

    def test_nested_gitignore_directly_in_source_directory(self) -> None:
        # https://github.com/psf/black/issues/2598
        path = Path(DATA_DIR / "nested_gitignore_tests")
        src = Path(path / "root" / "child")
        expected = [src / "a.py", src / "c.py"]
        assert_collected_sources([src], expected)

    def test_invalid_gitignore(self) -> None:
        path = THIS_DIR / "data" / "invalid_gitignore_tests"
        empty_config = path / "pyproject.toml"
        result = BlackRunner().invoke(
            black.main, ["--verbose", "--config", str(empty_config), str(path)]
        )
        assert result.exit_code == 1
        assert result.stderr_bytes is not None

        gitignore = path / ".gitignore"
        assert re.search(
            f"Could not parse {gitignore}".replace("\\", "\\\\"),
            result.stderr_bytes.decode(),
            re.IGNORECASE if isinstance(gitignore, WindowsPath) else 0,
        )

    def test_invalid_nested_gitignore(self) -> None:
        path = THIS_DIR / "data" / "invalid_nested_gitignore_tests"
        empty_config = path / "pyproject.toml"
        result = BlackRunner().invoke(
            black.main, ["--verbose", "--config", str(empty_config), str(path)]
        )
        assert result.exit_code == 1
        assert result.stderr_bytes is not None

        gitignore = path / "a" / ".gitignore"
        assert re.search(
            f"Could not parse {gitignore}".replace("\\", "\\\\"),
            result.stderr_bytes.decode(),
            re.IGNORECASE if isinstance(gitignore, WindowsPath) else 0,
        )

    def test_gitignore_that_ignores_subfolders(self) -> None:
        # If gitignore with */* is in root
        root = Path(DATA_DIR / "ignore_subfolders_gitignore_tests" / "subdir")
        expected = [root / "b.py"]
        assert_collected_sources([root], expected, root=root)

        # If .gitignore with */* is nested
        root = Path(DATA_DIR / "ignore_subfolders_gitignore_tests")
        expected = [
            root / "a.py",
            root / "subdir" / "b.py",
        ]
        assert_collected_sources([root], expected, root=root)

        # If command is executed from outer dir
        root = Path(DATA_DIR / "ignore_subfolders_gitignore_tests")
        target = root / "subdir"
        expected = [target / "b.py"]
        assert_collected_sources([target], expected, root=root)

    def test_gitignore_that_ignores_directory(self) -> None:
        # If gitignore with a directory is in root
        root = Path(DATA_DIR, "ignore_directory_gitignore_tests")
        expected = [root / "z.py"]
        assert_collected_sources([root], expected, root=root)

    def test_gitignore_with_utf8_bom(self) -> None:
        # Git skips a UTF-8 byte order mark at the start of a .gitignore, so the first
        # pattern still applies. Some Windows tools save files with one.
        with TemporaryDirectory() as tempdir:
            root = Path(tempdir).resolve()
            (root / ".gitignore").write_bytes("ignored/\n".encode("utf-8-sig"))
            (root / "ignored").mkdir()
            (root / "ignored" / "a.py").write_text("a = 1\n", encoding="utf-8")
            (root / "kept.py").write_text("b = 2\n", encoding="utf-8")
            nested = root / "nested"
            nested.mkdir()
            (nested / ".gitignore").write_bytes("skip.py\n".encode("utf-8-sig"))
            (nested / "skip.py").write_text("c = 3\n", encoding="utf-8")
            (nested / "kept.py").write_text("d = 4\n", encoding="utf-8")

            expected = [root / "kept.py", nested / "kept.py"]
            assert_collected_sources([root], expected, root=root)

    def test_empty_include(self) -> None:
        path = DATA_DIR / "include_exclude_tests"
        src = [path]
        expected = [
            Path(path / "b/exclude/a.pie"),
            Path(path / "b/exclude/a.py"),
            Path(path / "b/exclude/a.pyi"),
            Path(path / "b/exclude/still_exclude/a.pie"),
            Path(path / "b/exclude/still_exclude/a.py"),
            Path(path / "b/exclude/still_exclude/a.pyi"),
            Path(path / "b/dont_exclude/a.pie"),
            Path(path / "b/dont_exclude/a.py"),
            Path(path / "b/dont_exclude/a.pyi"),
            Path(path / "b/.definitely_exclude/a.pie"),
            Path(path / "b/.definitely_exclude/a.py"),
            Path(path / "b/.definitely_exclude/a.pyi"),
            Path(path / ".gitignore"),
            Path(path / "pyproject.toml"),
        ]
        # Setting exclude explicitly to an empty string to block .gitignore usage.
        assert_collected_sources(src, expected, include="", exclude="")

    def test_include_absolute_path(self) -> None:
        path = DATA_DIR / "include_exclude_tests"
        src = [path]
        expected = [
            Path(path / "b/dont_exclude/a.pie"),
        ]
        assert_collected_sources(
            src, expected, root=path, include=r"^/b/dont_exclude/a\.pie$", exclude=""
        )

    def test_exclude_absolute_path(self) -> None:
        path = DATA_DIR / "include_exclude_tests"
        src = [path]
        expected = [
            Path(path / "b/dont_exclude/a.py"),
            Path(path / "b/exclude/still_exclude/a.py"),
            Path(path / "b/.definitely_exclude/a.py"),
        ]
        assert_collected_sources(
            src, expected, root=path, include=r"\.py$", exclude=r"^/b/exclude/a\.py$"
        )

    def test_extend_exclude(self) -> None:
        path = DATA_DIR / "include_exclude_tests"
        src = [path]
        expected = [
            Path(path / "b/exclude/a.py"),
            Path(path / "b/exclude/still_exclude/a.py"),
            Path(path / "b/dont_exclude/a.py"),
        ]
        assert_collected_sources(
            src, expected, exclude=r"\.pyi$", extend_exclude=r"\.definitely_exclude"
        )

    @pytest.mark.incompatible_with_mypyc
    def test_symlinks(self) -> None:
        root = THIS_DIR.resolve()
        include = re.compile(black.DEFAULT_INCLUDES)
        exclude = re.compile(black.DEFAULT_EXCLUDES)
        report = black.Report()
        gitignore = GitIgnoreSpec.from_lines([])

        regular = MagicMock()
        regular.relative_to.return_value = Path("regular.py")
        regular.resolve.return_value = root / "regular.py"
        regular.is_dir.return_value = False
        regular.is_file.return_value = True

        outside_root_symlink = MagicMock()
        outside_root_symlink.relative_to.return_value = Path("symlink.py")
        outside_root_symlink.resolve.return_value = Path("/nowhere")
        outside_root_symlink.is_dir.return_value = False
        outside_root_symlink.is_file.return_value = True

        ignored_symlink = MagicMock()
        ignored_symlink.relative_to.return_value = Path(".mypy_cache") / "symlink.py"
        ignored_symlink.is_dir.return_value = False
        ignored_symlink.is_file.return_value = True

        # A symlink that has an excluded name, but points to an included name
        symlink_excluded_name = MagicMock()
        symlink_excluded_name.relative_to.return_value = Path("excluded_name")
        symlink_excluded_name.resolve.return_value = root / "included_name.py"
        symlink_excluded_name.is_dir.return_value = False
        symlink_excluded_name.is_file.return_value = True

        # A symlink that has an included name, but points to an excluded name
        symlink_included_name = MagicMock()
        symlink_included_name.relative_to.return_value = Path("included_name.py")
        symlink_included_name.resolve.return_value = root / "excluded_name"
        symlink_included_name.is_dir.return_value = False
        symlink_included_name.is_file.return_value = True

        path = MagicMock()
        path.iterdir.return_value = [
            regular,
            outside_root_symlink,
            ignored_symlink,
            symlink_excluded_name,
            symlink_included_name,
        ]

        files = list(
            black.gen_python_files(
                path.iterdir(),
                root,
                include,
                exclude,
                None,
                None,
                report,
                {path: gitignore},
                verbose=False,
                quiet=False,
            )
        )
        assert files == [regular, symlink_included_name]

        path.iterdir.assert_called_once()
        outside_root_symlink.resolve.assert_called_once()
        ignored_symlink.resolve.assert_not_called()

    def test_get_sources_symlink_and_force_exclude(self) -> None:
        with TemporaryDirectory() as tempdir:
            tmp = Path(tempdir).resolve()
            actual = tmp / "actual"
            actual.mkdir()
            symlink = tmp / "symlink"
            symlink_or_skip(symlink, actual)

            actual_proj = actual / "project"
            actual_proj.mkdir()
            (actual_proj / "module.py").write_text("print('hello')", encoding="utf-8")

            symlink_proj = symlink / "project"

            with change_directory(symlink_proj):
                assert_collected_sources(
                    src=["module.py"],
                    root=symlink_proj.resolve(),
                    expected=["module.py"],
                )

                absolute_module = symlink_proj / "module.py"
                assert_collected_sources(
                    src=[absolute_module],
                    root=symlink_proj.resolve(),
                    expected=[absolute_module],
                )

                # a few tricky tests for force_exclude
                flat_symlink = symlink_proj / "symlink_module.py"
                symlink_or_skip(flat_symlink, actual_proj / "module.py")
                assert_collected_sources(
                    src=[flat_symlink],
                    root=symlink_proj.resolve(),
                    force_exclude=r"/symlink_module.py",
                    expected=[],
                )

                target = actual_proj / "target"
                target.mkdir()
                (target / "another.py").write_text("print('hello')", encoding="utf-8")
                symlink_or_skip(symlink_proj / "nested", target)

                assert_collected_sources(
                    src=[symlink_proj / "nested" / "another.py"],
                    root=symlink_proj.resolve(),
                    force_exclude=r"nested",
                    expected=[],
                )
                assert_collected_sources(
                    src=[symlink_proj / "nested" / "another.py"],
                    root=symlink_proj.resolve(),
                    force_exclude=r"target",
                    expected=[symlink_proj / "nested" / "another.py"],
                )

    def test_get_sources_force_exclude_with_parent_dir_path(self) -> None:
        with TemporaryDirectory() as tempdir:
            root = Path(tempdir).resolve()
            (root / "pyproject.toml").write_text("[tool.black]", encoding="utf-8")
            (root / "src").mkdir()
            (root / "generated").mkdir()
            (root / "generated" / "gen.py").write_text("x = 1", encoding="utf-8")
            (root / "other").mkdir()
            (root / "other" / "ok.py").write_text("x = 1", encoding="utf-8")

            srcs: list[str | Path] = [
                "../generated/gen.py",
                root / "src" / ".." / "generated" / "gen.py",
            ]
            with change_directory(root / "src"):
                for src in srcs:
                    assert_collected_sources(
                        src=[src],
                        root=root,
                        force_exclude=r"^/generated/",
                        expected=[],
                    )
                assert_collected_sources(
                    src=["-"],
                    root=root,
                    force_exclude=r"^/generated/",
                    stdin_filename="../generated/gen.py",
                    expected=[],
                )
                assert_collected_sources(
                    src=["../other/ok.py"],
                    root=root,
                    force_exclude=r"^/generated/",
                    expected=["../other/ok.py"],
                )

    def test_get_sources_parent_dir_path_through_symlink(self) -> None:
        # link/../../a/x/mod.py is root/a/x/mod.py on disk, but collapsing the
        # ".." without following the symlink would leave the root.
        with TemporaryDirectory() as tempdir:
            root = Path(tempdir).resolve() / "root"
            (root / "a" / "b").mkdir(parents=True)
            (root / "a" / "x").mkdir()
            (root / "a" / "x" / "mod.py").write_text("x = 1", encoding="utf-8")
            (root / "pyproject.toml").write_text("[tool.black]", encoding="utf-8")
            symlink_or_skip(root / "link", root / "a" / "b")

            # Windows removes ".." before following symlinks, so there the path
            # points outside the root to a file that doesn't exist.
            src = "link/../../a/x/mod.py"
            expected = [] if sys.platform == "win32" else [src]
            with change_directory(root):
                assert_collected_sources(
                    src=[src],
                    root=root,
                    force_exclude=r"^/generated/",
                    expected=expected,
                )

    def test_get_sources_with_stdin_symlink_outside_root(
        self,
    ) -> None:
        with TemporaryDirectory() as tempdir:
            tmp = Path(tempdir).resolve()

            root = tmp / "root"
            root.mkdir()
            (root / "pyproject.toml").write_text("[tool.black]", encoding="utf-8")

            target = tmp / "outside_root" / "a.py"
            target.parent.mkdir()
            target.write_text("print('hello')", encoding="utf-8")
            symlink_or_skip(root / "a.py", target)

            stdin_filename = str(root / "a.py")
            assert_collected_sources(
                root=root,
                src=["-"],
                expected=[],
                stdin_filename=stdin_filename,
            )

    def test_get_sources_with_stdin(self) -> None:
        src = ["-"]
        expected = ["-"]
        assert_collected_sources(
            src,
            root=THIS_DIR.resolve(),
            expected=expected,
            include="",
            exclude=r"/exclude/|a\.py",
        )

    def test_get_sources_with_stdin_filename(self) -> None:
        src = ["-"]
        stdin_filename = str(THIS_DIR / "data/collections.py")
        expected = [f"__BLACK_STDIN_FILENAME__{stdin_filename}"]
        assert_collected_sources(
            src,
            root=THIS_DIR.resolve(),
            expected=expected,
            exclude=r"/exclude/a\.py",
            stdin_filename=stdin_filename,
        )

    def test_get_sources_with_stdin_filename_and_exclude(self) -> None:
        # Exclude shouldn't exclude stdin_filename since it is mimicking the
        # file being passed directly. This is the same as
        # test_exclude_for_issue_1572
        path = DATA_DIR / "include_exclude_tests"
        src = ["-"]
        stdin_filename = str(path / "b/exclude/a.py")
        expected = [f"__BLACK_STDIN_FILENAME__{stdin_filename}"]
        assert_collected_sources(
            src,
            root=THIS_DIR.resolve(),
            expected=expected,
            exclude=r"/exclude/|a\.py",
            stdin_filename=stdin_filename,
        )

    def test_get_sources_with_stdin_filename_and_extend_exclude(self) -> None:
        # Extend exclude shouldn't exclude stdin_filename since it is mimicking the
        # file being passed directly. This is the same as
        # test_exclude_for_issue_1572
        src = ["-"]
        path = THIS_DIR / "data" / "include_exclude_tests"
        stdin_filename = str(path / "b/exclude/a.py")
        expected = [f"__BLACK_STDIN_FILENAME__{stdin_filename}"]
        assert_collected_sources(
            src,
            root=THIS_DIR.resolve(),
            expected=expected,
            extend_exclude=r"/exclude/|a\.py",
            stdin_filename=stdin_filename,
        )

    def test_get_sources_with_stdin_filename_and_force_exclude(self) -> None:
        # Force exclude should exclude the file when passing it through
        # stdin_filename
        path = THIS_DIR / "data" / "include_exclude_tests"
        stdin_filename = str(path / "b/exclude/a.py")
        assert_collected_sources(
            src=["-"],
            root=THIS_DIR.resolve(),
            expected=[],
            force_exclude=r"/exclude/|a\.py",
            stdin_filename=stdin_filename,
        )

    def test_get_sources_with_stdin_filename_and_force_exclude_and_symlink(
        self,
    ) -> None:
        # Force exclude should exclude a symlink based on the symlink, not its target
        with TemporaryDirectory() as tempdir:
            tmp = Path(tempdir).resolve()
            (tmp / "exclude").mkdir()
            (tmp / "exclude" / "a.py").write_text("print('hello')", encoding="utf-8")
            symlink_or_skip(tmp / "symlink.py", tmp / "exclude" / "a.py")

            stdin_filename = str(tmp / "symlink.py")
            expected = [f"__BLACK_STDIN_FILENAME__{stdin_filename}"]
            with change_directory(tmp):
                assert_collected_sources(
                    src=["-"],
                    root=tmp,
                    expected=expected,
                    force_exclude=r"exclude/a\.py",
                    stdin_filename=stdin_filename,
                )


class TestDeFactoAPI:
    """Test that certain symbols that are commonly used externally keep working.

    We don't (yet) formally expose an API (see issue #779), but we should endeavor to
    keep certain functions that external users commonly rely on working.

    """

    def test_format_str(self) -> None:
        # format_str and Mode should keep working
        assert (
            black.format_str("print('hello')", mode=black.Mode()) == 'print("hello")\n'
        )

        # you can pass line length
        assert (
            black.format_str("print('hello')", mode=black.Mode(line_length=42))
            == 'print("hello")\n'
        )

        # invalid input raises InvalidInput
        with pytest.raises(black.InvalidInput):
            black.format_str("syntax error", mode=black.Mode())

    def test_format_file_contents(self) -> None:
        # You probably should be using format_str() instead, but let's keep
        # this one around since people do use it
        assert (
            black.format_file_contents("x=1", fast=True, mode=black.Mode()) == "x = 1\n"
        )

        with pytest.raises(black.NothingChanged):
            black.format_file_contents("x = 1\n", fast=True, mode=black.Mode())

    def test_subscript_chain_long_line_performance(self) -> None:
        # Issue #5270: consecutive subscript trailers should not trigger quadratic
        # RHS omit search. Without pruning unreachable omits, right_hand_split is
        # called quadratically (>2500 times for n=100). With prefix pruning, calls
        # remain linearly bounded (O(n)).
        n = 100
        code = "x = a" + "".join(f"[{i}]" for i in range(n))
        with patch(
            "black.linegen.right_hand_split", wraps=black.linegen.right_hand_split
        ) as mock_rhs:
            black.format_str(code, mode=black.Mode())
        assert mock_rhs.call_count < 2 * n


class TestASTSafety(BlackBaseTestCase):
    def check_ast_equivalence(
        self, source: str, dest: str, *, should_fail: bool = False
    ) -> None:
        # If we get a failure, make sure it's not because the code itself
        # is invalid, since that will also cause assert_equivalent() to throw
        # ASTSafetyError.
        source = textwrap.dedent(source)
        dest = textwrap.dedent(dest)
        black.parse_ast(source)
        black.parse_ast(dest)
        if should_fail:
            with self.assertRaises(ASTSafetyError):
                black.assert_equivalent(source, dest)
        else:
            black.assert_equivalent(source, dest)

    def test_assert_equivalent_basic(self) -> None:
        self.check_ast_equivalence("{}", "None", should_fail=True)
        self.check_ast_equivalence("1+2", "1    +   2")
        self.check_ast_equivalence("hi # comment", "hi")

    def test_assert_equivalent_del(self) -> None:
        self.check_ast_equivalence("del (a, b)", "del a, b")

    def test_assert_equivalent_strings(self) -> None:
        self.check_ast_equivalence('x = "x"', 'x = " x "', should_fail=True)
        self.check_ast_equivalence(
            '''
            """docstring  """
            ''',
            '''
            """docstring"""
            ''',
        )
        self.check_ast_equivalence(
            '''
            """docstring  """
            ''',
            '''
            """ddocstring"""
            ''',
            should_fail=True,
        )
        self.check_ast_equivalence(
            '''
            class A:
                """

                docstring


                """
            ''',
            '''
            class A:
                """docstring"""
            ''',
        )
        self.check_ast_equivalence(
            """
            def f():
                " docstring  "
            """,
            '''
            def f():
                """docstring"""
            ''',
        )
        self.check_ast_equivalence(
            """
            async def f():
                "   docstring  "
            """,
            '''
            async def f():
                """docstring"""
            ''',
        )
        self.check_ast_equivalence(
            """
            if __name__ == "__main__":
                "  docstring-like  "
            """,
            '''
            if __name__ == "__main__":
                """docstring-like"""
            ''',
        )
        self.check_ast_equivalence(r'def f(): r" \n "', r'def f(): "\\n"')
        self.check_ast_equivalence('try: pass\nexcept: " x "', 'try: pass\nexcept: "x"')

        self.check_ast_equivalence(
            'def foo(): return " x "', 'def foo(): return "x"', should_fail=True
        )

    def test_assert_equivalent_fstring(self) -> None:
        major, minor = sys.version_info[:2]
        if major < 3 or (major == 3 and minor < 12):
            pytest.skip("relies on 3.12+ syntax")
        # https://github.com/psf/black/issues/4268
        self.check_ast_equivalence(
            """print(f"{"|".join([a,b,c])}")""",
            """print(f"{" | ".join([a,b,c])}")""",
            should_fail=True,
        )
        self.check_ast_equivalence(
            """print(f"{"|".join(['a','b','c'])}")""",
            """print(f"{" | ".join(['a','b','c'])}")""",
            should_fail=True,
        )

    def test_equivalency_ast_parse_failure_includes_error(self) -> None:
        with pytest.raises(SourceASTParseError) as err:
            black.assert_equivalent("a«»a  = 1", "a«»a  = 1")

        err.match("--safe")
        # Unfortunately the SyntaxError message has changed in newer versions so we
        # can't match it directly.
        err.match("invalid character")
        err.match(r"\(<unknown>, line 1\)")

    def test_target_version_exceeds_runtime_warning(self) -> None:
        max_target = max(TargetVersion, key=lambda tv: tv.value)
        if sys.version_info[1] >= max_target.value:
            pytest.skip("no target version higher than runtime available")
        target_name = f"py3{sys.version_info[1] + 1}"
        code = "x = 1\n"
        args = ["--target-version", target_name, "--code", code]
        result = BlackRunner().invoke(black.main, args)
        stderr = result.stderr_bytes.decode() if result.stderr_bytes else ""
        assert "Warning:" in stderr

    def test_target_version_exceeds_runtime_no_warning_with_fast(self) -> None:
        max_target = max(TargetVersion, key=lambda tv: tv.value)
        if sys.version_info[1] >= max_target.value:
            pytest.skip("no target version higher than runtime available")
        target_name = f"py3{sys.version_info[1] + 1}"
        code = "x = 1\n"
        args = ["--fast", "--target-version", target_name, "--code", code]
        result = BlackRunner().invoke(black.main, args)
        stderr = result.stderr_bytes.decode() if result.stderr_bytes else ""
        assert "Warning:" not in stderr

    def test_target_version_at_runtime_no_warning(self) -> None:
        current_minor = sys.version_info[1]
        target_name = f"py3{current_minor}"
        code = "x = 1\n"
        args = ["--target-version", target_name, "--code", code]
        result = BlackRunner().invoke(black.main, args)
        stderr = result.stderr_bytes.decode() if result.stderr_bytes else ""
        assert "Warning:" not in stderr

    def test_mixed_target_versions_with_runtime_no_warning(self) -> None:
        """Regression test for #5164: no spurious warning when target includes
        the runtime version alongside higher versions."""
        current_minor = sys.version_info[1]
        higher_target = f"py3{current_minor + 1}"
        runtime_target = f"py3{current_minor}"
        code = "x = 1\n"
        args = [
            "--target-version",
            runtime_target,
            "--target-version",
            higher_target,
            "--code",
            code,
        ]
        result = BlackRunner().invoke(black.main, args)
        stderr = result.stderr_bytes.decode() if result.stderr_bytes else ""
        assert "Warning:" not in stderr

    @pytest.mark.incompatible_with_mypyc
    def test_target_version_exceeds_runtime_clear_error_message(self) -> None:
        max_target = max(TargetVersion, key=lambda tv: tv.value)
        if sys.version_info[1] >= max_target.value:
            pytest.skip("no target version higher than runtime available")
        future_target = TargetVersion[f"PY3{sys.version_info[1] + 1}"]
        mode = Mode(target_versions={future_target})
        with patch.object(
            black,
            "assert_equivalent",
            side_effect=ASTSafetyError("mocked parse failure"),
        ):
            with pytest.raises(ASTSafetyError) as exc_info:
                black.check_stability_and_equivalence("x = 1\n", "x = 1\n", mode=mode)
            assert "INTERNAL ERROR" not in str(exc_info.value)


try:
    with open(black.__file__, encoding="utf-8") as _bf:
        black_source_lines = _bf.readlines()
except UnicodeDecodeError:
    if not black.COMPILED:
        raise


def tracefunc(
    frame: types.FrameType, event: str, arg: Any
) -> Callable[[types.FrameType, str, Any], Any]:
    """Show function calls `from black/__init__.py` as they happen.

    Register this with `sys.settrace()` in a test you're debugging.
    """
    if event != "call":
        return tracefunc

    stack = len(inspect.stack()) - 19
    stack *= 2
    filename = frame.f_code.co_filename
    lineno = frame.f_lineno
    func_sig_lineno = lineno - 1
    funcname = black_source_lines[func_sig_lineno].strip()
    while funcname.startswith("@"):
        func_sig_lineno += 1
        funcname = black_source_lines[func_sig_lineno].strip()
    if "black/__init__.py" in filename:
        print(f"{' ' * stack}{lineno}:{funcname}")
    return tracefunc


def test_supports_feature_requires_target_version() -> None:
    from black.mode import Feature, supports_feature

    with pytest.raises(ValueError, match="At least one target Python version"):
        supports_feature(set(), Feature.TRAILING_COMMA_IN_CALL)


def test_cache_stat_error_is_a_miss(tmp_path: Path) -> None:
    """An OSError when checking the cache file (e.g. file name too long,
    see #4172 and #4174) must be a cache miss, not a formatting failure."""
    from unittest.mock import patch

    cache_file = get_cache_file(DEFAULT_MODE, tmp_path)
    with patch.object(type(cache_file), "exists", side_effect=OSError("too long")):
        cache = black.Cache.read(DEFAULT_MODE, tmp_path)
    assert cache.file_data == {}


def test_find_project_root_hg_directory(tmp_path: Path) -> None:
    """A .hg directory marks the project root, like .git (files.py 99-101)."""
    repo = tmp_path / "repo"
    src = repo / "src"
    src.mkdir(parents=True)
    (repo / ".hg").mkdir()
    src_file = src / "foo.py"
    src_file.touch()
    assert black.find_project_root((src_file,)) == (repo.resolve(), ".hg directory")


def test_symlink_outside_root_is_reported(tmp_path: Path) -> None:
    """A symlink outside the root is ignored and reported (files.py 300-305)."""
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside.py"
    outside.write_text("x = 1\n", encoding="utf-8")
    link = root / "link.py"
    symlink_or_skip(link, outside)
    report = MagicMock()
    assert black.files.resolves_outside_root_or_cannot_stat(link, root, report) is True
    report.path_ignored.assert_called_once_with(
        link, f"is a symbolic link that points outside {root}"
    )
    assert black.files.resolves_outside_root_or_cannot_stat(link, root) is True


def test_unresolvable_path_is_reported(tmp_path: Path) -> None:
    """A path that cannot be resolved is ignored as unreadable (files.py 292-297)."""
    report = MagicMock()
    with patch.object(Path, "resolve", side_effect=OSError("cannot stat")):
        assert (
            black.files.resolves_outside_root_or_cannot_stat(
                tmp_path / "f.py", tmp_path, report
            )
            is True
        )
    reason = report.path_ignored.call_args[0][1]
    assert reason.startswith("cannot be read because")
    with patch.object(Path, "resolve", side_effect=OSError("cannot stat")):
        assert (
            black.files.resolves_outside_root_or_cannot_stat(
                tmp_path / "g.py", tmp_path
            )
            is True
        )


def test_ipynb_skipped_without_jupyter_deps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:

import ast
import asyncio
import doctest
import inspect
import io
import itertools
import logging
import multiprocessing
import os
import pickle
import re
import signal
import subprocess
import sys
import textwrap
import types
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import Executor, Future, ThreadPoolExecutor
from contextlib import contextmanager, redirect_stderr
from dataclasses import fields, replace
from importlib.metadata import version as imp_version
from io import BytesIO
from pathlib import Path, WindowsPath
from platform import system
from tempfile import NamedTemporaryFile, TemporaryDirectory
from typing import Any, TypeVar
from unittest.mock import MagicMock, patch

import click
import pytest
from click import unstyle
from click.testing import CliRunner as _CliRunner
from packaging.version import Version
from pathspec import GitIgnoreSpec

import black
import black.files
from black import Feature, TargetVersion
from black import re_compile_maybe_verbose as compile_pattern
from black.cache import FileData, get_cache_dir, get_cache_file
from black.debug import DebugVisitor
from black.mode import Mode, Preview
from black.output import color_diff, diff
from black.parsing import ASTSafetyError, SourceASTParseError
from black.report import Report
from black.strings import lines_with_leading_tabs_expanded

# Import other test classes
from tests.util import (
    DATA_DIR,
    DEFAULT_MODE,
    DETERMINISTIC_HEADER,
    PROJECT_ROOT,
    PY36_VERSIONS,
    THIS_DIR,
    BlackBaseTestCase,
    assert_format,
    change_directory,
    dump_to_stderr,
    ff,
    fs,
    get_case_path,
    read_data,
    read_data_from_file,
)

THIS_FILE = Path(__file__)
EMPTY_CONFIG = THIS_DIR / "data" / "empty_pyproject.toml"
PY36_ARGS = [f"--target-version={version.name.lower()}" for version in PY36_VERSIONS]
DEFAULT_EXCLUDE = black.re_compile_maybe_verbose(black.const.DEFAULT_EXCLUDES)
DEFAULT_INCLUDE = black.re_compile_maybe_verbose(black.const.DEFAULT_INCLUDES)
T = TypeVar("T")
R = TypeVar("R")

# Match the time output in a diff, but nothing else
DIFF_TIME = re.compile(r"\t[\d\-:+\. ]+")


@contextmanager
def cache_dir(exists: bool = True) -> Iterator[Path]:
    with TemporaryDirectory() as workspace:
        cache_dir = Path(workspace)
        if not exists:
            cache_dir = cache_dir / "new"
        with patch("black.cache.CACHE_DIR", cache_dir):
            yield cache_dir


@contextmanager
def event_loop() -> Iterator[None]:
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        yield

    finally:
        loop.close()


class FakeContext(click.Context):
    """A fake click Context for when calling functions that need it."""

    def __init__(self) -> None:
        self.default_map: dict[str, Any] = {}
        self.params: dict[str, Any] = {}
        self.command: click.Command = black.main
        # Dummy root, since most of the tests don't care about it
        self.obj: dict[str, Any] = {"root": PROJECT_ROOT}


class BlackRunner(_CliRunner):
    """Make sure STDOUT and STDERR are kept separate when testing Black via its CLI."""

    def __init__(self) -> None:
        if Version(imp_version("click")) >= Version("8.2.0"):
            super().__init__()
        else:
            super().__init__(mix_stderr=False)  # type: ignore


def invokeBlack(
    args: list[str], exit_code: int = 0, ignore_config: bool = True
) -> None:
    runner = BlackRunner()
    if ignore_config:
        args = ["--verbose", "--config", str(THIS_DIR / "empty.toml"), *args]
    result = runner.invoke(black.main, args, catch_exceptions=False)
    assert result.stdout_bytes is not None
    assert result.stderr_bytes is not None
    msg = (
        f"Failed with args: {args}\n"
        f"stdout: {result.stdout_bytes.decode()!r}\n"
        f"stderr: {result.stderr_bytes.decode()!r}\n"
        f"exception: {result.exception}"
    )
    assert result.exit_code == exit_code, msg


def docstring_value(source: str) -> str:
    # Not ast.get_docstring(): its default clean=True runs inspect.cleandoc,
    # which trims exactly the whitespace these tests are about.
    node = ast.parse(source).body[0]
    assert isinstance(node, ast.FunctionDef)
    expr = node.body[0]
    assert isinstance(expr, ast.Expr)
    assert isinstance(expr.value, ast.Constant)
    return str(expr.value.value)


@pytest.mark.parametrize("preview", [False, True])
@pytest.mark.parametrize(
    ("filename", "attempted"),
    [("docstring_doctest_whitespace", 6), ("docstring_doctest_tabs", 18)],
)
def test_docstring_doctests_remain_executable(
    preview: bool, filename: str, attempted: int
) -> None:
    source, _ = read_data("cases", filename)
    formatted = black.format_str(source, mode=Mode(preview=preview))

    for code in (source, formatted):
        runner = doctest.DocTestRunner()
        output = io.StringIO()
        for node in ast.walk(ast.parse(code)):
            if isinstance(node, ast.FunctionDef):
                # clean=False preserves the whitespace being tested.
                docstring = ast.get_docstring(node, clean=False)
                assert docstring is not None
                test = doctest.DocTestParser().get_doctest(
                    docstring, {}, node.name, "example.py", 0
                )
                runner.run(test, out=output.write)
        assert runner.tries == attempted
        assert runner.failures == 0, output.getvalue()


def test_docstring_with_custom_doctest_option(monkeypatch: pytest.MonkeyPatch) -> None:
    source, expected = read_data("cases", "docstring_doctest_custom_option")
    process = subprocess.run(
        [
            sys.executable,
            "-m",
            "black",
            "--config",
            str(EMPTY_CONFIG),
            "--code",
            source,
        ],
        capture_output=True,
        encoding="utf-8",
        check=True,
    )
    formatted = process.stdout
    assert formatted == expected

    # An external runner can register options that the Black subprocess did not know.
    monkeypatch.setattr(
        doctest, "OPTIONFLAGS_BY_NAME", doctest.OPTIONFLAGS_BY_NAME.copy()
    )
    doctest.register_optionflag("BLACK_TEST_OPTION")
    for code in (source, formatted):
        test = doctest.DocTestParser().get_doctest(
            docstring_value(code),
            {},
            "f",
            "example.py",
            0,
        )
        output = io.StringIO()
        result = doctest.DocTestRunner().run(test, out=output.write)
        assert result.attempted == 1
        assert result.failed == 0, output.getvalue()


def test_fmt_off_reindent_reports_black_not_the_user(tmp_path: Path) -> None:
    """Black must own the error when its own output fails to parse.

    Reindenting to 4 spaces stops at a ``# fmt: off`` region, so the result can
    mix indent widths and fail the forced second pass. That parse failure is
    Black's, but it used to surface as ``cannot parse: <user file>:<line>``,
    which is exactly what a genuine syntax error in the user's source looks
    like.
    """
    source = tmp_path / "reindent.py"
    source.write_text(
        'if __name__ == "__main__":\n'
        "  foo = 3\n"
        "  # fmt: off\n"
        "  bar = 1\n"
        "  baz  =  2\n"
        "  # fmt: on\n"
        "  qux = 4\n",
        encoding="utf8",
    )
    # the file itself is valid Python; only Black's own output is not
    ast.parse(source.read_text(encoding="utf8"))

    result = BlackRunner().invoke(
        black.main, ["--config", str(THIS_DIR / "empty.toml"), str(source)]
    )

    assert result.exit_code == 123
    # the internal error must come first, so the parse location that follows is
    # read as part of it rather than as a syntax error in the user's file
    assert result.stderr.startswith("error: INTERNAL ERROR:")
    assert "produced invalid code" in result.stderr
    assert "https://github.com/psf/black/issues" in result.stderr
    # the parse location is kept, it points into Black's output
    assert f"cannot parse: {source}:" in result.stderr


def test_invalid_input_error_includes_path_location(tmp_path: Path) -> None:
    source = tmp_path / "invalid.py"
    source.write_text("return if you can\n", encoding="utf8")

    result = BlackRunner().invoke(
        black.main, ["--config", str(THIS_DIR / "empty.toml"), str(source)]
    )

    assert result.exit_code == 123
    assert (
        f"error: cannot parse: {source}:1:7\n"
        "    return if you can\n"
        "          ^\n"
        "ParseError: bad input\n"
        in result.stderr
    )

    second_source = tmp_path / "also_invalid.py"
    second_source.write_text("print(\n", encoding="utf8")
    result = BlackRunner().invoke(
        black.main,
        [
            "--config",
            str(THIS_DIR / "empty.toml"),
            str(source),
            str(second_source),
        ],
    )

    assert result.exit_code == 123
    assert f"error: cannot parse: {source}:1:7\n" in result.stderr
    assert f"error: cannot parse: {second_source}:1:6\n" in result.stderr


def test_invalid_input_error_line_number_with_leading_blank_lines(
    tmp_path: Path,
) -> None:
    source = tmp_path / "leading_blank.py"
    source.write_text("\n\n\ndef f(:\n    pass\n", encoding="utf8")

    result = BlackRunner().invoke(
        black.main, ["--config", str(THIS_DIR / "empty.toml"), str(source)]
    )

    assert result.exit_code == 123
    assert (
        f"error: cannot parse: {source}:4:6\n"
        "    def f(:\n"
        "         ^\n"
        "ParseError: bad input\n"
        in result.stderr
    )


def test_form_feed_on_first_line_is_retained() -> None:
    # The parse tree keeps line 1, so a standalone form feed there survives (#4021).
    source = "\f\n\nprint ( 'a' )\n"
    expected = '\f\nprint("a")\n'

    assert_format(source, expected)


class BlackTestCase(BlackBaseTestCase):
    invokeBlack = staticmethod(invokeBlack)

    def test_empty_ff(self) -> None:
        expected = ""
        tmp_file = Path(black.dump_to_file())
        try:
            self.assertFalse(ff(tmp_file, write_back=black.WriteBack.YES))
            actual = tmp_file.read_text(encoding="utf-8")
        finally:
            os.unlink(tmp_file)
        self.assertFormatEqual(expected, actual)

    @patch("black.dump_to_file", dump_to_stderr)
    def test_one_empty_line(self) -> None:
        for nl in ["\n", "\r\n"]:
            source = expected = nl
            assert_format(source, expected)

    def test_one_empty_line_ff(self) -> None:
        for nl in ["\n", "\r\n"]:
            expected = nl
            tmp_file = Path(black.dump_to_file(nl))
            if system() == "Windows":
                # Writing files in text mode automatically uses the system newline,
                # but in this case we don't want this for testing reasons. See:
                # https://github.com/psf/black/pull/3348
                with open(tmp_file, "wb") as f:
                    f.write(nl.encode("utf-8"))
            try:
                self.assertFalse(ff(tmp_file, write_back=black.WriteBack.YES))
                with open(tmp_file, "rb") as f:
                    actual = f.read().decode("utf-8")
            finally:
                os.unlink(tmp_file)
            self.assertFormatEqual(expected, actual)

    def test_piping(self) -> None:
        _, source, expected = read_data_from_file(
            PROJECT_ROOT / "src/black/__init__.py"
        )
        result = BlackRunner().invoke(
            black.main,
            [
                "-",
                "--fast",
                f"--line-length={black.DEFAULT_LINE_LENGTH}",
                f"--config={EMPTY_CONFIG}",
            ],
            input=BytesIO(source.encode("utf-8")),
        )
        self.assertEqual(result.exit_code, 0)
        self.assertFormatEqual(expected, result.stdout)
        if source != result.stdout:
            black.assert_equivalent(source, result.stdout)
            black.assert_stable(source, result.stdout, DEFAULT_MODE)

    def test_piping_diff(self) -> None:
        diff_header = re.compile(
            r"(STDIN|STDOUT)\t\d\d\d\d-\d\d-\d\d \d\d:\d\d:\d\d\.\d\d\d\d\d\d"
            r"\+\d\d:\d\d"
        )
        source, _ = read_data("cases", "expression.py")
        expected, _ = read_data("cases", "expression.diff")
        args = [
            "-",
            "--fast",
            f"--line-length={black.DEFAULT_LINE_LENGTH}",
            "--diff",
            f"--config={EMPTY_CONFIG}",
        ]
        result = BlackRunner().invoke(
            black.main, args, input=BytesIO(source.encode("utf-8"))
        )
        self.assertEqual(result.exit_code, 0)
        actual = diff_header.sub(DETERMINISTIC_HEADER, result.stdout)
        actual = actual.rstrip() + "\n"  # the diff output has a trailing space
        self.assertEqual(expected, actual)

    def test_piping_diff_with_color(self) -> None:
        source, _ = read_data("cases", "expression.py")
        args = [
            "-",
            "--fast",
            f"--line-length={black.DEFAULT_LINE_LENGTH}",
            "--diff",
            "--color",
            f"--config={EMPTY_CONFIG}",
        ]
        result = BlackRunner().invoke(
            black.main, args, input=BytesIO(source.encode("utf-8"))
        )
        actual = result.output
        # Again, the contents are checked in a different test, so only look for colors.
        self.assertIn("\033[1m", actual)
        self.assertIn("\033[36m", actual)
        self.assertIn("\033[32m", actual)
        self.assertIn("\033[31m", actual)
        self.assertIn("\033[0m", actual)

    def test_piping_diff_with_color_respects_no_color(self) -> None:
        source, _ = read_data("cases", "expression.py")
        args = [
            "-",
            "--fast",
            f"--line-length={black.DEFAULT_LINE_LENGTH}",
            "--diff",
            "--color",
            f"--config={EMPTY_CONFIG}",
        ]
        with patch.dict(os.environ, {"NO_COLOR": "1"}):
            result = BlackRunner().invoke(
                black.main, args, input=BytesIO(source.encode("utf-8"))
            )
        actual = result.output
        self.assertNotIn("\033[", actual)

    def test_pep_572_version_detection(self) -> None:
        source, _ = read_data("cases", "pep_572")
        root = black.lib2to3_parse(source)
        features = black.get_features_used(root)
        self.assertIn(black.Feature.ASSIGNMENT_EXPRESSIONS, features)
        versions = black.detect_target_versions(root)
        self.assertIn(black.TargetVersion.PY38, versions)

    def test_pep_695_version_detection(self) -> None:
        for file in ("type_aliases", "type_params"):
            source, _ = read_data("cases", file)
            root = black.lib2to3_parse(source)
            features = black.get_features_used(root)
            self.assertIn(black.Feature.TYPE_PARAMS, features)
            versions = black.detect_target_versions(root)
            self.assertIn(black.TargetVersion.PY312, versions)

    def test_pep_696_version_detection(self) -> None:
        source, _ = read_data("cases", "type_param_defaults")
        samples = [
            source,
            "type X[T=int] = float",
            "type X[T:int=int]=int",
            "type X[*Ts=int]=int",
            "type X[*Ts=*int]=int",
            "type X[**P=int]=int",
        ]
        for sample in samples:
            root = black.lib2to3_parse(sample)
            features = black.get_features_used(root)
            self.assertIn(black.Feature.TYPE_PARAM_DEFAULTS, features)

    def test_python315_version_detection(self) -> None:
        source, _ = read_data("cases", "python315")
        root = black.lib2to3_parse(source)
        features = black.get_features_used(root)
        self.assertIn(black.Feature.LAZY_IMPORTS, features)
        self.assertIn(black.Feature.UNPACKING_IN_COMPREHENSIONS, features)
        self.assertNotIn(
            black.Feature.LAZY_IMPORTS,
            black.get_features_used(black.lib2to3_parse("lazy = 1\n")),
        )
        versions = black.detect_target_versions(root)
        self.assertIn(black.TargetVersion.PY315, versions)
        self.assertIn(
            black.Feature.UNPACKING_IN_COMPREHENSIONS,
            black.get_features_used(black.lib2to3_parse("f(*x for x in y)\n")),
        )

    def test_expression_ff(self) -> None:
        source, expected = read_data("cases", "expression.py")
        tmp_file = Path(black.dump_to_file(source))
        try:
            self.assertTrue(ff(tmp_file, write_back=black.WriteBack.YES))
            actual = tmp_file.read_text(encoding="utf-8")
        finally:
            os.unlink(tmp_file)
        self.assertFormatEqual(expected, actual)
        with patch("black.dump_to_file", dump_to_stderr):
            black.assert_equivalent(source, actual)
            black.assert_stable(source, actual, DEFAULT_MODE)

    def test_expression_diff(self) -> None:
        source, _ = read_data("cases", "expression.py")
        expected, _ = read_data("cases", "expression.diff")
        tmp_file = Path(black.dump_to_file(source))
        diff_header = re.compile(
            rf"{re.escape(str(tmp_file))}\t\d\d\d\d-\d\d-\d\d "
            r"\d\d:\d\d:\d\d\.\d\d\d\d\d\d\+\d\d:\d\d"
        )
        try:
            result = BlackRunner().invoke(
                black.main, ["--diff", str(tmp_file), f"--config={EMPTY_CONFIG}"]
            )
            self.assertEqual(result.exit_code, 0)
        finally:
            os.unlink(tmp_file)
        actual = result.stdout
        actual = diff_header.sub(DETERMINISTIC_HEADER, actual)
        if expected != actual:
            dump = black.dump_to_file(actual)
            msg = (
                "Expected diff isn't equal to the actual. If you made changes to"
                " expression.py and this is an anticipated difference, overwrite"
                f" tests/data/cases/expression.diff with {dump}"
            )
            self.assertEqual(expected, actual, msg)

    def test_expression_diff_with_color(self) -> None:
        source, _ = read_data("cases", "expression.py")
        expected, _ = read_data("cases", "expression.diff")
        tmp_file = Path(black.dump_to_file(source))
        try:
            result = BlackRunner().invoke(
                black.main,
                ["--diff", "--color", str(tmp_file), f"--config={EMPTY_CONFIG}"],
            )
        finally:
            os.unlink(tmp_file)
        actual = result.output
        # We check the contents of the diff in `test_expression_diff`. All
        # we need to check here is that color codes exist in the result.
        self.assertIn("\033[1m", actual)
        self.assertIn("\033[36m", actual)
        self.assertIn("\033[32m", actual)
        self.assertIn("\033[31m", actual)
        self.assertIn("\033[0m", actual)

    def test_detect_pos_only_arguments(self) -> None:
        source, _ = read_data("cases", "pep_570")
        root = black.lib2to3_parse(source)
        features = black.get_features_used(root)
        self.assertIn(black.Feature.POS_ONLY_ARGUMENTS, features)
        versions = black.detect_target_versions(root)
        self.assertIn(black.TargetVersion.PY38, versions)

    def test_detect_debug_f_strings(self) -> None:
        root = black.lib2to3_parse("""f"{x=}" """)
        features = black.get_features_used(root)
        self.assertIn(black.Feature.DEBUG_F_STRINGS, features)
        versions = black.detect_target_versions(root)
        self.assertIn(black.TargetVersion.PY38, versions)

        root = black.lib2to3_parse(
            """f"{x}"\nf'{"="}'\nf'{(x:=5)}'\nf'{f(a="3=")}'\nf'{x:=10}'\n"""
        )
        features = black.get_features_used(root)
        self.assertNotIn(black.Feature.DEBUG_F_STRINGS, features)

        root = black.lib2to3_parse(
            """f"heard a rumour that { f'{1+1=}' } ... seems like it could be true" """
        )
        features = black.get_features_used(root)
        self.assertIn(black.Feature.DEBUG_F_STRINGS, features)

    @patch("black.dump_to_file", dump_to_stderr)
    def test_string_quotes(self) -> None:
        source, expected = read_data("miscellaneous", "string_quotes")
        mode = black.Mode(unstable=True)
        assert_format(source, expected, mode)
        mode = replace(mode, string_normalization=False)
        not_normalized = fs(source, mode=mode)
        self.assertFormatEqual(source.replace("\\\n", ""), not_normalized)
        black.assert_equivalent(source, not_normalized)
        black.assert_stable(source, not_normalized, mode=mode)

    def test_skip_source_first_line(self) -> None:
        source, _ = read_data("miscellaneous", "invalid_header")
        tmp_file = Path(black.dump_to_file(source))
        # Full source should fail (invalid syntax at header)
        self.invokeBlack([str(tmp_file), "--diff", "--check"], exit_code=123)
        # So, skipping the first line should work
        result = BlackRunner().invoke(
            black.main, [str(tmp_file), "-x", f"--config={EMPTY_CONFIG}"]
        )
        self.assertEqual(result.exit_code, 0)
        actual = tmp_file.read_text(encoding="utf-8")
        self.assertFormatEqual(source, actual)

    def test_skip_source_first_line_when_mixing_newlines(self) -> None:
        code_mixing_newlines = b"Header will be skipped\r\ni = [1,2,3]\nj = [1,2,3]\n"
        expected = b"Header will be skipped\r\ni = [1, 2, 3]\nj = [1, 2, 3]\n"
        with TemporaryDirectory() as workspace:
            test_file = Path(workspace) / "skip_header.py"
            test_file.write_bytes(code_mixing_newlines)
            mode = replace(DEFAULT_MODE, skip_source_first_line=True)
            ff(test_file, mode=mode, write_back=black.WriteBack.YES)
            self.assertEqual(test_file.read_bytes(), expected)

    def test_skip_source_first_line_with_crlf_newlines(self) -> None:
        code = b"Header will be skipped\r\ni = [1,2,3]\r\nj = [1,2,3]\r\n"
        expected = b"Header will be skipped\r\ni = [1, 2, 3]\r\nj = [1, 2, 3]\r\n"
        mode = replace(DEFAULT_MODE, skip_source_first_line=True)
        with TemporaryDirectory() as workspace:
            test_file = Path(workspace) / "skip_header.py"
            test_file.write_bytes(code)
            ff(test_file, mode=mode, write_back=black.WriteBack.YES)
            self.assertEqual(test_file.read_bytes(), expected)

            test_file.write_bytes(code)
            output = io.StringIO(newline="")
            with patch("sys.stdout", output):
                ff(test_file, mode=mode, write_back=black.WriteBack.DIFF)
            actual = output.getvalue()
            self.assertIn(" Header will be skipped\r\n-i = [1,2,3]\r\n", actual)
            self.assertNotIn("\r\r\n", actual)

    def test_skip_source_first_line_via_stdin(self) -> None:
        for nl in ["\n", "\r\n"]:
            code = nl.join(["This is not valid Python syntax", "i = [1,2,3]", ""])
            expected = nl.join(["This is not valid Python syntax", "i = [1, 2, 3]", ""])
            result = BlackRunner().invoke(
                black.main,
                ["-", "-x", f"--config={EMPTY_CONFIG}"],
                input=BytesIO(code.encode()),
            )
            self.assertEqual(result.exit_code, 0)
            self.assertEqual(result.stdout_bytes, expected.encode())

            result = BlackRunner().invoke(
                black.main,
                ["-", "-x", "--diff", f"--config={EMPTY_CONFIG}"],
                input=BytesIO(code.encode()),
            )
            self.assertEqual(result.exit_code, 0)
            self.assertIn(
                f" This is not valid Python syntax{nl}-i = [1,2,3]{nl}".encode(),
                result.stdout_bytes,
            )
            self.assertNotIn(b"\r\r\n", result.stdout_bytes)

    def test_skip_magic_trailing_comma(self) -> None:
        source, _ = read_data("cases", "expression")
        expected, _ = read_data(
            "miscellaneous", "expression_skip_magic_trailing_comma.diff"
        )
        tmp_file = Path(black.dump_to_file(source))
        diff_header = re.compile(
            rf"{re.escape(str(tmp_file))}\t\d\d\d\d-\d\d-\d\d "
            r"\d\d:\d\d:\d\d\.\d\d\d\d\d\d\+\d\d:\d\d"
        )
        try:
            result = BlackRunner().invoke(
                black.main, ["-C", "--diff", str(tmp_file), f"--config={EMPTY_CONFIG}"]
            )
            self.assertEqual(result.exit_code, 0)
        finally:
            os.unlink(tmp_file)
        actual = result.stdout
        actual = diff_header.sub(DETERMINISTIC_HEADER, actual)
        actual = actual.rstrip() + "\n"  # the diff output has a trailing space
        if expected != actual:
            dump = black.dump_to_file(actual)
            msg = (
                "Expected diff isn't equal to the actual. If you made changes to"
                " expression.py and this is an anticipated difference, overwrite"
                " tests/data/miscellaneous/expression_skip_magic_trailing_comma.diff"
                f" with {dump}"
            )
            self.assertEqual(expected, actual, msg)

    @patch("black.dump_to_file", dump_to_stderr)
    def test_python37(self) -> None:
        source_path = get_case_path("cases", "python37")
        _, source, expected = read_data_from_file(source_path)
        actual = fs(source)
        self.assertFormatEqual(expected, actual)
        black.assert_equivalent(source, actual)
        black.assert_stable(source, actual, DEFAULT_MODE)
        # ensure black can parse this when the target is 3.7
        self.invokeBlack([str(source_path), "--target-version", "py37"])

    @patch("black.dump_to_file", dump_to_stderr)
    def test_python315(self) -> None:
        source_path = get_case_path("cases", "python315")
        _, source, expected = read_data_from_file(source_path)
        actual = fs(source)
        self.assertFormatEqual(expected, actual)
        if sys.version_info >= (3, 15):
            black.assert_equivalent(source, actual)
        black.assert_stable(source, actual, DEFAULT_MODE)
        self.invokeBlack([str(source_path), "--target-version", "py315", "--fast"])

    def test_tab_comment_indentation(self) -> None:
        contents_tab = "if 1:\n\tif 2:\n\t\tpass\n\t# comment\n\tpass\n"
        contents_spc = "if 1:\n    if 2:\n        pass\n    # comment\n    pass\n"
        self.assertFormatEqual(contents_spc, fs(contents_spc))
        self.assertFormatEqual(contents_spc, fs(contents_tab))

        contents_tab = "if 1:\n\tif 2:\n\t\tpass\n\t\t# comment\n\tpass\n"
        contents_spc = "if 1:\n    if 2:\n        pass\n        # comment\n    pass\n"
        self.assertFormatEqual(contents_spc, fs(contents_spc))
        self.assertFormatEqual(contents_spc, fs(contents_tab))

    def test_false_positive_symlink_output_issue_3384(self) -> None:
        # Emulate the behavior when using the CLI (`black ./child  --verbose`), which
        # involves patching some `pathlib.Path` methods. In particular, `is_dir` is
        # patched only on its first call: when checking if "./child" is a directory it
        # should return True. The "./child" folder exists relative to the cwd when
        # running from CLI, but fails when running the tests because cwd is different
        project_root = Path(THIS_DIR / "data" / "nested_gitignore_tests")
        working_directory = project_root / "root"

        with change_directory(working_directory):
            # Note that the root folder (project_root) isn't the folder
            # named "root" (aka working_directory)
            report = MagicMock(verbose=True)
            black.get_sources(
                root=project_root,
                src=("./child",),
                quiet=False,
                verbose=True,
                include=DEFAULT_INCLUDE,
                exclude=None,
                report=report,
                extend_exclude=None,
                force_exclude=None,
                stdin_filename=None,
            )
        assert not any(
            mock_args[1].startswith("is a symbolic link that points outside")
            for _, mock_args, _ in report.path_ignored.mock_calls
        ), "A symbolic link was reported."
        report.path_ignored.assert_called_once_with(
            Path(working_directory, "child", "b.py"),
            "matches a .gitignore file content",
        )

    def test_report_verbose(self) -> None:
        report = Report(verbose=True)
        out_lines = []
        err_lines = []

        def out(msg: str, **kwargs: Any) -> None:
            out_lines.append(msg)

        def err(msg: str, **kwargs: Any) -> None:
            err_lines.append(msg)

        with patch("black.output._out", out), patch("black.output._err", err):
            report.done(Path("f1"), black.Changed.NO)
            self.assertEqual(len(out_lines), 1)
            self.assertEqual(len(err_lines), 0)
            self.assertEqual(out_lines[-1], "f1 already well formatted, good job.")
            self.assertEqual(unstyle(str(report)), "1 file left unchanged.")
            self.assertEqual(report.return_code, 0)
            report.done(Path("f2"), black.Changed.YES)
            self.assertEqual(len(out_lines), 2)
            self.assertEqual(len(err_lines), 0)
            self.assertEqual(out_lines[-1], "reformatted f2")
            self.assertEqual(
                unstyle(str(report)), "1 file reformatted, 1 file left unchanged."
            )
            report.done(Path("f3"), black.Changed.CACHED)
            self.assertEqual(len(out_lines), 3)
            self.assertEqual(len(err_lines), 0)
            self.assertEqual(
                out_lines[-1], "f3 wasn't modified on disk since last run."
            )
            self.assertEqual(
                unstyle(str(report)), "1 file reformatted, 2 files left unchanged."
            )
            self.assertEqual(report.return_code, 0)
            report.check = True
            self.assertEqual(report.return_code, 1)
            report.check = False
            report.failed(Path("e1"), Exception("boom"))
            self.assertEqual(len(out_lines), 3)
            self.assertEqual(len(err_lines), 1)
            self.assertEqual(err_lines[-1], "error: cannot format e1: boom")
            self.assertEqual(
                unstyle(str(report)),
                "1 file reformatted, 2 files left unchanged, 1 file failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.done(Path("f3"), black.Changed.YES)
            self.assertEqual(len(out_lines), 4)
            self.assertEqual(len(err_lines), 1)
            self.assertEqual(out_lines[-1], "reformatted f3")
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 2 files left unchanged, 1 file failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.failed(Path("e2"), Exception("boom"))
            self.assertEqual(len(out_lines), 4)
            self.assertEqual(len(err_lines), 2)
            self.assertEqual(err_lines[-1], "error: cannot format e2: boom")
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 2 files left unchanged, 2 files failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.path_ignored(Path("wat"), "no match")
            self.assertEqual(len(out_lines), 5)
            self.assertEqual(len(err_lines), 2)
            self.assertEqual(out_lines[-1], "wat ignored: no match")
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 2 files left unchanged, 2 files failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.done(Path("f4"), black.Changed.NO)
            self.assertEqual(len(out_lines), 6)
            self.assertEqual(len(err_lines), 2)
            self.assertEqual(out_lines[-1], "f4 already well formatted, good job.")
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 3 files left unchanged, 2 files failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.check = True
            self.assertEqual(
                unstyle(str(report)),
                "2 files would be reformatted, 3 files would be left unchanged, 2"
                " files would fail to reformat.",
            )
            report.check = False
            report.diff = True
            self.assertEqual(
                unstyle(str(report)),
                "2 files would be reformatted, 3 files would be left unchanged, 2"
                " files would fail to reformat.",
            )

    def test_report_quiet(self) -> None:
        report = Report(quiet=True)
        out_lines = []
        err_lines = []

        def out(msg: str, **kwargs: Any) -> None:
            out_lines.append(msg)

        def err(msg: str, **kwargs: Any) -> None:
            err_lines.append(msg)

        with patch("black.output._out", out), patch("black.output._err", err):
            report.done(Path("f1"), black.Changed.NO)
            self.assertEqual(len(out_lines), 0)
            self.assertEqual(len(err_lines), 0)
            self.assertEqual(unstyle(str(report)), "1 file left unchanged.")
            self.assertEqual(report.return_code, 0)
            report.done(Path("f2"), black.Changed.YES)
            self.assertEqual(len(out_lines), 0)
            self.assertEqual(len(err_lines), 0)
            self.assertEqual(
                unstyle(str(report)), "1 file reformatted, 1 file left unchanged."
            )
            report.done(Path("f3"), black.Changed.CACHED)
            self.assertEqual(len(out_lines), 0)
            self.assertEqual(len(err_lines), 0)
            self.assertEqual(
                unstyle(str(report)), "1 file reformatted, 2 files left unchanged."
            )
            self.assertEqual(report.return_code, 0)
            report.check = True
            self.assertEqual(report.return_code, 1)
            report.check = False
            report.failed(Path("e1"), Exception("boom"))
            self.assertEqual(len(out_lines), 0)
            self.assertEqual(len(err_lines), 1)
            self.assertEqual(err_lines[-1], "error: cannot format e1: boom")
            self.assertEqual(
                unstyle(str(report)),
                "1 file reformatted, 2 files left unchanged, 1 file failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.done(Path("f3"), black.Changed.YES)
            self.assertEqual(len(out_lines), 0)
            self.assertEqual(len(err_lines), 1)
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 2 files left unchanged, 1 file failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.failed(Path("e2"), Exception("boom"))
            self.assertEqual(len(out_lines), 0)
            self.assertEqual(len(err_lines), 2)
            self.assertEqual(err_lines[-1], "error: cannot format e2: boom")
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 2 files left unchanged, 2 files failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.path_ignored(Path("wat"), "no match")
            self.assertEqual(len(out_lines), 0)
            self.assertEqual(len(err_lines), 2)
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 2 files left unchanged, 2 files failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.done(Path("f4"), black.Changed.NO)
            self.assertEqual(len(out_lines), 0)
            self.assertEqual(len(err_lines), 2)
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 3 files left unchanged, 2 files failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.check = True
            self.assertEqual(
                unstyle(str(report)),
                "2 files would be reformatted, 3 files would be left unchanged, 2"
                " files would fail to reformat.",
            )
            report.check = False
            report.diff = True
            self.assertEqual(
                unstyle(str(report)),
                "2 files would be reformatted, 3 files would be left unchanged, 2"
                " files would fail to reformat.",
            )

    def test_report_write_github_outputs(self) -> None:
        with TemporaryDirectory() as workspace:
            output_file = Path(workspace) / "github_output"
            report = Report()
            report.done(Path("f1"), black.Changed.NO)
            report.write_github_outputs(output_file)
            content = output_file.read_text(encoding="utf-8")
            self.assertIn("is_formatted=false\n", content)
            self.assertIn("change_count=0\n", content)
            self.assertIn("same_count=1\n", content)
            self.assertIn("failure_count=0\n", content)

            output_file.unlink()
            report_quiet = Report(quiet=True)
            report_quiet.done(Path("f2"), black.Changed.YES)
            report_quiet.write_github_outputs(output_file)
            content_quiet = output_file.read_text(encoding="utf-8")
            self.assertIn("is_formatted=true\n", content_quiet)
            self.assertIn("change_count=1\n", content_quiet)

    def test_github_output_in_cli(self) -> None:
        with TemporaryDirectory() as workspace:
            output_file = Path(workspace) / "github_output"
            src = Path(workspace) / "test.py"
            src.write_text("x = 1\n", encoding="utf-8")
            with patch.dict(os.environ, {"GITHUB_OUTPUT": str(output_file)}):
                self.invokeBlack([str(src)])
            content = output_file.read_text(encoding="utf-8")
            self.assertIn("is_formatted=false\n", content)

            output_file.unlink()
            src.write_text("x =   1\n", encoding="utf-8")
            with patch.dict(os.environ, {"GITHUB_OUTPUT": str(output_file)}):
                self.invokeBlack([str(src), "--quiet"])
            content = output_file.read_text(encoding="utf-8")
            self.assertIn("is_formatted=true\n", content)

            output_file.unlink()
            src.write_text("x =   1\n", encoding="utf-8")
            with patch.dict(os.environ, {"GITHUB_OUTPUT": str(output_file)}):
                self.invokeBlack([str(src), "--check"], exit_code=1)
            content = output_file.read_text(encoding="utf-8")
            self.assertIn("is_formatted=true\n", content)

    def test_report_normal(self) -> None:
        report = black.Report()
        out_lines = []
        err_lines = []

        def out(msg: str, **kwargs: Any) -> None:
            out_lines.append(msg)

        def err(msg: str, **kwargs: Any) -> None:
            err_lines.append(msg)

        with patch("black.output._out", out), patch("black.output._err", err):
            report.done(Path("f1"), black.Changed.NO)
            self.assertEqual(len(out_lines), 0)
            self.assertEqual(len(err_lines), 0)
            self.assertEqual(unstyle(str(report)), "1 file left unchanged.")
            self.assertEqual(report.return_code, 0)
            report.done(Path("f2"), black.Changed.YES)
            self.assertEqual(len(out_lines), 1)
            self.assertEqual(len(err_lines), 0)
            self.assertEqual(out_lines[-1], "reformatted f2")
            self.assertEqual(
                unstyle(str(report)), "1 file reformatted, 1 file left unchanged."
            )
            report.done(Path("f3"), black.Changed.CACHED)
            self.assertEqual(len(out_lines), 1)
            self.assertEqual(len(err_lines), 0)
            self.assertEqual(out_lines[-1], "reformatted f2")
            self.assertEqual(
                unstyle(str(report)), "1 file reformatted, 2 files left unchanged."
            )
            self.assertEqual(report.return_code, 0)
            report.check = True
            self.assertEqual(report.return_code, 1)
            report.check = False
            report.failed(Path("e1"), Exception("boom"))
            self.assertEqual(len(out_lines), 1)
            self.assertEqual(len(err_lines), 1)
            self.assertEqual(err_lines[-1], "error: cannot format e1: boom")
            self.assertEqual(
                unstyle(str(report)),
                "1 file reformatted, 2 files left unchanged, 1 file failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.done(Path("f3"), black.Changed.YES)
            self.assertEqual(len(out_lines), 2)
            self.assertEqual(len(err_lines), 1)
            self.assertEqual(out_lines[-1], "reformatted f3")
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 2 files left unchanged, 1 file failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.failed(Path("e2"), Exception("boom"))
            self.assertEqual(len(out_lines), 2)
            self.assertEqual(len(err_lines), 2)
            self.assertEqual(err_lines[-1], "error: cannot format e2: boom")
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 2 files left unchanged, 2 files failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.path_ignored(Path("wat"), "no match")
            self.assertEqual(len(out_lines), 2)
            self.assertEqual(len(err_lines), 2)
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 2 files left unchanged, 2 files failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.done(Path("f4"), black.Changed.NO)
            self.assertEqual(len(out_lines), 2)
            self.assertEqual(len(err_lines), 2)
            self.assertEqual(
                unstyle(str(report)),
                "2 files reformatted, 3 files left unchanged, 2 files failed to"
                " reformat.",
            )
            self.assertEqual(report.return_code, 123)
            report.check = True
            self.assertEqual(
                unstyle(str(report)),
                "2 files would be reformatted, 3 files would be left unchanged, 2"
                " files would fail to reformat.",
            )
            report.check = False
            report.diff = True
            self.assertEqual(
                unstyle(str(report)),
                "2 files would be reformatted, 3 files would be left unchanged, 2"
                " files would fail to reformat.",
            )

    def test_report_respects_no_color(self) -> None:
        report = Report()
        report.done(Path("f1"), black.Changed.YES)
        with patch.dict(os.environ, {"NO_COLOR": "1"}):
            output = str(report)
        self.assertEqual(output, unstyle(output))

    def test_lib2to3_parse(self) -> None:
        with self.assertRaises(black.InvalidInput) as exc_info:
            black.lib2to3_parse("invalid syntax")
        error = exc_info.exception
        restored_error = pickle.loads(pickle.dumps(error))
        self.assertEqual((error.lineno, error.column), (1, 8))
        self.assertEqual(str(restored_error), str(error))
        self.assertEqual(
            (error.lineno, error.column),
            (restored_error.lineno, restored_error.column),
        )

        straddling = "x + y"
        black.lib2to3_parse(straddling)
        black.lib2to3_parse(straddling, {TargetVersion.PY36})

        py2_only = "print x"
        with self.assertRaises(black.InvalidInput):
            black.lib2to3_parse(py2_only, {TargetVersion.PY36})

        py3_only = "exec(x, end=y)"
        black.lib2to3_parse(py3_only)
        black.lib2to3_parse(py3_only, {TargetVersion.PY36})

    def test_get_features_used_decorator(self) -> None:
        # Test the feature detection of new decorator syntax
        # since this makes some test cases of test_get_features_used()
        # fails if it fails, this is tested first so that a useful case
        # is identified
        simples, relaxed = read_data("miscellaneous", "decorators")
        # skip explanation comments at the top of the file
        for simple_test in simples.split("##")[1:]:
            node = black.lib2to3_parse(simple_test)
            decorator = str(node.children[0].children[0]).strip()
            self.assertNotIn(
                Feature.RELAXED_DECORATORS,
                black.get_features_used(node),
                msg=(
                    f"decorator '{decorator}' follows python<=3.8 syntax"
                    "but is detected as 3.9+"
                    # f"The full node is\n{node!r}"
                ),
            )
        # skip the '# output' comment at the top of the output part
        for relaxed_test in relaxed.split("##")[1:]:
            node = black.lib2to3_parse(relaxed_test)
            decorator = str(node.children[0].children[0]).strip()
            self.assertIn(
                Feature.RELAXED_DECORATORS,
                black.get_features_used(node),
                msg=(
                    f"decorator '{decorator}' uses python3.9+ syntax"
                    "but is detected as python<=3.8"
                    # f"The full node is\n{node!r}"
                ),
            )

    def test_get_features_used(self) -> None:
        self.check_features_used("def f(*, arg): ...\n", set())
        self.check_features_used(
            "def f(*, arg,): ...\n", {Feature.TRAILING_COMMA_IN_DEF}
        )
        self.check_features_used("f(*arg,)\n", {Feature.TRAILING_COMMA_IN_CALL})
        self.check_features_used("def f(*, arg): f'string'\n", {Feature.F_STRINGS})
        self.check_features_used("123_456\n", {Feature.NUMERIC_UNDERSCORES})
        self.check_features_used("123456\n", set())

        source, expected = read_data("cases", "function")
        expected_features = {
            Feature.TRAILING_COMMA_IN_CALL,
            Feature.TRAILING_COMMA_IN_DEF,
            Feature.F_STRINGS,
        }
        self.check_features_used(source, expected_features)
        self.check_features_used(expected, expected_features)

        source, expected = read_data("cases", "expression")
        self.check_features_used(source, set())
        self.check_features_used(expected, set())

        self.check_features_used("lambda a, /, b: ...\n", {Feature.POS_ONLY_ARGUMENTS})
        self.check_features_used("def fn(a, /, b): ...", {Feature.POS_ONLY_ARGUMENTS})

        self.check_features_used("def fn(): yield a, b", set())
        self.check_features_used("def fn(): return a, b", set())
        self.check_features_used("def fn(): yield *b, c", {Feature.UNPACKING_ON_FLOW})
        self.check_features_used(
            "def fn(): return a, *b, c", {Feature.UNPACKING_ON_FLOW}
        )
        self.check_features_used("x = a, *b, c", set())

        self.check_features_used("x: Any = regular", set())
        self.check_features_used("x: Any = (regular, regular)", set())
        self.check_features_used("x: Any = Complex(Type(1))[something]", set())
        self.check_features_used(
            "x: Tuple[int, ...] = a, b, c", {Feature.ANN_ASSIGN_EXTENDED_RHS}
        )

        self.check_features_used("try: pass\nexcept Something: pass", set())
        self.check_features_used("try: pass\nexcept (*Something,): pass", set())
        self.check_features_used(
            "try: pass\nexcept *Group: pass", {Feature.EXCEPT_STAR}
        )

        self.check_features_used("a[*b]", {Feature.VARIADIC_GENERICS})
        self.check_features_used("a[x, *y(), z] = t", {Feature.VARIADIC_GENERICS})
        self.check_features_used("a[*b or c]", {Feature.VARIADIC_GENERICS})
        self.check_features_used("a[x, *y if y else z]", {Feature.VARIADIC_GENERICS})
        self.check_features_used("def fn(*args: *T): pass", {Feature.VARIADIC_GENERICS})
        self.check_features_used(
            "def fn(*args: *tuple[*T]): pass", {Feature.VARIADIC_GENERICS}
        )

        self.check_features_used("with a: pass", set())
        self.check_features_used("with a, b: pass", set())
        self.check_features_used("with a as b: pass", set())
        self.check_features_used("with a as b, c as d: pass", set())
        self.check_features_used("with (a): pass", set())
        self.check_features_used("with (a, b): pass", set())
        self.check_features_used("with (a, b) as (c, d): pass", set())
        self.check_features_used(
            "with (a as b): pass", {Feature.PARENTHESIZED_CONTEXT_MANAGERS}
        )
        self.check_features_used(
            "with ((a as b)): pass", {Feature.PARENTHESIZED_CONTEXT_MANAGERS}
        )
        self.check_features_used(
            "with (a, b as c): pass", {Feature.PARENTHESIZED_CONTEXT_MANAGERS}
        )
        self.check_features_used(
            "with (a, (b as c)): pass", {Feature.PARENTHESIZED_CONTEXT_MANAGERS}
        )
        self.check_features_used(
            "with ((a, ((b as c)))): pass", {Feature.PARENTHESIZED_CONTEXT_MANAGERS}
        )
        self.check_features_used(
            "x = t'foo {f'bar'}'", {Feature.T_STRINGS, Feature.F_STRINGS}
        )

    def check_features_used(self, source: str, expected: set[Feature]) -> None:
        node = black.lib2to3_parse(source)
        actual = black.get_features_used(node)
        msg = f"Expected {expected} but got {actual} for {source!r}"
        try:
            self.assertEqual(actual, expected, msg=msg)
        except AssertionError:
            DebugVisitor.show(node)
            raise

    def test_get_features_used_for_future_flags(self) -> None:
        for src, features in [
            ("from __future__ import annotations", {Feature.FUTURE_ANNOTATIONS}),
            (
                "from __future__ import (other, annotations)",
                {Feature.FUTURE_ANNOTATIONS},
            ),
            ("a = 1 + 2\nfrom something import annotations", set()),
            ("from __future__ import x, y", set()),
        ]:
            with self.subTest(src=src, features=sorted(f.value for f in features)):
                node = black.lib2to3_parse(src)
                future_imports = black.get_future_imports(node)
                self.assertEqual(
                    black.get_features_used(node, future_imports=future_imports),
                    features,
                )

    def test_get_future_imports(self) -> None:
        node = black.lib2to3_parse("\n")
        self.assertEqual(set(), black.get_future_imports(node))
        node = black.lib2to3_parse("from __future__ import black\n")
        self.assertEqual({"black"}, black.get_future_imports(node))
        node = black.lib2to3_parse("from __future__ import multiple, imports\n")
        self.assertEqual({"multiple", "imports"}, black.get_future_imports(node))
        node = black.lib2to3_parse("from __future__ import (parenthesized, imports)\n")
        self.assertEqual({"parenthesized", "imports"}, black.get_future_imports(node))
        node = black.lib2to3_parse(
            "from __future__ import multiple\nfrom __future__ import imports\n"
        )
        self.assertEqual({"multiple", "imports"}, black.get_future_imports(node))
        node = black.lib2to3_parse("# comment\nfrom __future__ import black\n")
        self.assertEqual({"black"}, black.get_future_imports(node))
        node = black.lib2to3_parse('"""docstring"""\nfrom __future__ import black\n')
        self.assertEqual({"black"}, black.get_future_imports(node))
        node = black.lib2to3_parse("some(other, code)\nfrom __future__ import black\n")
        self.assertEqual(set(), black.get_future_imports(node))
        node = black.lib2to3_parse("from some.module import black\n")
        self.assertEqual(set(), black.get_future_imports(node))
        node = black.lib2to3_parse(
            "from __future__ import unicode_literals as _unicode_literals"
        )
        self.assertEqual({"unicode_literals"}, black.get_future_imports(node))
        node = black.lib2to3_parse(
            "from __future__ import unicode_literals as _lol, print"
        )
        self.assertEqual({"unicode_literals", "print"}, black.get_future_imports(node))

    @pytest.mark.incompatible_with_mypyc
    def test_debug_visitor(self) -> None:
        source, _ = read_data("miscellaneous", "debug_visitor")
        expected, _ = read_data("miscellaneous", "debug_visitor.out")
        out_lines = []
        err_lines = []

        def out(msg: str, **kwargs: Any) -> None:
            out_lines.append(msg)

        def err(msg: str, **kwargs: Any) -> None:
            err_lines.append(msg)

        with patch("black.debug.out", out):
            DebugVisitor.show(source)
        actual = "\n".join(out_lines) + "\n"
        log_name = ""
        if expected != actual:
            log_name = black.dump_to_file(*out_lines)
        self.assertEqual(
            expected,
            actual,
            f"AST print out is different. Actual version dumped to {log_name}",
        )

    def test_format_file_contents(self) -> None:
        mode = DEFAULT_MODE
        empty = ""
        with self.assertRaises(black.NothingChanged):
            black.format_file_contents(empty, mode=mode, fast=False)
        just_nl = "\n"
        with self.assertRaises(black.NothingChanged):
            black.format_file_contents(just_nl, mode=mode, fast=False)
        same = "j = [1, 2, 3]\n"
        with self.assertRaises(black.NothingChanged):
            black.format_file_contents(same, mode=mode, fast=False)
        different = "j = [1,2,3]"
        expected = same
        actual = black.format_file_contents(different, mode=mode, fast=False)
        self.assertEqual(expected, actual)
        invalid = "return if you can"
        with self.assertRaises(black.InvalidInput) as e:
            black.format_file_contents(invalid, mode=mode, fast=False)
        self.assertEqual(
            str(e.exception),
            "cannot parse: 1:7\n"
            "    return if you can\n"
            "          ^\n"
            "ParseError: bad input",
        )
        just_crlf = "\r\n"
        with self.assertRaises(black.NothingChanged):
            black.format_file_contents(just_crlf, mode=mode, fast=False)
        just_whitespace_nl = "\n\t\n \n\t \n \t\n\n"
        actual = black.format_file_contents(just_whitespace_nl, mode=mode, fast=False)
        self.assertEqual("\n", actual)
        just_whitespace_crlf = "\r\n\t\r\n \r\n\t \r\n \t\r\n\r\n"
        actual = black.format_file_contents(just_whitespace_crlf, mode=mode, fast=False)
        self.assertEqual("\r\n", actual)

    def test_endmarker(self) -> None:
        n = black.lib2to3_parse("\n")
        self.assertEqual(n.type, black.syms.file_input)
        self.assertEqual(len(n.children), 1)
        self.assertEqual(n.children[0].type, black.token.ENDMARKER)

    @patch("tests.conftest.PRINT_FULL_TREE", True)
    @patch("tests.conftest.PRINT_TREE_DIFF", False)
    @pytest.mark.incompatible_with_mypyc
    def test_assertFormatEqual_print_full_tree(self) -> None:
        out_lines = []
        err_lines = []

        def out(msg: str, **kwargs: Any) -> None:
            out_lines.append(msg)

        def err(msg: str, **kwargs: Any) -> None:
            err_lines.append(msg)

        with patch("black.output._out", out), patch("black.output._err", err):
            with self.assertRaises(AssertionError):
                self.assertFormatEqual("j = [1, 2, 3]", "j = [1, 2, 3,]")

        out_str = "".join(out_lines)
        self.assertIn("Expected tree:", out_str)
        self.assertIn("Actual tree:", out_str)
        self.assertEqual("".join(err_lines), "")

    @patch("tests.conftest.PRINT_FULL_TREE", False)
    @patch("tests.conftest.PRINT_TREE_DIFF", True)
    @pytest.mark.incompatible_with_mypyc
    def test_assertFormatEqual_print_tree_diff(self) -> None:
        out_lines = []
        err_lines = []

        def out(msg: str, **kwargs: Any) -> None:
            out_lines.append(msg)

        def err(msg: str, **kwargs: Any) -> None:
            err_lines.append(msg)

        with patch("black.output._out", out), patch("black.output._err", err):
            with self.assertRaises(AssertionError):
                self.assertFormatEqual("j = [1, 2, 3]\n", "j = [1, 2, 3,]\n")

        out_str = "".join(out_lines)
        self.assertIn("Tree Diff:", out_str)
        self.assertIn("+          COMMA", out_str)
        self.assertIn("+ ','", out_str)
        self.assertEqual("".join(err_lines), "")

    @event_loop()
    @patch("concurrent.futures.ProcessPoolExecutor", MagicMock(side_effect=OSError))
    def test_works_in_mono_process_only_environment(self) -> None:
        with cache_dir() as workspace:
            for f in [
                (workspace / "one.py").resolve(),
                (workspace / "two.py").resolve(),
            ]:
                f.write_text('print("hello")\n', encoding="utf-8")
            self.invokeBlack([str(workspace)])

    @event_loop()
    def test_invalid_black_num_workers(self) -> None:
        for workers in ["abc", "0", "-1"]:
            with (
                cache_dir() as workspace,
                patch.dict(os.environ, {"BLACK_NUM_WORKERS": workers}),
            ):
                for f in [
                    (workspace / "one.py").resolve(),
                    (workspace / "two.py").resolve(),
                ]:
                    f.write_text('print("hello")\n', encoding="utf-8")

                result = BlackRunner().invoke(black.main, [str(workspace)])

            assert result.exit_code == 2
            assert result.exception is not None
            assert "BLACK_NUM_WORKERS" in result.stderr
            assert "Traceback" not in result.stderr

    @event_loop()
    def test_check_diff_use_together(self) -> None:
        with cache_dir():
            # Files which will be reformatted.
            src1 = get_case_path("miscellaneous", "string_quotes")
            self.invokeBlack([str(src1), "--diff", "--check"], exit_code=1)
            # Files which will not be reformatted.
            src2 = get_case_path("cases", "composition")
            self.invokeBlack([str(src2), "--diff", "--check"])
            # Multi file command.
            self.invokeBlack([str(src1), str(src2), "--diff", "--check"], exit_code=1)

    def test_no_src_fails(self) -> None:
        with cache_dir():
            self.invokeBlack([], exit_code=1)

    def test_src_and_code_fails(self) -> None:
        with cache_dir():
            self.invokeBlack([".", "-c", "0"], exit_code=1)

    def test_broken_symlink(self) -> None:
        with cache_dir() as workspace:
            symlink = workspace / "broken_link.py"
            try:
                symlink.symlink_to("nonexistent.py")
            except (OSError, NotImplementedError) as e:
                self.skipTest(f"Can't create symlinks: {e}")
            self.invokeBlack([str(workspace.resolve())])

    def test_single_file_force_pyi(self) -> None:
        pyi_mode = replace(DEFAULT_MODE, is_pyi=True)
        contents, expected = read_data("miscellaneous", "force_pyi")
        with cache_dir() as workspace:
            path = (workspace / "file.py").resolve()
            path.write_text(contents, encoding="utf-8")
            self.invokeBlack([str(path), "--pyi"])
            actual = path.read_text(encoding="utf-8")
            # verify cache with --pyi is separate
            pyi_cache = black.Cache.read(pyi_mode, workspace)
            assert not pyi_cache.is_changed(path)
            normal_cache = black.Cache.read(DEFAULT_MODE, workspace)
            assert normal_cache.is_changed(path)
        self.assertFormatEqual(expected, actual)
        black.assert_equivalent(contents, actual)
        black.assert_stable(contents, actual, pyi_mode)

    @event_loop()
    def test_multi_file_force_pyi(self) -> None:
        reg_mode = DEFAULT_MODE
        pyi_mode = replace(DEFAULT_MODE, is_pyi=True)
        contents, expected = read_data("miscellaneous", "force_pyi")
        with cache_dir() as workspace:
            paths = [
                (workspace / "file1.py").resolve(),
                (workspace / "file2.py").resolve(),
            ]
            for path in paths:
                path.write_text(contents, encoding="utf-8")
            self.invokeBlack([str(p) for p in paths] + ["--pyi"])
            for path in paths:
                actual = path.read_text(encoding="utf-8")
                self.assertEqual(actual, expected)
            # verify cache with --pyi is separate
            pyi_cache = black.Cache.read(pyi_mode, workspace)
            normal_cache = black.Cache.read(reg_mode, workspace)
            for path in paths:
                assert not pyi_cache.is_changed(path)
                assert normal_cache.is_changed(path)

    def test_pipe_force_pyi(self) -> None:
        source, expected = read_data("miscellaneous", "force_pyi")
        result = BlackRunner().invoke(
            black.main, ["-", "-q", "--pyi"], input=BytesIO(source.encode("utf-8"))
        )
        self.assertEqual(result.exit_code, 0)
        actual = result.output
        self.assertFormatEqual(actual, expected)

    def test_single_file_force_py36(self) -> None:
        reg_mode = DEFAULT_MODE
        py36_mode = replace(DEFAULT_MODE, target_versions=PY36_VERSIONS)
        source, expected = read_data("miscellaneous", "force_py36")
        with cache_dir() as workspace:
            path = (workspace / "file.py").resolve()
            path.write_text(source, encoding="utf-8")
            self.invokeBlack([str(path), *PY36_ARGS])
            actual = path.read_text(encoding="utf-8")
            # verify cache with --target-version is separate
            py36_cache = black.Cache.read(py36_mode, workspace)
            assert not py36_cache.is_changed(path)
            normal_cache = black.Cache.read(reg_mode, workspace)
            assert normal_cache.is_changed(path)
        self.assertEqual(actual, expected)

    @event_loop()
    def test_multi_file_force_py36(self) -> None:
        reg_mode = DEFAULT_MODE
        py36_mode = replace(DEFAULT_MODE, target_versions=PY36_VERSIONS)
        source, expected = read_data("miscellaneous", "force_py36")
        with cache_dir() as workspace:
            paths = [
                (workspace / "file1.py").resolve(),
                (workspace / "file2.py").resolve(),
            ]
            for path in paths:
                path.write_text(source, encoding="utf-8")
            self.invokeBlack([str(p) for p in paths] + PY36_ARGS)
            for path in paths:
                actual = path.read_text(encoding="utf-8")
                self.assertEqual(actual, expected)
            # verify cache with --target-version is separate
            pyi_cache = black.Cache.read(py36_mode, workspace)
            normal_cache = black.Cache.read(reg_mode, workspace)
            for path in paths:
                assert not pyi_cache.is_changed(path)
                assert normal_cache.is_changed(path)

    def test_pipe_force_py36(self) -> None:
        source, expected = read_data("miscellaneous", "force_py36")
        result = BlackRunner().invoke(
            black.main,
            ["-", "-q", "--target-version=py36"],
            input=BytesIO(source.encode("utf-8")),
        )
        self.assertEqual(result.exit_code, 0)
        actual = result.output
        self.assertFormatEqual(actual, expected)

    @pytest.mark.incompatible_with_mypyc
    def test_reformat_one_with_stdin(self) -> None:
        with patch(
            "black.format_stdin_to_stdout",
            return_value=lambda *args, **kwargs: black.Changed.YES,
        ) as fsts:
            report = MagicMock()
            path = Path("-")
            black.reformat_one(
                path,
                fast=True,
                write_back=black.WriteBack.YES,
                mode=DEFAULT_MODE,
                report=report,
            )
            fsts.assert_called_once()
            report.done.assert_called_with(path, black.Changed.YES)

    @pytest.mark.incompatible_with_mypyc
    def test_reformat_one_with_stdin_filename(self) -> None:
        with patch(
            "black.format_stdin_to_stdout",
            return_value=lambda *args, **kwargs: black.Changed.YES,
        ) as fsts:
            report = MagicMock()
            p = "foo.py"
            path = Path(f"__BLACK_STDIN_FILENAME__{p}")
            expected = Path(p)
            black.reformat_one(
                path,
                fast=True,
                write_back=black.WriteBack.YES,
                mode=DEFAULT_MODE,
                report=report,
            )
            fsts.assert_called_once_with(
                fast=True, write_back=black.WriteBack.YES, mode=DEFAULT_MODE, lines=()
            )
            # __BLACK_STDIN_FILENAME__ should have been stripped
            report.done.assert_called_with(expected, black.Changed.YES)

    @pytest.mark.incompatible_with_mypyc
    def test_reformat_one_with_stdin_filename_pyi(self) -> None:
        with patch(
            "black.format_stdin_to_stdout",
            return_value=lambda *args, **kwargs: black.Changed.YES,
        ) as fsts:
            report = MagicMock()
            p = "foo.pyi"
            path = Path(f"__BLACK_STDIN_FILENAME__{p}")
            expected = Path(p)
            black.reformat_one(
                path,
                fast=True,
                write_back=black.WriteBack.YES,
                mode=DEFAULT_MODE,
                report=report,
            )
            fsts.assert_called_once_with(
                fast=True,
                write_back=black.WriteBack.YES,
                mode=replace(DEFAULT_MODE, is_pyi=True),
                lines=(),
            )
            # __BLACK_STDIN_FILENAME__ should have been stripped
            report.done.assert_called_with(expected, black.Changed.YES)

    @pytest.mark.incompatible_with_mypyc
    def test_reformat_one_with_stdin_filename_ipynb(self) -> None:
        with patch(
            "black.format_stdin_to_stdout",
            return_value=lambda *args, **kwargs: black.Changed.YES,
        ) as fsts:
            report = MagicMock()
            p = "foo.ipynb"
            path = Path(f"__BLACK_STDIN_FILENAME__{p}")
            expected = Path(p)
            black.reformat_one(
                path,
                fast=True,
                write_back=black.WriteBack.YES,
                mode=DEFAULT_MODE,
                report=report,
            )
            fsts.assert_called_once_with(
                fast=True,
                write_back=black.WriteBack.YES,
                mode=replace(DEFAULT_MODE, is_ipynb=True),
                lines=(),
            )
            # __BLACK_STDIN_FILENAME__ should have been stripped
            report.done.assert_called_with(expected, black.Changed.YES)

    @pytest.mark.incompatible_with_mypyc
    def test_reformat_one_with_stdin_and_existing_path(self) -> None:
        with patch(
            "black.format_stdin_to_stdout",
            return_value=lambda *args, **kwargs: black.Changed.YES,
        ) as fsts:
            report = MagicMock()
            # Even with an existing file, since we are forcing stdin, black
            # should output to stdout and not modify the file inplace
            p = THIS_DIR / "data" / "cases" / "collections.py"
            # Make sure is_file actually returns True
            self.assertTrue(p.is_file())
            path = Path(f"__BLACK_STDIN_FILENAME__{p}")
            expected = Path(p)
            black.reformat_one(
                path,
                fast=True,
                write_back=black.WriteBack.YES,
                mode=DEFAULT_MODE,
                report=report,
            )
            fsts.assert_called_once()
            # __BLACK_STDIN_FILENAME__ should have been stripped
            report.done.assert_called_with(expected, black.Changed.YES)

    def test_reformat_one_with_stdin_empty(self) -> None:
        cases = [
            ("", ""),
            ("\n", "\n"),
            ("\r\n", "\r\n"),
            (" \t", ""),
            (" \t\n\t ", "\n"),
            (" \t\r\n\t ", "\r\n"),
        ]

        def _new_wrapper(
            output: io.StringIO, io_TextIOWrapper: type[io.TextIOWrapper]
        ) -> Callable[[Any, Any], io.StringIO | io.TextIOWrapper]:
            def get_output(*args: Any, **kwargs: Any) -> io.StringIO | io.TextIOWrapper:
                if args == (sys.stdout.buffer,):
                    # It's `format_stdin_to_stdout()` calling `io.TextIOWrapper()`,
                    # return our mock object.
                    return output
                # It's something else (i.e. `decode_bytes()`) calling
                # `io.TextIOWrapper()`, pass through to the original implementation.
                # See discussion in https://github.com/psf/black/pull/2489
                return io_TextIOWrapper(*args, **kwargs)

            return get_output

        for content, expected in cases:
            output = io.StringIO()
            io_TextIOWrapper = io.TextIOWrapper

            with patch("io.TextIOWrapper", _new_wrapper(output, io_TextIOWrapper)):
                try:
                    black.format_stdin_to_stdout(
                        fast=True,
                        content=content,
                        write_back=black.WriteBack.YES,
                        mode=DEFAULT_MODE,
                    )
                except io.UnsupportedOperation:
                    pass  # StringIO does not support detach
                assert (
                    output.getvalue() == expected
                ), f"incorrect formatting of {repr(content)}"

    def test_format_stdin_to_stdout_without_buffer(self) -> None:
        # Text streams aren't required to expose `.buffer` (e.g. ipykernel's
        # OutStream in Jupyter), see #2516.
        src = "print ( 'hello' )"
        for write_back, expected in (
            (black.WriteBack.YES, 'print("hello")\n'),
            (black.WriteBack.CHECK, ""),
            (black.WriteBack.NO, ""),
        ):
            output = io.StringIO()
            assert not hasattr(output, "buffer")
            with patch("sys.stdout", output):
                changed = black.format_stdin_to_stdout(
                    fast=True, content=src, write_back=write_back, mode=DEFAULT_MODE
                )
            self.assertTrue(changed)
            self.assertEqual(output.getvalue(), expected)
            self.assertFalse(output.closed)

        for write_back in (black.WriteBack.DIFF, black.WriteBack.COLOR_DIFF):
            output = io.StringIO()
            with patch("sys.stdout", output):
                black.format_stdin_to_stdout(
                    fast=True, content=src, write_back=write_back, mode=DEFAULT_MODE
                )
            actual = unstyle(output.getvalue())
            self.assertIn("-print ( 'hello' )\n", actual)
            self.assertIn('+print("hello")\n', actual)
            self.assertFalse(output.closed)

    def test_reformat_code_without_stdout_buffer(self) -> None:
        output = io.StringIO()
        report = MagicMock()
        with patch("sys.stdout", output):
            black.reformat_code(
                "x = ( 1 )",
                fast=True,
                write_back=black.WriteBack.YES,
                mode=DEFAULT_MODE,
                report=report,
            )
        self.assertEqual(output.getvalue(), "x = 1\n")
        report.failed.assert_not_called()

    def test_format_file_in_place_diff_without_stdout_buffer(self) -> None:
        for nl in ("\n", "\r\n"):
            with TemporaryDirectory() as workspace:
                test_file = Path(workspace) / "test.py"
                test_file.write_bytes(f"x = ( 1 ){nl}".encode())
                output = io.StringIO(newline="")
                with patch("sys.stdout", output):
                    changed = black.format_file_in_place(
                        test_file,
                        fast=True,
                        mode=DEFAULT_MODE,
                        write_back=black.WriteBack.DIFF,
                    )
                self.assertTrue(changed)
                actual = output.getvalue()
                self.assertIn(f"-x = ( 1 ){nl}", actual)
                self.assertIn(f"+x = 1{nl}", actual)
                if nl == "\n":
                    self.assertNotIn("\r\n", actual)
                self.assertFalse(output.closed)
                # The file itself is left untouched.
                self.assertEqual(test_file.read_bytes(), f"x = ( 1 ){nl}".encode())

    def test_cli_unstable(self) -> None:
        self.invokeBlack(["--unstable", "-c", "0"], exit_code=0)
        self.invokeBlack(["--preview", "-c", "0"], exit_code=0)
        # Must also pass --preview
        self.invokeBlack(
            ["--enable-unstable-feature", "string_processing", "-c", "0"], exit_code=1
        )
        self.invokeBlack(
            ["--preview", "--enable-unstable-feature", "string_processing", "-c", "0"],
            exit_code=0,
        )
        self.invokeBlack(
            ["--unstable", "--enable-unstable-feature", "string_processing", "-c", "0"],
            exit_code=0,
        )

    def test_invalid_cli_regex(self) -> None:
        for option in ["--include", "--exclude", "--extend-exclude", "--force-exclude"]:
            self.invokeBlack(["-", option, "**()(!!*)"], exit_code=2)

    def test_required_version_matches_version(self) -> None:
        self.invokeBlack(
            ["--required-version", black.__version__, "-c", "0"],
            exit_code=0,
            ignore_config=True,
        )

    def test_required_version_matches_partial_version(self) -> None:
        self.invokeBlack(
            ["--required-version", black.__version__.split(".")[0], "-c", "0"],
            exit_code=0,
            ignore_config=True,
        )

    def test_required_version_does_not_match_on_minor_version(self) -> None:
        self.invokeBlack(
            ["--required-version", black.__version__.split(".")[0] + ".999", "-c", "0"],
            exit_code=1,
            ignore_config=True,
        )

    def test_required_version_does_not_match_version(self) -> None:
        result = BlackRunner().invoke(
            black.main,
            ["--required-version", "20.99b", "-c", "0"],
        )
        self.assertEqual(result.exit_code, 1)
        self.assertIn("required version", result.stderr)

    def test_preserves_line_endings(self) -> None:
        with TemporaryDirectory() as workspace:
            test_file = Path(workspace) / "test.py"
            for nl in ["\n", "\r\n"]:
                contents = nl.join(["def f(  ):", "    pass"])
                test_file.write_bytes(contents.encode())
                ff(test_file, write_back=black.WriteBack.YES)
                updated_contents: bytes = test_file.read_bytes()
                self.assertIn(nl.encode(), updated_contents)
                if nl == "\n":
                    self.assertNotIn(b"\r\n", updated_contents)

    def test_preserves_line_endings_via_stdin(self) -> None:
        for nl in ["\n", "\r\n"]:
            contents = nl.join(["def f(  ):", "    pass"])
            runner = BlackRunner()
            result = runner.invoke(
                black.main, ["-", "--fast"], input=BytesIO(contents.encode("utf-8"))
            )
            self.assertEqual(result.exit_code, 0)
            output = result.stdout_bytes
            self.assertIn(nl.encode("utf-8"), output)
            if nl == "\n":
                self.assertNotIn(b"\r\n", output)

    def test_preserves_line_endings_via_stdin_when_echoing_the_source(self) -> None:
        # Black writes the source back to stdout when it cannot format it, so a
        # formatting pipeline does not lose the file. That happens through the same
        # trailing-newline fixup as a successful run, which must add "\n" and not
        # the detected "\r\n" (the stream translates "\n" itself).
        contents = b"def f(:\r\n    pass"
        result = BlackRunner().invoke(black.main, ["-"], input=BytesIO(contents))
        self.assertEqual(result.exit_code, 123)
        self.assertEqual(result.stdout_bytes, contents + b"\r\n")

    def test_force_excluded_stdin_is_echoed_unchanged(self) -> None:
        # Content passed through stdin for a file that `--force-exclude` excludes is
        # written back byte for byte, whatever its line endings or encoding.
        args = [
            "--config",
            str(THIS_DIR / "empty.toml"),
            "--force-exclude",
            r"excluded\.py",
            "--stdin-filename",
            "excluded.py",
        ]
        for contents in (
            b"x  =  1\ny = 2\n",
            b"x  =  1\r\ny = 2\r\n",
            b"# -*- coding: latin-1 -*-\ns  =  '\xe9t\xe9'\n",
        ):
            runner = BlackRunner()
            result = runner.invoke(black.main, [*args, "-"], input=BytesIO(contents))
            self.assertEqual(result.exit_code, 0, result.stderr_bytes)
            self.assertEqual(result.stdout_bytes, contents)

        # Like an unchanged file, an excluded one produces no output when checking.
        for options in (["--check"], ["--diff"], ["--check", "--diff"]):
            runner = BlackRunner()
            result = runner.invoke(
                black.main,
                [*args, *options, "-"],
                input=BytesIO(b"x  =  1\n"),
            )
            self.assertEqual(result.exit_code, 0, result.stderr_bytes)
            self.assertEqual(result.stdout_bytes, b"")

    def test_normalize_line_endings(self) -> None:
        with TemporaryDirectory() as workspace:
            test_file = Path(workspace) / "test.py"
            for data, expected in (
                (b"c\r\nc\n ", b"c\r\nc\r\n"),
                (b"l\nl\r\n ", b"l\nl\n"),
            ):
                test_file.write_bytes(data)
                ff(test_file, write_back=black.WriteBack.YES)
                self.assertEqual(test_file.read_bytes(), expected)

    def test_root_logger_not_used_directly(self) -> None:
        def fail(*args: Any, **kwargs: Any) -> None:
            self.fail("Record created with root logger")

        with patch.multiple(
            logging.root,
            debug=fail,
            info=fail,
            warning=fail,
            error=fail,
            critical=fail,
            log=fail,
        ):
            ff(THIS_DIR / "util.py")

    def test_invalid_config_return_code(self) -> None:
        tmp_file = Path(black.dump_to_file())
        try:
            tmp_config = Path(black.dump_to_file())
            tmp_config.unlink()
            args = ["--config", str(tmp_config), str(tmp_file)]
            self.invokeBlack(args, exit_code=2, ignore_config=False)
        finally:
            tmp_file.unlink()

    def test_parse_pyproject_toml(self) -> None:
        test_toml_file = THIS_DIR / "test.toml"
        config = black.parse_pyproject_toml(str(test_toml_file))
        self.assertEqual(config["verbose"], 1)
        self.assertEqual(config["check"], "no")
        self.assertEqual(config["diff"], "y")
        self.assertEqual(config["color"], True)
        self.assertEqual(config["line_length"], 79)
        self.assertEqual(config["target_version"], ["py36", "py37", "py38"])
        self.assertEqual(config["python_cell_magics"], ["custom1", "custom2"])
        self.assertEqual(config["exclude"], r"\.pyi?$")
        self.assertEqual(config["include"], r"\.py?$")

    def test_cli_rejects_non_table_config(self) -> None:
        values = ('["--line-length", "88"]', '"line-length = 88"', "88", "false")
        configs = [(f"[tool]\nblack = {value}\n", "tool.black") for value in values]
        configs.append(("tool = 42\n", "tool"))
        configs.append(("project = 42\n\n[tool.black]\nline-length = 88\n", "project"))
        for contents, key in configs:
            for explicit_config in (True, False):
                with self.subTest(contents=contents, explicit_config=explicit_config):
                    with TemporaryDirectory() as workspace:
                        root = Path(workspace)
                        (root / ".git").mkdir()
                        config = root / "pyproject.toml"
                        config.write_text(contents, encoding="utf-8")
                        source = root / "example.py"
                        source.write_text("x=1\n", encoding="utf-8")
                        args = [str(source)]
                        if explicit_config:
                            args = ["--config", str(config), *args]

                        result = BlackRunner().invoke(
                            black.main, args, catch_exceptions=False
                        )

                        assert result.exit_code == 1
                        assert "Error reading configuration file" in result.stderr
                        assert f"Config key {key} must be a table" in result.stderr
                        assert source.read_text(encoding="utf-8") == "x=1\n"

    def test_cli_skips_non_table_tool_during_config_discovery(self) -> None:
        with TemporaryDirectory() as workspace, change_directory(Path(workspace)):
            Path("pyproject.toml").write_text(
                "[tool.black]\nskip-string-normalization = true\n", encoding="utf-8"
            )
            child = Path("child")
            child.mkdir()
            (child / "pyproject.toml").write_text('tool = "black"\n', encoding="utf-8")
            source = child / "example.py"
            source.write_text("value='hello'\n", encoding="utf-8")

            result = BlackRunner().invoke(
                black.main, [str(source)], catch_exceptions=False
            )

            assert result.exit_code == 0
            assert source.read_text(encoding="utf-8") == "value = 'hello'\n"

    def test_cli_rejects_malformed_pyproject_toml_without_traceback(self) -> None:
        cases: list[tuple[str, bytes]] = [
            ("malformed_black", b"[tool.black\nline-length = 88\n"),
            ("malformed_project", b'[project\nname = "example"\n'),
            ("invalid_utf8", b"# \xff\n"),
        ]
        for label, content in cases:
            for explicit_config in (False, True):
                with (
                    self.subTest(label=label, explicit_config=explicit_config),
                    TemporaryDirectory() as workspace,
                ):
                    root = Path(workspace)
                    config = root / "pyproject.toml"
                    config.write_bytes(content)
                    source = root / "example.py"
                    source.write_text("x=1\n", encoding="utf-8")
                    args = ["--check", str(source)]
                    if explicit_config:
                        args = ["--config", str(config), *args]

                    result = BlackRunner().invoke(
                        black.main, args, catch_exceptions=False
                    )

                    assert result.exit_code == 1
                    assert "Error reading configuration file:" in result.stderr
                    assert "Traceback" not in result.stderr
                    assert source.read_text(encoding="utf-8") == "x=1\n"

    def test_cli_with_explicit_valid_config_ignores_malformed_project_toml(
        self,
    ) -> None:
        with TemporaryDirectory() as workspace:
            root = Path(workspace)
            (root / "pyproject.toml").write_text(
                "[tool.black\nline-length = 88\n", encoding="utf-8"
            )
            valid_config = root / "valid.toml"
            valid_config.write_text(
                "[tool.black]\nline-length = 88\n", encoding="utf-8"
            )
            source = root / "example.py"
            source.write_text("x = 1\n", encoding="utf-8")

            result = BlackRunner().invoke(
                black.main,
                ["--config", str(valid_config), "--check", str(source)],
                catch_exceptions=False,
            )

            assert result.exit_code == 0

    def test_spellcheck_pyproject_toml(self) -> None:
        test_toml_file = THIS_DIR / "data" / "incorrect_spelling.toml"
        result = BlackRunner().invoke(
            black.main,
            [
                "--code=print('hello world')",
                "--verbose",
                f"--config={str(test_toml_file)}",
            ],
        )

        assert (
            r"Invalid config keys detected: 'ine_length', 'target_ersion' (in"
            rf" {test_toml_file})" in result.stderr
        )

    def test_parse_pyproject_toml_project_metadata(self) -> None:
        for test_toml, expected in [
            ("only_black_pyproject.toml", ["py310"]),
            ("only_metadata_pyproject.toml", ["py37", "py38", "py39", "py310"]),
            ("neither_pyproject.toml", None),
            ("both_pyproject.toml", ["py310"]),
        ]:
            test_toml_file = THIS_DIR / "data" / "project_metadata" / test_toml
            config = black.parse_pyproject_toml(str(test_toml_file))
            self.assertEqual(config.get("target_version"), expected)

    def test_infer_target_version(self) -> None:
        for version, expected in [
            ("3.6", [TargetVersion.PY36]),
            ("3.11.0rc1", [TargetVersion.PY311]),
            (
                ">=3.10",
                [
                    TargetVersion.PY310,
                    TargetVersion.PY311,
                    TargetVersion.PY312,
                    TargetVersion.PY313,
                    TargetVersion.PY314,
                    TargetVersion.PY315,
                ],
            ),
            (
                ">=3.10.6",
                [
                    TargetVersion.PY310,
                    TargetVersion.PY311,
                    TargetVersion.PY312,
                    TargetVersion.PY313,
                    TargetVersion.PY314,
                    TargetVersion.PY315,
                ],
            ),
            ("<3.6", [TargetVersion.PY33, TargetVersion.PY34, TargetVersion.PY35]),
            (">3.7,<3.10", [TargetVersion.PY38, TargetVersion.PY39]),
            (
                ">3.7,!=3.8,!=3.9",
                [
                    TargetVersion.PY310,
                    TargetVersion.PY311,
                    TargetVersion.PY312,
                    TargetVersion.PY313,
                    TargetVersion.PY314,
                    TargetVersion.PY315,
                ],
            ),
            (
                "> 3.9.4, != 3.10.3",
                [
                    TargetVersion.PY39,
                    TargetVersion.PY310,
                    TargetVersion.PY311,
                    TargetVersion.PY312,
                    TargetVersion.PY313,
                    TargetVersion.PY314,
                    TargetVersion.PY315,
                ],
            ),
            (
                "!=3.3,!=3.4",
                [
                    TargetVersion.PY35,
                    TargetVersion.PY36,
                    TargetVersion.PY37,
                    TargetVersion.PY38,
                    TargetVersion.PY39,
                    TargetVersion.PY310,
                    TargetVersion.PY311,
                    TargetVersion.PY312,
                    TargetVersion.PY313,
                    TargetVersion.PY314,
                    TargetVersion.PY315,
                ],
            ),
            (
                "==3.*",
                [
                    TargetVersion.PY33,
                    TargetVersion.PY34,
                    TargetVersion.PY35,
                    TargetVersion.PY36,
                    TargetVersion.PY37,
                    TargetVersion.PY38,
                    TargetVersion.PY39,
                    TargetVersion.PY310,
                    TargetVersion.PY311,
                    TargetVersion.PY312,
                    TargetVersion.PY313,
                    TargetVersion.PY314,
                    TargetVersion.PY315,
                ],
            ),
            ("==3.8.*", [TargetVersion.PY38]),
            (None, None),
            ("", None),
            ("invalid", None),
            ("==invalid", None),
            (">3.9,!=invalid", None),
            ("3", None),
            ("3.2", None),
            ("2.7.18", None),
            ("==2.7", None),
            (">3.10,<3.11", None),
        ]:
            test_toml = {"project": {"requires-python": version}}
            result = black.files.infer_target_version(test_toml)
            self.assertEqual(result, expected)

    def test_read_pyproject_toml(self) -> None:
        test_toml_file = THIS_DIR / "test.toml"
        fake_ctx = FakeContext()
        black.read_pyproject_toml(fake_ctx, None, str(test_toml_file))
        config = fake_ctx.default_map
        self.assertEqual(config["verbose"], "1")
        self.assertEqual(config["check"], "no")
        self.assertEqual(config["diff"], "y")
        self.assertEqual(config["color"], "True")
        self.assertEqual(config["line_length"], "79")
        self.assertEqual(config["target_version"], ["py36", "py37", "py38"])
        self.assertEqual(config["exclude"], r"\.pyi?$")
        self.assertEqual(config["include"], r"\.py?$")

    def test_read_pyproject_toml_rejects_non_string_regex_configs(self) -> None:
        for config_key, option_name in [
            ("include", "include"),
            ("force-exclude", "force-exclude"),
        ]:
            with self.subTest(config_key=config_key):
                with TemporaryDirectory() as workspace:
                    config = Path(workspace) / "pyproject.toml"
                    config.write_text(
                        f'[tool.black]\n{config_key} = ["not", "a", "regex"]\n',
                        encoding="utf-8",
                    )

                    fake_ctx = FakeContext()
                    with pytest.raises(click.BadOptionUsage) as exc_info:
                        black.read_pyproject_toml(fake_ctx, None, str(config))

                    assert exc_info.value.option_name == option_name
                    assert "must be a string" in exc_info.value.message

    def test_cli_rejects_non_string_pyproject_regex_configs(self) -> None:
        for config_key in ["include", "force-exclude"]:
            with self.subTest(config_key=config_key):
                with TemporaryDirectory() as workspace:
                    config = Path(workspace) / "pyproject.toml"
                    config.write_text(
                        f'[tool.black]\n{config_key} = ["not", "a", "regex"]\n',
                        encoding="utf-8",
                    )

                    result = BlackRunner().invoke(
                        black.main, ["--config", str(config), "--code", "print(1)"]
                    )

                    assert result.exit_code == 2
                    assert f"Config key {config_key} must be a string" in result.stderr

    def test_read_pyproject_toml_from_stdin(self) -> None:
        with TemporaryDirectory() as workspace:
            root = Path(workspace)

            src_dir = root / "src"
            src_dir.mkdir()

            src_pyproject = src_dir / "pyproject.toml"
            src_pyproject.touch()

            test_toml_content = (THIS_DIR / "test.toml").read_text(encoding="utf-8")
            src_pyproject.write_text(test_toml_content, encoding="utf-8")

            src_python = src_dir / "foo.py"
            src_python.touch()

            fake_ctx = FakeContext()
            fake_ctx.params["src"] = ("-",)
            fake_ctx.params["stdin_filename"] = str(src_python)

            with change_directory(root):
                black.read_pyproject_toml(fake_ctx, None, None)

            config = fake_ctx.default_map
            self.assertEqual(config["verbose"], "1")
            self.assertEqual(config["check"], "no")
            self.assertEqual(config["diff"], "y")
            self.assertEqual(config["color"], "True")
            self.assertEqual(config["line_length"], "79")
            self.assertEqual(config["target_version"], ["py36", "py37", "py38"])
            self.assertEqual(config["exclude"], r"\.pyi?$")
            self.assertEqual(config["include"], r"\.py?$")

    @pytest.mark.incompatible_with_mypyc
    def test_find_project_root(self) -> None:
        with TemporaryDirectory() as workspace:
            root = Path(workspace)
            test_dir = root / "test"
            test_dir.mkdir()

            src_dir = root / "src"
            src_dir.mkdir()

            root_pyproject = root / "pyproject.toml"
            root_pyproject.write_text("[tool.black]", encoding="utf-8")
            src_pyproject = src_dir / "pyproject.toml"
            src_pyproject.write_text("[tool.black]", encoding="utf-8")
            src_python = src_dir / "foo.py"
            src_python.touch()

            self.assertEqual(
                black.find_project_root((src_dir, test_dir)),
                (root.resolve(), "pyproject.toml"),
            )
            self.assertEqual(
                black.find_project_root((src_dir,)),
                (src_dir.resolve(), "pyproject.toml"),
            )
            self.assertEqual(
                black.find_project_root((src_python,)),
                (src_dir.resolve(), "pyproject.toml"),
            )

            with change_directory(test_dir):
                self.assertEqual(
                    black.find_project_root(("-",), stdin_filename="../src/a.py"),
                    (src_dir.resolve(), "pyproject.toml"),
                )

            src_sub = src_dir / "sub"
            src_sub.mkdir()

            src_sub_pyproject = src_sub / "pyproject.toml"
            src_sub_pyproject.touch()  # empty

            src_sub_python = src_sub / "bar.py"

            # we skip src_sub_pyproject since it is missing the [tool.black] section
            self.assertEqual(
                black.find_project_root((src_sub_python,)),
                (src_dir.resolve(), "pyproject.toml"),
            )

    @pytest.mark.incompatible_with_mypyc
    def test_find_project_root_no_common_parent(self) -> None:
        # Absolute vs relative paths share no parents on any platform. That is
        # the same empty-intersection situation as C:\... and D:\... on Windows.
        cases: list[tuple[str, ...]] = [("/work/app/a.py", "tmp/b.py")]
        if sys.platform == "win32":
            cases.append((r"C:\work\app\a.py", r"D:\tmp\b.py"))

        for srcs in cases:
            parents = [set(Path(src).parents) for src in srcs]
            self.assertFalse(set.intersection(*parents))
            with self.subTest(srcs=srcs):
                self.assertEqual(
                    black.files._find_project_root_cached(srcs), (None, None)
                )

        if sys.platform == "win32":
            self.assertEqual(
                black.find_project_root((r"C:\work\app\a.py", r"D:\tmp\b.py")),
                (None, None),
            )

    def test_is_filesystem_root(self) -> None:
        root = Path("/").resolve()
        self.assertTrue(black.files.is_filesystem_root(root))
        self.assertTrue(black.files.is_filesystem_root(Path("/")))
        with TemporaryDirectory() as workspace:
            self.assertFalse(black.files.is_filesystem_root(Path(workspace)))
            self.assertFalse(
                black.files.is_filesystem_root(Path(workspace) / "file.py")
            )

    @pytest.mark.incompatible_with_mypyc
    def test_is_filesystem_root_error_handling(self) -> None:
        with patch.object(Path, "resolve", side_effect=OSError("permission denied")):
            self.assertFalse(black.files.is_filesystem_root(Path("/")))
        with patch.object(Path, "resolve", side_effect=RuntimeError("symlink loop")):
            self.assertFalse(black.files.is_filesystem_root(Path("/")))

    @pytest.mark.incompatible_with_mypyc
    def test_warn_on_reformatting_root(self) -> None:
        runner = BlackRunner()
        root_path = str(Path("/").resolve())
        with patch("black.get_sources", return_value=set()):
            result = runner.invoke(black.main, [root_path])
            self.assertIn(
                "Warning: formatting the filesystem root can affect files outside your"
                " project.",
                result.stderr,
            )
            result_multi = runner.invoke(black.main, [root_path, root_path])
            self.assertEqual(
                result_multi.stderr.count(
                    "Warning: formatting the filesystem root can affect files outside"
                    " your project."
                ),
                1,
            )

        with TemporaryDirectory() as workspace:
            result = runner.invoke(black.main, [workspace])
            self.assertNotIn(
                "Warning: formatting the filesystem root can affect files outside your"
                " project.",
                result.stderr,
            )

        result = runner.invoke(black.main, ["-"], input=b"x = 1\n")
        self.assertNotIn(
            "Warning: formatting the filesystem root can affect files outside your"
            " project.",
            result.stderr,
        )

    @pytest.mark.incompatible_with_mypyc
    @patch("black.files.find_user_pyproject_toml")
    def test_find_pyproject_toml_no_common_parent(
        self, find_user_pyproject_toml: MagicMock
    ) -> None:
        if system() != "Windows":
            return

        with TemporaryDirectory() as workspace:
            user_config = Path(workspace) / "user-pyproject.toml"
            user_config.write_text("[tool.black]", encoding="utf-8")
            find_user_pyproject_toml.return_value = user_config

            # Sources on different drives share no project root, so the
            # project-level config is skipped and the user-level config
            # applies, same as when the project root has no pyproject.toml.
            result = black.files.find_pyproject_toml(
                (r"C:\work\app\a.py", r"D:\tmp\b.py")
            )
            self.assertEqual(result, str(user_config))

    @pytest.mark.incompatible_with_mypyc
    @patch("black.files.find_user_pyproject_toml")
    @patch("black.files.find_project_root")
    @patch("black.find_project_root")
    def test_no_common_parent_warns_and_formats(
        self,
        find_project_root: MagicMock,
        files_find_project_root: MagicMock,
        find_user_pyproject_toml: MagicMock,
    ) -> None:
        find_project_root.return_value = (None, None)
        files_find_project_root.return_value = (None, None)
        find_user_pyproject_toml.return_value = Path("does-not-exist")

        runner = BlackRunner()
        with TemporaryDirectory() as workspace:
            root = Path(workspace)
            project1 = root / "project1"
            project2 = root / "project2"
            project1.mkdir()
            project2.mkdir()
            (project1 / "a.py").write_text("x=1\n", encoding="utf-8")
            (project2 / "b.py").write_text("y=2\n", encoding="utf-8")

            def invoke(args: list[str]) -> tuple[int, str]:
                for path in (project1 / "a.py", project2 / "b.py"):
                    path.write_text("x=1\n", encoding="utf-8")
                result = runner.invoke(
                    black.main,
                    [str(project1), str(project2), *args],
                    catch_exceptions=False,
                )
                return result.exit_code, result.output

            exit_code, output = invoke([])
            assert exit_code == 0, output
            assert "No project root could be identified" in output
            assert "reformatted" in output
            assert "a.py" in output and "b.py" in output

            exit_code, output = invoke(["--quiet"])
            assert exit_code == 0, output
            assert "No project root could be identified" not in output

            exit_code, output = invoke(["--config", str(THIS_DIR / "empty.toml")])
            assert exit_code == 0, output
            assert "No project root could be identified" not in output
            assert "reformatted" in output

    @patch(
        "black.files.find_user_pyproject_toml",
    )
    def test_find_pyproject_toml(self, find_user_pyproject_toml: MagicMock) -> None:
        find_user_pyproject_toml.side_effect = RuntimeError()

        with redirect_stderr(io.StringIO()) as stderr:
            result = black.files.find_pyproject_toml(
                path_search_start=(str(Path.cwd().root),)
            )

        assert result is None
        err = stderr.getvalue()
        assert "Ignoring user configuration" in err

    @patch(
        "black.files.find_user_pyproject_toml",
        black.files.find_user_pyproject_toml.__wrapped__,
    )
    def test_find_user_pyproject_toml_linux(self) -> None:
        if system() == "Windows":
            return

        # Test if XDG_CONFIG_HOME is checked
        with TemporaryDirectory() as workspace:
            tmp_user_config = Path(workspace) / "black"
            with patch.dict("os.environ", {"XDG_CONFIG_HOME": workspace}):
                self.assertEqual(
                    black.files.find_user_pyproject_toml(), tmp_user_config.resolve()
                )

        # Test fallback for XDG_CONFIG_HOME
        with patch.dict("os.environ"):
            os.environ.pop("XDG_CONFIG_HOME", None)
            fallback_user_config = Path("~/.config").expanduser() / "black"
            self.assertEqual(
                black.files.find_user_pyproject_toml(), fallback_user_config.resolve()
            )

    def test_find_user_pyproject_toml_windows(self) -> None:
        if system() != "Windows":
            return

        user_config_path = Path.home() / ".black"
        self.assertEqual(
            black.files.find_user_pyproject_toml(), user_config_path.resolve()
        )

    def test_bpo_33660_workaround(self) -> None:
        if system() == "Windows":
            return

        root = Path("/")
        path = Path("workspace") / "project"
        report = black.Report(verbose=True)
        resolves_outside = black.resolves_outside_root_or_cannot_stat(
            path, root, report
        )
        self.assertIs(resolves_outside, False)

    def test_normalize_path_ignore_windows_junctions_outside_of_root(self) -> None:
        if system() != "Windows":
            return

        with TemporaryDirectory() as workspace:
            root = Path(workspace)
            junction_dir = root / "junction"
            junction_target_outside_of_root = root / ".."
            os.system(f"mklink /J {junction_dir} {junction_target_outside_of_root}")

            report = black.Report(verbose=True)
            resolves_outside = black.resolves_outside_root_or_cannot_stat(
                junction_dir, root, report
            )
            # Manually delete for Python < 3.8
            os.system(f"rmdir {junction_dir}")

            self.assertIs(resolves_outside, True)

    def test_newline_comment_interaction(self) -> None:
        source = "class A:\\\r\n# type: ignore\n pass\n"
        output = black.format_str(source, mode=DEFAULT_MODE)
        black.assert_stable(source, output, mode=DEFAULT_MODE)

    def test_bpo_2142_workaround(self) -> None:
        # https://bugs.python.org/issue2142

        source, _ = read_data("miscellaneous", "missing_final_newline")
        # read_data adds a trailing newline
        source = source.rstrip()
        expected, _ = read_data("miscellaneous", "missing_final_newline.diff")
        tmp_file = Path(black.dump_to_file(source, ensure_final_newline=False))
        diff_header = re.compile(
            rf"{re.escape(str(tmp_file))}\t\d\d\d\d-\d\d-\d\d "
            r"\d\d:\d\d:\d\d\.\d\d\d\d\d\d\+\d\d:\d\d"
        )
        try:
            result = BlackRunner().invoke(black.main, ["--diff", str(tmp_file)])
            self.assertEqual(result.exit_code, 0)
        finally:
            os.unlink(tmp_file)
        actual = result.stdout
        actual = diff_header.sub(DETERMINISTIC_HEADER, actual)
        self.assertEqual(actual, expected)

    @staticmethod
    def compare_results(
        result: click.testing.Result, expected_value: str, expected_exit_code: int
    ) -> None:
        """Helper method to test the value and exit code of a click Result."""
        assert (
            result.stdout == expected_value
        ), "The output did not match the expected value."
        assert result.exit_code == expected_exit_code, "The exit code is incorrect."

    def test_code_option(self) -> None:
        """Test the code option with no changes."""
        code = 'print("Hello world")\n'
        args = ["--code", code]
        result = BlackRunner().invoke(black.main, args)

        self.compare_results(result, code, 0)

    def test_code_option_changed(self) -> None:
        """Test the code option when changes are required."""
        code = "print('hello world')"
        formatted = black.format_str(code, mode=DEFAULT_MODE)

        args = ["--code", code]
        result = BlackRunner().invoke(black.main, args)

        self.compare_results(result, formatted, 0)

    def test_code_option_check(self) -> None:
        """Test the code option when check is passed."""
        args = ["--check", "--code", 'print("Hello world")\n']
        result = BlackRunner().invoke(black.main, args)
        self.compare_results(result, "", 0)

    def test_code_option_check_changed(self) -> None:
        """Test the code option when changes are required, and check is passed."""
        args = ["--check", "--code", "print('hello world')"]
        result = BlackRunner().invoke(black.main, args)
        self.compare_results(result, "", 1)

    def test_code_option_diff(self) -> None:
        """Test the code option when diff is passed."""
        code = "print('hello world')"
        formatted = black.format_str(code, mode=DEFAULT_MODE)
        result_diff = diff(code, formatted, "STDIN", "STDOUT")

        args = ["--diff", "--code", code]
        result = BlackRunner().invoke(black.main, args)

        # Remove time from diff
        output = DIFF_TIME.sub("", result.output)

        assert output == result_diff, "The output did not match the expected value."
        assert result.exit_code == 0, "The exit code is incorrect."

    def test_code_option_color_diff(self) -> None:
        """Test the code option when color and diff are passed."""
        code = "print('hello world')"
        formatted = black.format_str(code, mode=DEFAULT_MODE)

        result_diff = diff(code, formatted, "STDIN", "STDOUT")
        result_diff = color_diff(result_diff)

        args = ["--diff", "--color", "--code", code]
        result = BlackRunner().invoke(black.main, args)

        # Remove time from diff
        output = DIFF_TIME.sub("", result.output)

        assert output == result_diff, "The output did not match the expected value."
        assert result.exit_code == 0, "The exit code is incorrect."

    @pytest.mark.incompatible_with_mypyc
    def test_code_option_safe(self) -> None:
        """Test that the code option throws an error when the sanity checks fail."""
        # Patch black.assert_equivalent to ensure the sanity checks fail
        with patch.object(black, "assert_equivalent", side_effect=AssertionError):
            code = 'print("Hello world")'
            error_msg = f"{code}\nerror: cannot format <string>: \n"

            args = ["--safe", "--code", code]
            result = BlackRunner().invoke(black.main, args)

            assert error_msg == result.output
            assert result.exit_code == 123

    def test_code_option_fast(self) -> None:
        """Test that the code option ignores errors when the sanity checks fail."""
        # Patch black.assert_equivalent to ensure the sanity checks fail
        with patch.object(black, "assert_equivalent", side_effect=AssertionError):
            code = 'print("Hello world")'
            formatted = black.format_str(code, mode=DEFAULT_MODE)

            args = ["--fast", "--code", code]
            result = BlackRunner().invoke(black.main, args)

            self.compare_results(result, formatted, 0)

    @pytest.mark.incompatible_with_mypyc
    def test_code_option_config(self) -> None:
        """
        Test that the code option finds the pyproject.toml in the current directory.
        """
        with patch.object(black, "parse_pyproject_toml", return_value={}) as parse:
            args = ["--code", "print"]
            # This is the only directory known to contain a pyproject.toml
            with change_directory(PROJECT_ROOT):
                BlackRunner().invoke(black.main, args)
                pyproject_path = Path(Path.cwd(), "pyproject.toml").resolve()

            assert (
                len(parse.mock_calls) >= 1
            ), "Expected config parse to be called with the current directory."

            _, call_args, _ = parse.mock_calls[0]
            assert (
                call_args[0].lower() == str(pyproject_path).lower()
            ), "Incorrect config loaded."

    @pytest.mark.incompatible_with_mypyc
    def test_code_option_parent_config(self) -> None:
        """
        Test that the code option finds the pyproject.toml in the parent directory.
        """
        with patch.object(black, "parse_pyproject_toml", return_value={}) as parse:
            with change_directory(THIS_DIR):
                args = ["--code", "print"]
                BlackRunner().invoke(black.main, args)

                pyproject_path = Path(Path().cwd().parent, "pyproject.toml").resolve()
                assert (
                    len(parse.mock_calls) >= 1
                ), "Expected config parse to be called with the current directory."

                _, call_args, _ = parse.mock_calls[0]
                assert (
                    call_args[0].lower() == str(pyproject_path).lower()
                ), "Incorrect config loaded."

    def test_for_handled_unexpected_eof_error(self) -> None:
        """
        Test that an unexpected EOF SyntaxError is nicely presented.
        """
        with pytest.raises(black.parsing.InvalidInput) as exc_info:
            black.lib2to3_parse("print(", {})

        exc_info.match(
            re.escape(
                "cannot parse: 1:6\n"
                "    print(\n"
                "         ^\n"
                "TokenError: Unexpected EOF in multi-line statement"
            )
        )

    def test_line_ranges_with_code_option(self) -> None:
        code = textwrap.dedent("""\
            if  a  ==  b:
                print  ( "OK" )
            """)
        args = ["--line-ranges=1-1", "--code", code]
        result = BlackRunner().invoke(black.main, args)

        expected = textwrap.dedent("""\
            if a == b:
                print  ( "OK" )
            """)
        self.compare_results(result, expected, expected_exit_code=0)

    def test_line_ranges_with_stdin(self) -> None:
        code = textwrap.dedent("""\
            if  a  ==  b:
                print  ( "OK" )
            """)
        runner = BlackRunner()
        result = runner.invoke(
            black.main, ["--line-ranges=1-1", "-"], input=BytesIO(code.encode("utf-8"))
        )

        expected = textwrap.dedent("""\
            if a == b:
                print  ( "OK" )
            """)
        self.compare_results(result, expected, expected_exit_code=0)

    def test_line_ranges_with_source(self) -> None:
        with TemporaryDirectory() as workspace:
            test_file = Path(workspace) / "test.py"
            test_file.write_text(
                textwrap.dedent("""\
            if  a  ==  b:
                print  ( "OK" )
            """),
                encoding="utf-8",
            )
            args = ["--line-ranges=1-1", str(test_file)]
            result = BlackRunner().invoke(black.main, args)
            assert not result.exit_code

            formatted = test_file.read_text(encoding="utf-8")
            expected = textwrap.dedent("""\
            if a == b:
                print  ( "OK" )
            """)
            assert expected == formatted

    def test_line_ranges_do_not_format_later_identical_lines(self) -> None:
        original_line = 'print ( "format me" )\n'
        formatted_line = 'print("format me")\n'
        source = original_line * 5
        expected = original_line + formatted_line * 2 + original_line * 2

        assert (
            black.format_str(source, mode=black.FileMode(), lines=[(2, 3)]) == expected
        )

    def test_disjoint_line_ranges_leave_repeated_middle_line_unchanged(self) -> None:
        original_line = 'print ( "format me" )\n'
        formatted_line = 'print("format me")\n'
        source = original_line * 3
        expected = formatted_line + original_line + formatted_line

        assert (
            black.format_str(source, mode=black.FileMode(), lines=[(1, 1), (3, 3)])
            == expected
        )

    def test_line_ranges_at_start_of_file_stay_inside_joined_statement(self) -> None:
        # Regression for https://github.com/psf/black/issues/4052: the lines that
        # are joined away in the first pass must not select the lines below.
        source = (
            "def restrict_to_this_line(arg1,\n"
            "  arg2,\n"
            "  arg3):\n"
            '  print  ( "This should not be formatted." )\n'
            '  print  ( "This should not be formatted." )\n'
        )

        expected = (
            "def restrict_to_this_line(arg1, arg2, arg3):\n"
            '    print  ( "This should not be formatted." )\n'
            '    print  ( "This should not be formatted." )\n'
        )

        assert (
            black.format_str(source, mode=black.FileMode(), lines=[(1, 3)]) == expected
        )

    def test_line_ranges_removed_at_start_of_file_stay_unformatted(self) -> None:
        # Regression for https://github.com/psf/black/issues/4052: the leading lines
        # that the first pass removes must not make the second pass format the file.
        source = "\n\nx  =  1\n"
        expected = "x  =  1\n"

        assert (
            black.format_str(source, mode=black.FileMode(), lines=[(2, 2)]) == expected
        )

    def test_line_ranges_after_leading_blank_lines_target_the_right_lines(self) -> None:
        # The parse tree must carry the file's real line numbers, so a range
        # selects the same line it would select without the leading blank
        # lines. It used to be off by the number of stripped leading lines,
        # silently reformatting an unrelated line further down the file.
        source = (
            "\n\n\n"
            'print ( "a" )\n'
            'print ( "b" )\n'
            'print ( "c" )\n'
            'print ( "d" )\n'
            'print ( "e" )\n'
            'print ( "f" )\n'
        )

        expected = (
            'print ( "a" )\n'
            'print("b")\n'
            'print ( "c" )\n'
            'print ( "d" )\n'
            'print ( "e" )\n'
            'print ( "f" )\n'
        )

        assert (
            black.format_str(source, mode=black.FileMode(), lines=[(5, 5)]) == expected
        )

    def test_line_ranges_fmt_off_prefix_comment_indentation_is_stable(self) -> None:
        expected = textwrap.dedent("""\
            def f():
                x = 1
                # note
                y = [  # fmt: off
                ]  # fmt: on
            """)
        source = expected.replace("x = 1", "x=1")
        mode = black.Mode()
        lines = [(2, 2)]

        formatted = black.format_str(source, mode=mode, lines=lines)
        assert formatted == expected
        assert black.format_str(formatted, mode=mode, lines=lines) == expected

    def test_line_ranges_preserves_unselected_prefix_trailing_whitespace(self) -> None:
        # This regression stays inline because it requires literal trailing spaces,
        # which would fail `git diff --check` in a data case file.
        source = (
            "   #  format whitespace   \n"
            'print( "format me" )   \n'
            "      \n"
            "\n"
            "   #  don't format whitespace   \n"
            'print("don\'t format me"  )     \n'
            "      \n"
        )

        expected = (
            "#  format whitespace\n"
            'print("format me")\n'
            "\n"
            "\n"
            "   #  don't format whitespace   \n"
            'print("don\'t format me"  )     \n'
            "      \n"
        )

        assert (
            black.format_str(source, mode=black.FileMode(), lines=[(1, 3)]) == expected
        )

    def test_line_ranges_blank_lines_after_imports(self) -> None:
        source = "import os\n\n\nx = 1\n"
        assert black.format_str(source, mode=black.FileMode(), lines=[(1, 1)]) == source

        source_class = "import os\n\n\n\nclass Foo:\n    pass\n"
        assert (
            black.format_str(
                source_class, mode=black.FileMode(preview=True), lines=[(1, 1)]
            )
            == source_class
        )

        source_unselected_import = "import os\nx =  1\n"
        assert (
            black.format_str(
                source_unselected_import, mode=black.FileMode(), lines=[(2, 2)]
            )
            == "import os\n\nx = 1\n"
        )

        source_two_unselected = "import os\nx = 1\ny =  2\n"
        assert (
            black.format_str(
                source_two_unselected, mode=black.FileMode(), lines=[(3, 3)]
            )
            == "import os\nx = 1\ny = 2\n"
        )

    def test_line_ranges_remove_selected_trailing_blank_lines(self) -> None:
        # Selecting up to the last line lets Black drop the extra trailing blank
        # lines there, the same way a full-file run does. Blank lines past the
        # requested range are left alone.
        source = "x  =  1\n\n"
        assert (
            black.format_str(source, mode=black.FileMode(), lines=[(1, 2)]) == "x = 1\n"
        )
        assert (
            black.format_str(source, mode=black.FileMode(), lines=[(1, 1)])
            == "x = 1\n\n"
        )

        source_multiple = "x  =  1\n\n\n"
        assert (
            black.format_str(source_multiple, mode=black.FileMode(), lines=[(1, 3)])
            == "x = 1\n"
        )

    def test_line_ranges_with_multiple_sources(self) -> None:
        with TemporaryDirectory() as workspace:
            test1_file = Path(workspace) / "test1.py"
            test1_file.write_text("", encoding="utf-8")
            test2_file = Path(workspace) / "test2.py"
            test2_file.write_text("", encoding="utf-8")
            args = ["--line-ranges=1-1", str(test1_file), str(test2_file)]
            result = BlackRunner().invoke(black.main, args)
            assert result.exit_code == 1
            assert result.stderr_bytes is not None
            assert (
                "Cannot use --line-ranges to format multiple files"
                in result.stderr_bytes.decode()
            )

    def test_line_ranges_with_ipynb(self) -> None:
        with TemporaryDirectory() as workspace:
            test_file = Path(workspace) / "test.ipynb"
            test_file.write_text("{}", encoding="utf-8")
            args = ["--line-ranges=1-1", "--ipynb", str(test_file)]
            result = BlackRunner().invoke(black.main, args)
            assert result.stderr_bytes is not None
            assert (
                "Cannot use --line-ranges with ipynb files"
                in result.stderr_bytes.decode()
            )
            assert result.exit_code == 1

    def test_line_ranges_in_pyproject_toml(self) -> None:
        config = THIS_DIR / "data" / "invalid_line_ranges.toml"
        result = BlackRunner().invoke(
            black.main, ["--code", "print()", "--config", str(config)]
        )
        assert result.exit_code == 2
        assert result.stderr_bytes is not None
        assert (
            b"Cannot use line-ranges in the pyproject.toml file." in result.stderr_bytes
        )

    def test_code_in_pyproject_toml(self) -> None:
        config = THIS_DIR / "data" / "invalid_code.toml"
        result = BlackRunner().invoke(black.main, [".", "--config", str(config)])
        assert result.exit_code == 2
        assert result.stderr_bytes is not None
        assert b"Cannot use code in the pyproject.toml file." in result.stderr_bytes

    def test_lines_with_leading_tabs_expanded(self) -> None:
        # See CVE-2024-21503. Mostly test that this completes in a reasonable
        # time.
        payload = "\t" * 10_000
        assert lines_with_leading_tabs_expanded(payload) == [payload]

        tab = " " * 4
        assert lines_with_leading_tabs_expanded("\tx") == [f"{tab}x"]
        assert lines_with_leading_tabs_expanded("\t\tx") == [f"{tab}{tab}x"]
        assert lines_with_leading_tabs_expanded("\tx\n  y") == [f"{tab}x", "  y"]

    def test_carriage_return_edge_cases(self) -> None:
        # These tests are here instead of in the normal cases because
        # of git's newline normalization and because it's hard to
        # get `\r` vs `\r\n` vs `\n` to display properly
        assert (
            black.format_str(
                "try:\\\r# type: ignore\n pass\nfinally:\n pass\n",
                mode=black.FileMode(),
            )
            == "try:  # type: ignore\r    pass\rfinally:\r    pass\r"
        )
        assert black.format_str("{\r}", mode=black.FileMode()) == "{}\r"
        assert black.format_str("pass #\r#\n", mode=black.FileMode()) == "pass  #\r#\r"

        assert black.format_str("x=\\\r\n1", mode=black.FileMode()) == "x = 1\r\n"
        assert black.format_str("x=\\\n1", mode=black.FileMode()) == "x = 1\n"
        assert black.format_str("x=\\\r1", mode=black.FileMode()) == "x = 1\r"
        assert (
            black.format_str("class A\\\r\n:...", mode=black.FileMode())
            == "class A: ...\r\n"
        )
        assert (
            black.format_str("class A\\\n:...", mode=black.FileMode())
            == "class A: ...\n"
        )
        assert (
            black.format_str("class A\\\r:...", mode=black.FileMode())
            == "class A: ...\r"
        )

    def test_docstring_with_non_newline_line_break(self) -> None:
        # These tests are here instead of in the normal cases because a form feed
        # and the Unicode separators are invisible in a diff.
        #
        # Only \n, \r and \r\n end a line for the Python parser, so the other
        # characters str.splitlines() breaks on are ordinary characters of a
        # docstring's value. Reformatting must not turn one of them into a
        # newline, which would change the value of the docstring.
        for line_break in ("\x0c", "\x0b", "\x85", "\u2028", "\u2029"):
            for source in (
                f'def f():\n    """a{line_break}b\n    c"""\n',
                f'def f():\n    """a\n    b{line_break}c"""\n',
            ):
                formatted = black.format_str(source, mode=black.FileMode())
                # Black's own AST check normalizes docstring whitespace away, so
                # the docstring's value has to be compared directly here.
                before = docstring_value(source)
                after = docstring_value(formatted)
                assert before == after, f"{line_break!r}: {source!r} -> {formatted!r}"
                assert black.format_str(formatted, mode=black.FileMode()) == formatted

    def test_docstring_still_splits_on_real_line_breaks(self) -> None:
        # The counterpart to the test above: CR and CRLF *are* line breaks for
        # the Python parser, so they must keep being treated as line endings.
        # Without this, narrowing the split to LF alone passes the whole suite.
        quotes = chr(34) * 3
        for newline in ("\n", "\r\n", "\r"):
            docstring = quotes + "a" + newline + "    b" + quotes
            source = "def f():" + newline + "    " + docstring + newline
            formatted = black.format_str(source, mode=black.FileMode())
            value = docstring_value(formatted)
            # Two docstring lines, not one: the break survived the round trip.
            assert value.count("\n") == 1, f"{newline!r}: {value!r}"
            assert formatted == black.format_str(formatted, mode=black.FileMode())

    def test_newline_type_detection(self) -> None:
        mode = Mode()
        newline_types = ["A\n", "A\r\n", "A\r"]
        for test_case in itertools.permutations(newline_types):
            assert black.format_str("".join(test_case), mode=mode) == test_case[0] * 3

    def test_decode_with_encoding(self) -> None:
        # This uses temporary files since some editors (including GitHub)
        # struggle with displaying and/or editing non utf-8 data
        # \xfc is iso-8859-1 for ü
        with NamedTemporaryFile(delete=False) as first_line:
            first_line.write(
                b"# -*- coding: iso-8859-1 -*-\n"
                b"# 2002-11-22 J\xfcrgen Hermann <jh@web.de>\n"
            )
            first_line.close()
            self.assertFalse(
                ff(Path(first_line.name)),
                "Failed to properly detect encoding",
            )

        with NamedTemporaryFile(delete=False) as second_line:
            second_line.write(
                b"#! /usr/bin/env python3\n"
                b"# -*- coding: iso-8859-1 -*-\n"
                b"# 2002-11-22 J\xfcrgen Hermann <jh@web.de>\n"
            )
            second_line.close()
            self.assertFalse(
                ff(Path(second_line.name)),
                "Failed to properly detect encoding on second line",
            )

    def test_ignored_encoding_declaration_stays_ignored(self) -> None:
        # Python ignores an encoding declaration below the second line. Removing
        # all the blank lines before it would move it onto the first two lines
        # and change how the file is decoded, so up to two lines are retained.
        for source, expected in (
            (
                "\n\n# -*- coding: latin-1 -*-\nx  =  1\n",
                "\n\n# -*- coding: latin-1 -*-\nx = 1\n",
            ),
            (
                "\n\n\n\n# -*- coding: latin-1 -*-\nx  =  1\n",
                "\n\n# -*- coding: latin-1 -*-\nx = 1\n",
            ),
            (
                "\n\n# comment\n# vim: set fileencoding=cp1252 :\nx  =  1\n",
                "\n# comment\n# vim: set fileencoding=cp1252 :\nx = 1\n",
            ),
            (
                "\n\n# coding: unknown-encoding\nx  =  1\n",
                "\n\n# coding: unknown-encoding\nx = 1\n",
            ),
        ):
            self.assertEqual(
                black.format_file_contents(source, fast=False, mode=DEFAULT_MODE),
                expected,
            )

    def test_ignored_encoding_declaration_stays_ignored_in_file(self) -> None:
        # The file is written with the encoding it was read with, so the value
        # of non-ASCII text only stays the same if the declaration stays ignored.
        for prefix in (b"", b"\xef\xbb\xbf"):
            source = '\n\n# -*- coding: latin-1 -*-\nx  =  "\xe9"\n'.encode()
            expected = '\n\n# -*- coding: latin-1 -*-\nx = "\xe9"\n'.encode()
            with TemporaryDirectory() as workspace:
                path = Path(workspace) / "encoding.py"
                path.write_bytes(prefix + source)
                self.assertTrue(
                    black.format_file_in_place(
                        path,
                        fast=False,
                        mode=DEFAULT_MODE,
                        write_back=black.WriteBack.YES,
                    )
                )
                self.assertEqual(path.read_bytes(), prefix + expected)

    def test_encoding_declaration_moved_without_effect(self) -> None:
        # Leading blank lines are still removed when moving the declaration
        # doesn't change how Python decodes the file.
        for source, expected in (
            (
                "\n\n# -*- coding: utf-8 -*-\nx  =  1\n",
                "# -*- coding: utf-8 -*-\nx = 1\n",
            ),
            (
                "\n# -*- coding: latin-1 -*-\nx  =  1\n",
                "# -*- coding: latin-1 -*-\nx = 1\n",
            ),
            ("\n\nx  =  1\n", "x = 1\n"),
        ):
            self.assertEqual(
                black.format_file_contents(source, fast=False, mode=DEFAULT_MODE),
                expected,
            )

    def test_fmt_off_unclosed_trailing_blank_lines(self) -> None:
        cases = [
            '# fmt: off\n\nprint("hello")\n\n',
            "# fmt: off\nx = 1\n# tail comment\n\n",
            "# fmt: off\nx = 1\n\n\n\n",
            "def f():\n    # fmt: off\n    x = 1\n\n",
            "def f():\n    # fmt: off\n    x = 1\n    # tail comment\n\n",
            "def f():\n    if condition:\n        # fmt: off\n        x = 1\n\n\n",
            (
                "def f():\n"
                "    if condition:\n"
                "        # fmt: off\n"
                "        x = 1\n"
                "        # inner tail\n"
                "    # outer tail\n\n\n"
            ),
        ]
        for src in cases:
            for nl in ("\n", "\r\n"):
                source = src.replace("\n", nl)
                with self.subTest(source=source):
                    with TemporaryDirectory() as workspace:
                        path = Path(workspace) / "test.py"
                        path.write_bytes(source.encode("utf-8"))
                        changed = black.format_file_in_place(
                            path,
                            fast=False,
                            mode=DEFAULT_MODE,
                            write_back=black.WriteBack.YES,
                        )
                        self.assertFalse(changed)
                        self.assertEqual(path.read_bytes(), source.encode("utf-8"))

    def test_fmt_off_closed_trailing_blank_lines_are_normalized(self) -> None:
        cases = [
            (
                "# fmt: off\nx = 1\n# fmt: on\n\n\n",
                "# fmt: off\nx = 1\n# fmt: on\n",
            ),
            (
                "def f():\n    # fmt: off\n    x = 1\n    # fmt: on\n\n\n",
                "def f():\n    # fmt: off\n    x = 1\n    # fmt: on\n",
            ),
            (
                "def f():\n    # fmt: off\n    x = 1\n    # fmt: on\n    y = 2\n\n\n",
                "def f():\n    # fmt: off\n    x = 1\n    # fmt: on\n    y = 2\n",
            ),
        ]
        for src, expected in cases:
            self.assertEqual(
                black.format_file_contents(src, fast=False, mode=DEFAULT_MODE),
                expected,
            )

    def test_fmt_off_unclosed_formats_preceding_code_and_preserves_trailing(
        self,
    ) -> None:
        source = "def f(  a,  b  ):\n    # fmt: off\n    x =    1   + 2\n\n\n"
        expected = "def f(a, b):\n    # fmt: off\n    x =    1   + 2\n\n\n"
        self.assertEqual(
            black.format_file_contents(source, fast=False, mode=DEFAULT_MODE),
            expected,
        )


class TestCaching:
    def test_get_cache_dir(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # Create multiple cache directories
        workspace1 = tmp_path / "ws1"
        workspace1.mkdir()
        workspace2 = tmp_path / "ws2"
        workspace2.mkdir()

        # Force user_cache_dir to use the temporary directory for easier assertions
        patch_user_cache_dir = patch(
            target="black.cache.user_cache_dir",
            autospec=True,
            return_value=str(workspace1),
        )

        # If BLACK_CACHE_DIR is not set, use user_cache_dir
        monkeypatch.delenv("BLACK_CACHE_DIR", raising=False)
        with patch_user_cache_dir:
            assert get_cache_dir().parent == workspace1

        # If it is set, use the path provided in the env var.
        monkeypatch.setenv("BLACK_CACHE_DIR", str(workspace2))
        assert get_cache_dir().parent == workspace2

        # An explicit directory takes precedence over BLACK_CACHE_DIR.
        workspace3 = tmp_path / "ws3"
        assert get_cache_dir(workspace3).parent == workspace3

    @pytest.mark.parametrize("multiple_files", [False, True])
    def test_cache_dir_option(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        multiple_files: bool,
    ) -> None:
        env_cache_dir = tmp_path / "env-cache"
        cli_cache_dir = tmp_path / "cli-cache"
        source_dir = tmp_path / "src"
        source_dir.mkdir()
        sources = [source_dir / "one.py"]
        if multiple_files:
            sources.append(source_dir / "two.py")
        for source in sources:
            source.write_text("print('hello')", encoding="utf-8")

        monkeypatch.setenv("BLACK_CACHE_DIR", str(env_cache_dir))
        target = source_dir if multiple_files else sources[0]
        with patch("concurrent.futures.ProcessPoolExecutor", new=ThreadPoolExecutor):
            invokeBlack([str(target), "--cache-dir", str(cli_cache_dir)])

        cli_cache_file = get_cache_file(DEFAULT_MODE, get_cache_dir(cli_cache_dir))
        env_cache_file = get_cache_file(DEFAULT_MODE, get_cache_dir())
        assert cli_cache_file.exists()
        assert any(cli_cache_file.parent.glob("Grammar*.pickle"))
        assert any(cli_cache_file.parent.glob("PatternGrammar*.pickle"))
        assert not env_cache_file.exists()

    def test_cache_dir_option_does_not_write_grammar_cache_to_env(
        self, tmp_path: Path
    ) -> None:
        env_cache_dir = tmp_path / "env-cache"
        cli_cache_dir = tmp_path / "cli-cache"
        env_version_dir = get_cache_dir(env_cache_dir)
        env_version_dir.mkdir(parents=True)
        source = tmp_path / "source.py"
        source.write_text("print('hello')", encoding="utf-8")
        env = os.environ.copy()
        env["BLACK_CACHE_DIR"] = str(env_cache_dir)

        subprocess.run(
            [
                sys.executable,
                "-m",
                "black",
                str(source),
                "--cache-dir",
                str(cli_cache_dir),
            ],
            env=env,
            check=True,
            capture_output=True,
        )

        assert not list(env_version_dir.glob("*Grammar*.pickle"))
        cli_version_dir = get_cache_dir(cli_cache_dir)
        assert any(cli_version_dir.glob("Grammar*.pickle"))
        assert any(cli_version_dir.glob("PatternGrammar*.pickle"))

    def test_cache_dir_option_with_no_cache_does_not_create_directory(
        self, tmp_path: Path
    ) -> None:
        cli_cache_dir = tmp_path / "cli-cache"
        source = tmp_path / "source.py"
        source.write_text("print('hello')", encoding="utf-8")

        invokeBlack([str(source), "--cache-dir", str(cli_cache_dir), "--no-cache"])

        assert not cli_cache_dir.exists()

    def test_relative_cache_dir_from_config_is_relative_to_config(
        self, tmp_path: Path
    ) -> None:
        project = tmp_path / "project"
        project.mkdir()
        source = project / "source.py"
        source.write_text("print('hello')", encoding="utf-8")
        config = project / "pyproject.toml"
        config.write_text(
            '[tool.black]\ncache-dir = ".black-cache"\n', encoding="utf-8"
        )

        with change_directory(tmp_path):
            result = BlackRunner().invoke(black.main, [str(source)])

        assert result.exit_code == 0
        project_cache_dir = get_cache_dir(project / ".black-cache")
        assert get_cache_file(DEFAULT_MODE, project_cache_dir).exists()
        assert not (tmp_path / ".black-cache").exists()

    def test_cache_dir_creation_error_disables_cache(self, tmp_path: Path) -> None:
        blocked_parent = tmp_path / "blocked-parent"
        blocked_parent.write_text("not a directory", encoding="utf-8")
        blocked_cache_dir = blocked_parent / "cache"
        source = tmp_path / "source.py"
        source.write_text("print('hello')", encoding="utf-8")

        with (
            patch.object(black.Cache, "read") as read_cache,
            patch.object(black.pygram, "initialize") as initialize_grammar,
        ):
            result = BlackRunner().invoke(
                black.main,
                [
                    "--verbose",
                    "--config",
                    str(THIS_DIR / "empty.toml"),
                    str(source),
                    "--cache-dir",
                    str(blocked_cache_dir),
                ],
                catch_exceptions=False,
            )

        assert result.exit_code == 0
        assert "Unable to use cache directory" in result.stderr
        assert "Disabling the cache" in result.stderr
        read_cache.assert_not_called()
        initialize_grammar.assert_not_called()

    def test_cache_file_length(self) -> None:
        cases = [
            DEFAULT_MODE,
            # all of the target versions
            Mode(target_versions=set(TargetVersion)),
            # all of the features
            Mode(enabled_features=set(Preview)),
            # all of the magics
            Mode(python_cell_magics={f"magic{i}" for i in range(500)}),
            # all of the things
            Mode(
                target_versions=set(TargetVersion),
                enabled_features=set(Preview),
                python_cell_magics={f"magic{i}" for i in range(500)},
            ),
        ]
        for case in cases:
            cache_file = get_cache_file(case, Path())
            # Some common file systems enforce a maximum path length
            # of 143 (issue #4174). We can't do anything if the directory
            # path is too long, but ensure the name of the cache file itself
            # doesn't get too crazy.
            assert len(cache_file.name) <= 96

    def test_cache_file_path_ignores_python_cell_magic_separators(self) -> None:
        mode = replace(DEFAULT_MODE, python_cell_magics={"../../../tmp/pwned"})
        with cache_dir() as workspace:
            cache_file = get_cache_file(mode, workspace)
            assert cache_file.parent == workspace
            assert "/" not in cache_file.name
            assert ".." not in cache_file.name
            assert "../../../tmp/pwned" not in mode.get_cache_key()

    def test_cache_broken_file(self) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            cache_file = get_cache_file(mode, workspace)
            cache_file.write_text("this is not a pickle", encoding="utf-8")
            assert black.Cache.read(mode, workspace).file_data == {}
            src = (workspace / "test.py").resolve()
            src.write_text("print('hello')", encoding="utf-8")
            invokeBlack([str(src)])
            cache = black.Cache.read(mode, workspace)
            assert not cache.is_changed(src)

    def test_cache_empty_file(self) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            cache_file = get_cache_file(mode, workspace)
            cache_file.touch()
            assert black.Cache.read(mode, workspace).file_data == {}

    def test_cache_unreadable_file_is_a_miss(self) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            cache_file = get_cache_file(mode, workspace)
            # A cache file that cannot be opened must be a cache miss, not a
            # formatting failure: the cache is only an optimization. On Windows
            # this happens when another Black process rewrites the file at the
            # same moment, and the open() then fails with a sharing violation.
            cache_file.mkdir()
            src = (workspace / "test.py").resolve()
            src.write_text("print('hello')", encoding="utf-8")
            assert black.Cache.read(mode, workspace).file_data == {}
            invokeBlack([str(src)])
            assert src.read_text(encoding="utf-8") == 'print("hello")\n'

    def test_cache_single_file_already_cached(self) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            src = (workspace / "test.py").resolve()
            src.write_text("print('hello')", encoding="utf-8")
            cache = black.Cache.read(mode, workspace)
            cache.write([src])
            invokeBlack([str(src)])
            assert src.read_text(encoding="utf-8") == "print('hello')"

    @event_loop()
    def test_cache_multiple_files(self) -> None:
        mode = DEFAULT_MODE
        with (
            cache_dir() as workspace,
            patch("concurrent.futures.ProcessPoolExecutor", new=ThreadPoolExecutor),
        ):
            one = (workspace / "one.py").resolve()
            one.write_text("print('hello')", encoding="utf-8")
            two = (workspace / "two.py").resolve()
            two.write_text("print('hello')", encoding="utf-8")
            cache = black.Cache.read(mode, workspace)
            cache.write([one])
            invokeBlack([str(workspace)])
            assert one.read_text(encoding="utf-8") == "print('hello')"
            assert two.read_text(encoding="utf-8") == 'print("hello")\n'
            cache = black.Cache.read(mode, workspace)
            assert not cache.is_changed(one)
            assert not cache.is_changed(two)

    @pytest.mark.incompatible_with_mypyc
    @pytest.mark.parametrize("color", [False, True], ids=["no-color", "with-color"])
    def test_no_cache_when_writeback_diff(self, color: bool) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            src = (workspace / "test.py").resolve()
            src.write_text("print('hello')", encoding="utf-8")
            with (
                patch.object(black.Cache, "read") as read_cache,
                patch.object(black.Cache, "write") as write_cache,
            ):
                cmd = [str(src), "--diff"]
                if color:
                    cmd.append("--color")
                invokeBlack(cmd)
                cache_file = get_cache_file(mode, workspace)
                assert cache_file.exists() is False
                read_cache.assert_called_once()
                write_cache.assert_not_called()

    @pytest.mark.parametrize("color", [False, True], ids=["no-color", "with-color"])
    def test_cache_written_when_writeback_diff_and_unmodified(
        self, color: bool
    ) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            src = (workspace / "test.py").resolve()
            src.write_text('print("hello")\n', encoding="utf-8")
            cmd = [str(src), "--diff"]
            if color:
                cmd.append("--color")
            invokeBlack(cmd)
            cache = black.Cache.read(mode, workspace)
            assert not cache.is_changed(src)

    @pytest.mark.parametrize("color", [False, True], ids=["no-color", "with-color"])
    def test_cache_used_when_writeback_diff_already_cached(self, color: bool) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            src = (workspace / "test.py").resolve()
            src.write_text("print('hello')", encoding="utf-8")
            cache = black.Cache.read(mode, workspace)
            cache.write([src])
            cmd = ["--config", str(THIS_DIR / "empty.toml"), str(src), "--diff"]
            if color:
                cmd.append("--color")
            result = BlackRunner().invoke(black.main, cmd)
            assert result.exit_code == 0
            assert "1 file would be left unchanged" in result.output
            assert "@@" not in result.output

    @pytest.mark.parametrize("color", [False, True], ids=["no-color", "with-color"])
    @event_loop()
    def test_cache_multiple_files_when_writeback_diff(self, color: bool) -> None:
        mode = DEFAULT_MODE
        with (
            cache_dir() as workspace,
            patch("concurrent.futures.ProcessPoolExecutor", new=ThreadPoolExecutor),
        ):
            one = (workspace / "one.py").resolve()
            one.write_text('print("hello")\n', encoding="utf-8")
            two = (workspace / "two.py").resolve()
            two.write_text("print('world')", encoding="utf-8")
            cache = black.Cache.read(mode, workspace)
            cache.write([one])
            cmd = ["--config", str(THIS_DIR / "empty.toml"), "--diff", str(workspace)]
            if color:
                cmd.append("--color")
            result = BlackRunner().invoke(black.main, cmd)
            assert result.exit_code == 0
            expected = "1 file would be reformatted, 1 file would be left unchanged."
            assert expected in result.output
            cache = black.Cache.read(mode, workspace)
            assert not cache.is_changed(one)
            assert cache.is_changed(two)

    @pytest.mark.parametrize("color", [False, True], ids=["no-color", "with-color"])
    @event_loop()
    def test_output_locking_when_writeback_diff(self, color: bool) -> None:
        with cache_dir() as workspace:
            for tag in range(0, 4):
                src = (workspace / f"test{tag}.py").resolve()
                src.write_text("print('hello')", encoding="utf-8")
            with patch(
                "black.concurrency.Manager", wraps=multiprocessing.Manager
            ) as mgr:
                cmd = ["--diff", str(workspace)]
                if color:
                    cmd.append("--color")
                invokeBlack(cmd, exit_code=0)
                # this isn't quite doing what we want, but if it _isn't_
                # called then we cannot be using the lock it provides
                mgr.assert_called()

    def test_no_cache_when_stdin(self) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            result = BlackRunner().invoke(
                black.main, ["-"], input=BytesIO(b"print('hello')")
            )
            assert not result.exit_code
            cache_file = get_cache_file(mode, workspace)
            assert not cache_file.exists()

    @pytest.mark.parametrize("check", [False, True], ids=["format", "check"])
    def test_no_cache_when_line_ranges(self, check: bool) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            src = (workspace / "test.py").resolve()
            # Only the first line is formatted.
            src.write_text("x = 1\ny  =  2\n", encoding="utf-8")
            args = [str(src), "--line-ranges=1-1"]
            if check:
                args.append("--check")
            invokeBlack(args)
            assert black.Cache.read(mode).is_changed(src)
            # A full check must still see the unformatted second line.
            invokeBlack([str(src), "--check"], exit_code=1)

    def test_no_cache_flag_prevents_writes(self) -> None:
        """--no-cache should neither read nor write the cache"""
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            src = (workspace / "test.py").resolve()
            src.write_text("print('hello')", encoding="utf-8")
            cache = black.Cache.read(mode, workspace)
            # Pre-populate cache so the file is considered cached
            cache.write([src])
            with (
                patch.object(black.Cache, "read") as read_cache,
                patch.object(black.Cache, "write") as write_cache,
            ):
                # Pass --no-cache; it should neither read nor write
                invokeBlack([str(src), "--no-cache"])
                read_cache.assert_not_called()
                write_cache.assert_not_called()

    def test_no_cache_with_multiple_files(self) -> None:
        """Formatting multiple files with --no-cache should not read or write cache
        and should format files normally."""
        mode = DEFAULT_MODE
        with (cache_dir() as workspace,):
            one = (workspace / "one.py").resolve()
            one.write_text("print('hello')", encoding="utf-8")
            two = (workspace / "two.py").resolve()
            two.write_text("print('hello')", encoding="utf-8")

            # Pre-populate cache for `one` so it would normally be skipped
            cache = black.Cache.read(mode, workspace)
            cache.write([one])

            with (
                patch.object(black.Cache, "read") as read_cache,
                patch.object(black.Cache, "write") as write_cache,
            ):
                # Run Black over the directory with --no-cache
                invokeBlack([str(workspace), "--no-cache"])

                # Cache should not be consulted or updated
                read_cache.assert_not_called()
                write_cache.assert_not_called()

            # Both files should have been formatted (double quotes + newline)
            assert one.read_text(encoding="utf-8") == 'print("hello")\n'
            assert two.read_text(encoding="utf-8") == 'print("hello")\n'

    def test_read_cache_no_cachefile(self) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            assert black.Cache.read(mode, workspace).file_data == {}

    def test_write_cache_read_cache(self) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            src = (workspace / "test.py").resolve()
            src.touch()
            write_cache = black.Cache.read(mode, workspace)
            write_cache.write([src])
            read_cache = black.Cache.read(mode, workspace)
            assert not read_cache.is_changed(src)

    @pytest.mark.incompatible_with_mypyc
    def test_filter_cached(self) -> None:
        with TemporaryDirectory() as workspace:
            path = Path(workspace)
            uncached = (path / "uncached").resolve()
            cached = (path / "cached").resolve()
            cached_but_changed = (path / "changed").resolve()
            uncached.touch()
            cached.touch()
            cached_but_changed.touch()
            cache = black.Cache.read(DEFAULT_MODE)

            orig_func = black.Cache.get_file_data

            def wrapped_func(path: Path) -> FileData:
                if path == cached:
                    return orig_func(path)
                if path == cached_but_changed:
                    return FileData(0.0, 0, "")
                raise AssertionError

            with patch.object(black.Cache, "get_file_data", side_effect=wrapped_func):
                cache.write([cached, cached_but_changed])
            todo, done = cache.filtered_cached({uncached, cached, cached_but_changed})
            assert todo == {uncached, cached_but_changed}
            assert done == {cached}

    def test_filter_cached_hash(self) -> None:
        with TemporaryDirectory() as workspace:
            path = Path(workspace)
            src = (path / "test.py").resolve()
            src.write_text("print('hello')", encoding="utf-8")
            st = src.stat()
            cache = black.Cache.read(DEFAULT_MODE)
            cache.write([src])
            cached_file_data = cache.file_data[str(src)]

            todo, done = cache.filtered_cached([src])
            assert todo == set()
            assert done == {src}
            assert cached_file_data.st_mtime == st.st_mtime

            # Modify st_mtime
            cached_file_data = cache.file_data[str(src)] = FileData(
                cached_file_data.st_mtime - 1,
                cached_file_data.st_size,
                cached_file_data.hash,
            )
            todo, done = cache.filtered_cached([src])
            assert todo == set()
            assert done == {src}
            assert cached_file_data.st_mtime < st.st_mtime
            assert cached_file_data.st_size == st.st_size
            assert cached_file_data.hash == black.Cache.hash_digest(src)

            # Modify contents
            src.write_text("print('hello world')", encoding="utf-8")
            new_st = src.stat()
            todo, done = cache.filtered_cached([src])
            assert todo == {src}
            assert done == set()
            assert cached_file_data.st_mtime < new_st.st_mtime
            assert cached_file_data.st_size != new_st.st_size
            assert cached_file_data.hash != black.Cache.hash_digest(src)

    def test_write_cache_creates_directory_if_needed(self) -> None:
        mode = DEFAULT_MODE
        with cache_dir(exists=False) as workspace:
            assert not workspace.exists()
            cache = black.Cache.read(mode, workspace)
            cache.write([])
            assert workspace.exists()

    @event_loop()
    def test_failed_formatting_does_not_get_cached(self) -> None:
        mode = DEFAULT_MODE
        with (
            cache_dir() as workspace,
            patch("concurrent.futures.ProcessPoolExecutor", new=ThreadPoolExecutor),
        ):
            failing = (workspace / "failing.py").resolve()
            failing.write_text("not actually python", encoding="utf-8")
            clean = (workspace / "clean.py").resolve()
            clean.write_text('print("hello")\n', encoding="utf-8")
            invokeBlack([str(workspace)], exit_code=123)
            cache = black.Cache.read(mode, workspace)
            assert cache.is_changed(failing)
            assert not cache.is_changed(clean)

    @pytest.mark.parametrize(
        "executor, workers",
        [("ProcessPoolExecutor", "2"), ("ThreadPoolExecutor", "1")],
        ids=["process-pool", "thread-pool"],
    )
    @pytest.mark.parametrize(
        "output", ["", "--check", "--diff"], ids=["format", "check", "diff"]
    )
    @event_loop()
    def test_interrupted_run_is_not_reported_as_success(
        self, output: str, executor: str, workers: str
    ) -> None:
        if sys.platform == "win32":
            pytest.skip("Signal handlers aren't supported on Windows")

        class InterruptingExecutor(Executor):
            def __init__(self, max_workers: int) -> None:
                self.submitted = 0

            def submit(
                self, fn: Callable[..., Any], /, *args: Any, **kwargs: Any
            ) -> Future[Any]:
                future: Future[Any] = Future()
                self.submitted += 1
                if self.submitted == 1:
                    future.set_result(fn(*args, **kwargs))
                else:
                    # Leave the file pending and interrupt Black like Ctrl+C would.
                    asyncio.get_running_loop().call_soon(
                        os.kill, os.getpid(), signal.SIGINT
                    )
                return future

        mode = DEFAULT_MODE
        with (
            cache_dir() as workspace,
            patch(f"black.concurrency.{executor}", new=InterruptingExecutor),
        ):
            clean = (workspace / "clean.py").resolve()
            clean.write_text('print("hello")\n', encoding="utf-8")
            pending = (workspace / "pending.py").resolve()
            pending.write_text("print('hello')\n", encoding="utf-8")
            args = ["--config", str(THIS_DIR / "empty.toml"), "--workers", workers]
            if output:
                args.append(output)
            result = BlackRunner().invoke(black.main, [*args, str(workspace)])
            assert result.exit_code == 1
            assert "Aborting..." in result.stderr
            assert "Aborted!" in result.stderr
            assert "All done!" not in result.stderr
            assert pending.read_text(encoding="utf-8") == "print('hello')\n"
            cache = black.Cache.read(mode, workspace)
            assert not cache.is_changed(clean)
            assert cache.is_changed(pending)

    def test_write_cache_write_fail(self) -> None:
        mode = DEFAULT_MODE
        with cache_dir() as workspace:
            cache = black.Cache.read(mode, workspace)
            with patch.object(Path, "open") as mock:
                mock.side_effect = OSError
                cache.write([])

    def test_read_cache_line_lengths(self) -> None:
        mode = DEFAULT_MODE
        short_mode = replace(DEFAULT_MODE, line_length=1)
        with cache_dir() as workspace:
            path = (workspace / "file.py").resolve()
            path.touch()
            cache = black.Cache.read(mode, workspace)
            cache.write([path])
            one = black.Cache.read(mode, workspace)
            assert not one.is_changed(path)
            two = black.Cache.read(short_mode, workspace)
            assert two.is_changed(path)

    def test_cache_key(self) -> None:
        # Test that all members of the mode enum affect the cache key.
        for field in fields(Mode):
            values: list[Any]
            if field.name == "target_versions":
                values = [
                    {TargetVersion.PY312},
                    {TargetVersion.PY313},
                ]
            elif field.name == "python_cell_magics":
                values = [{"magic1"}, {"magic2"}]
            elif field.name == "enabled_features":
                # If you are looking to remove one of these features, just
                # replace it with any other feature.
                values = [
                    {Preview.wrap_comprehension_in},
                    {Preview.string_processing},
                ]
            elif field.type is bool:
                values = [True, False]
            elif field.type is int:
                values = [1, 2]
            else:
                raise AssertionError(
                    f"Unhandled field type: {field.type} for field {field.name}"
                )
            modes = [replace(DEFAULT_MODE, **{field.name: value}) for value in values]
            keys = [mode.get_cache_key() for mode in modes]
            assert len(set(keys)) == len(modes)


def symlink_or_skip(link: Path, target: Path | str) -> None:
    """Create a symlink, or skip the test where the platform forbids one.

    Windows refuses symlink creation unless the process is elevated or
    Developer Mode is enabled, so these tests cannot run for an ordinary
    Windows contributor. Same treatment as test_broken_symlink, which has
    guarded this since GH #287.
    """
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError) as e:
        pytest.skip(f"Can't create symlinks: {e}")


def assert_collected_sources(
    src: Sequence[str | Path],
    expected: Sequence[str | Path],
    *,
    root: Path | None = None,
    exclude: str | None = None,
    include: str | None = None,
    extend_exclude: str | None = None,
    force_exclude: str | None = None,
    stdin_filename: str | None = None,
) -> None:
    gs_src = tuple(str(Path(s)) for s in src)
    gs_expected = [Path(s) for s in expected]
    gs_exclude = None if exclude is None else compile_pattern(exclude)
    gs_include = DEFAULT_INCLUDE if include is None else compile_pattern(include)
    gs_extend_exclude = (
        None if extend_exclude is None else compile_pattern(extend_exclude)
    )
    gs_force_exclude = None if force_exclude is None else compile_pattern(force_exclude)
    collected = black.get_sources(
        root=root or THIS_DIR,
        src=gs_src,
        quiet=False,
        verbose=False,
        include=gs_include,
        exclude=gs_exclude,
        extend_exclude=gs_extend_exclude,
        force_exclude=gs_force_exclude,
        report=black.Report(),
        stdin_filename=stdin_filename,
    )
    assert sorted(collected) == sorted(gs_expected)


class TestFileCollection:
    def test_include_exclude(self) -> None:
        path = THIS_DIR / "data" / "include_exclude_tests"
        src = [path]
        expected = [
            Path(path / "b/dont_exclude/a.py"),
            Path(path / "b/dont_exclude/a.pyi"),
        ]
        assert_collected_sources(
            src,
            expected,
            include=r"\.pyi?$",
            exclude=r"/exclude/|/\.definitely_exclude/",
        )

    def test_gitignore_used_as_default(self) -> None:
        base = Path(DATA_DIR / "include_exclude_tests")
        expected = [
            base / "b/.definitely_exclude/a.py",
            base / "b/.definitely_exclude/a.pyi",
        ]
        src = [base / "b/"]
        assert_collected_sources(src, expected, root=base, extend_exclude=r"/exclude/")

    def test_gitignore_used_on_multiple_sources(self) -> None:
        root = Path(DATA_DIR / "gitignore_used_on_multiple_sources")
        expected = [
            root / "dir1" / "b.py",
            root / "dir2" / "b.py",
        ]
        src = [root / "dir1", root / "dir2"]
        assert_collected_sources(src, expected, root=root)

    @patch("black.find_project_root", lambda *args: (THIS_DIR.resolve(), None))
    def test_exclude_for_issue_1572(self) -> None:
        # Exclude shouldn't touch files that were explicitly given to Black through the
        # CLI. Exclude is supposed to only apply to the recursive discovery of files.
        # https://github.com/psf/black/issues/1572
        path = DATA_DIR / "include_exclude_tests"
        src = [path / "b/exclude/a.py"]
        expected = [path / "b/exclude/a.py"]
        assert_collected_sources(src, expected, include="", exclude=r"/exclude/|a\.py")

    def test_gitignore_exclude(self) -> None:
        path = THIS_DIR / "data" / "include_exclude_tests"
        include = re.compile(r"\.pyi?$")
        exclude = re.compile(r"")
        report = black.Report()
        gitignore = GitIgnoreSpec.from_lines(
            ["exclude/", ".definitely_exclude", "!exclude/still_exclude/"]
        )
        sources: list[Path] = []
        expected = [
            Path(path / "b/dont_exclude/a.py"),
            Path(path / "b/dont_exclude/a.pyi"),
        ]
        this_abs = THIS_DIR.resolve()
        sources.extend(
            black.gen_python_files(
                path.iterdir(),
                this_abs,
                include,
                exclude,
                None,
                None,
                report,
                {path: gitignore},
                verbose=False,
                quiet=False,
            )
        )
        assert sorted(expected) == sorted(sources)

    def test_gitignore_reinclude(self) -> None:
        path = THIS_DIR / "data" / "include_exclude_tests"
        include = re.compile(r"\.pyi?$")
        exclude = re.compile(r"")
        report = black.Report()
        gitignore = GitIgnoreSpec.from_lines(
            ["*/exclude/*", ".definitely_exclude", "!*/exclude/still_exclude/"]
        )
        sources: list[Path] = []
        expected = [
            Path(path / "b/dont_exclude/a.py"),
            Path(path / "b/dont_exclude/a.pyi"),
            Path(path / "b/exclude/still_exclude/a.py"),
            Path(path / "b/exclude/still_exclude/a.pyi"),
        ]
        this_abs = THIS_DIR.resolve()
        sources.extend(
            black.gen_python_files(
                path.iterdir(),
                this_abs,
                include,
                exclude,
                None,
                None,
                report,
                {path: gitignore},
                verbose=False,
                quiet=False,
            )
        )
        assert sorted(expected) == sorted(sources)

    def test_gitignore_reinclude_root(self) -> None:
        path = THIS_DIR / "data" / "include_exclude_tests" / "b"
        include = re.compile(r"\.pyi?$")
        exclude = re.compile(r"")
        report = black.Report()
        gitignore = GitIgnoreSpec.from_lines(
            ["exclude/*", ".definitely_exclude", "!exclude/still_exclude/"]
        )
        sources: list[Path] = []
        expected = [
            Path(path / "dont_exclude/a.py"),
            Path(path / "dont_exclude/a.pyi"),
            Path(path / "exclude/still_exclude/a.py"),
            Path(path / "exclude/still_exclude/a.pyi"),
        ]
        this_abs = THIS_DIR.resolve()
        sources.extend(
            black.gen_python_files(
                path.iterdir(),
                this_abs,
                include,
                exclude,
                None,
                None,
                report,
                {path: gitignore},
                verbose=False,
                quiet=False,
            )
        )
        assert sorted(expected) == sorted(sources)

    def test_nested_gitignore(self) -> None:
        path = Path(THIS_DIR / "data" / "nested_gitignore_tests")
        include = re.compile(r"\.pyi?$")
        exclude = re.compile(r"")
        root_gitignore = black.files.get_gitignore(path)
        report = black.Report()
        expected: list[Path] = [
            Path(path / "x.py"),
            Path(path / "root/b.py"),
            Path(path / "root/c.py"),
            Path(path / "root/child/c.py"),
        ]
        this_abs = THIS_DIR.resolve()
        sources = list(
            black.gen_python_files(
                path.iterdir(),
                this_abs,
                include,
                exclude,
                None,
                None,
                report,
                {path: root_gitignore},
                verbose=False,
                quiet=False,
            )
        )
        assert sorted(expected) == sorted(sources)

    def test_nested_gitignore_directly_in_source_directory(self) -> None:
        # https://github.com/psf/black/issues/2598
        path = Path(DATA_DIR / "nested_gitignore_tests")
        src = Path(path / "root" / "child")
        expected = [src / "a.py", src / "c.py"]
        assert_collected_sources([src], expected)

    def test_invalid_gitignore(self) -> None:
        path = THIS_DIR / "data" / "invalid_gitignore_tests"
        empty_config = path / "pyproject.toml"
        result = BlackRunner().invoke(
            black.main, ["--verbose", "--config", str(empty_config), str(path)]
        )
        assert result.exit_code == 1
        assert result.stderr_bytes is not None

        gitignore = path / ".gitignore"
        assert re.search(
            f"Could not parse {gitignore}".replace("\\", "\\\\"),
            result.stderr_bytes.decode(),
            re.IGNORECASE if isinstance(gitignore, WindowsPath) else 0,
        )

    def test_invalid_nested_gitignore(self) -> None:
        path = THIS_DIR / "data" / "invalid_nested_gitignore_tests"
        empty_config = path / "pyproject.toml"
        result = BlackRunner().invoke(
            black.main, ["--verbose", "--config", str(empty_config), str(path)]
        )
        assert result.exit_code == 1
        assert result.stderr_bytes is not None

        gitignore = path / "a" / ".gitignore"
        assert re.search(
            f"Could not parse {gitignore}".replace("\\", "\\\\"),
            result.stderr_bytes.decode(),
            re.IGNORECASE if isinstance(gitignore, WindowsPath) else 0,
        )

    def test_gitignore_that_ignores_subfolders(self) -> None:
        # If gitignore with */* is in root
        root = Path(DATA_DIR / "ignore_subfolders_gitignore_tests" / "subdir")
        expected = [root / "b.py"]
        assert_collected_sources([root], expected, root=root)

        # If .gitignore with */* is nested
        root = Path(DATA_DIR / "ignore_subfolders_gitignore_tests")
        expected = [
            root / "a.py",
            root / "subdir" / "b.py",
        ]
        assert_collected_sources([root], expected, root=root)

        # If command is executed from outer dir
        root = Path(DATA_DIR / "ignore_subfolders_gitignore_tests")
        target = root / "subdir"
        expected = [target / "b.py"]
        assert_collected_sources([target], expected, root=root)

    def test_gitignore_that_ignores_directory(self) -> None:
        # If gitignore with a directory is in root
        root = Path(DATA_DIR, "ignore_directory_gitignore_tests")
        expected = [root / "z.py"]
        assert_collected_sources([root], expected, root=root)

    def test_gitignore_with_utf8_bom(self) -> None:
        # Git skips a UTF-8 byte order mark at the start of a .gitignore, so the first
        # pattern still applies. Some Windows tools save files with one.
        with TemporaryDirectory() as tempdir:
            root = Path(tempdir).resolve()
            (root / ".gitignore").write_bytes("ignored/\n".encode("utf-8-sig"))
            (root / "ignored").mkdir()
            (root / "ignored" / "a.py").write_text("a = 1\n", encoding="utf-8")
            (root / "kept.py").write_text("b = 2\n", encoding="utf-8")
            nested = root / "nested"
            nested.mkdir()
            (nested / ".gitignore").write_bytes("skip.py\n".encode("utf-8-sig"))
            (nested / "skip.py").write_text("c = 3\n", encoding="utf-8")
            (nested / "kept.py").write_text("d = 4\n", encoding="utf-8")

            expected = [root / "kept.py", nested / "kept.py"]
            assert_collected_sources([root], expected, root=root)

    def test_empty_include(self) -> None:
        path = DATA_DIR / "include_exclude_tests"
        src = [path]
        expected = [
            Path(path / "b/exclude/a.pie"),
            Path(path / "b/exclude/a.py"),
            Path(path / "b/exclude/a.pyi"),
            Path(path / "b/exclude/still_exclude/a.pie"),
            Path(path / "b/exclude/still_exclude/a.py"),
            Path(path / "b/exclude/still_exclude/a.pyi"),
            Path(path / "b/dont_exclude/a.pie"),
            Path(path / "b/dont_exclude/a.py"),
            Path(path / "b/dont_exclude/a.pyi"),
            Path(path / "b/.definitely_exclude/a.pie"),
            Path(path / "b/.definitely_exclude/a.py"),
            Path(path / "b/.definitely_exclude/a.pyi"),
            Path(path / ".gitignore"),
            Path(path / "pyproject.toml"),
        ]
        # Setting exclude explicitly to an empty string to block .gitignore usage.
        assert_collected_sources(src, expected, include="", exclude="")

    def test_include_absolute_path(self) -> None:
        path = DATA_DIR / "include_exclude_tests"
        src = [path]
        expected = [
            Path(path / "b/dont_exclude/a.pie"),
        ]
        assert_collected_sources(
            src, expected, root=path, include=r"^/b/dont_exclude/a\.pie$", exclude=""
        )

    def test_exclude_absolute_path(self) -> None:
        path = DATA_DIR / "include_exclude_tests"
        src = [path]
        expected = [
            Path(path / "b/dont_exclude/a.py"),
            Path(path / "b/exclude/still_exclude/a.py"),
            Path(path / "b/.definitely_exclude/a.py"),
        ]
        assert_collected_sources(
            src, expected, root=path, include=r"\.py$", exclude=r"^/b/exclude/a\.py$"
        )

    def test_extend_exclude(self) -> None:
        path = DATA_DIR / "include_exclude_tests"
        src = [path]
        expected = [
            Path(path / "b/exclude/a.py"),
            Path(path / "b/exclude/still_exclude/a.py"),
            Path(path / "b/dont_exclude/a.py"),
        ]
        assert_collected_sources(
            src, expected, exclude=r"\.pyi$", extend_exclude=r"\.definitely_exclude"
        )

    @pytest.mark.incompatible_with_mypyc
    def test_symlinks(self) -> None:
        root = THIS_DIR.resolve()
        include = re.compile(black.DEFAULT_INCLUDES)
        exclude = re.compile(black.DEFAULT_EXCLUDES)
        report = black.Report()
        gitignore = GitIgnoreSpec.from_lines([])

        regular = MagicMock()
        regular.relative_to.return_value = Path("regular.py")
        regular.resolve.return_value = root / "regular.py"
        regular.is_dir.return_value = False
        regular.is_file.return_value = True

        outside_root_symlink = MagicMock()
        outside_root_symlink.relative_to.return_value = Path("symlink.py")
        outside_root_symlink.resolve.return_value = Path("/nowhere")
        outside_root_symlink.is_dir.return_value = False
        outside_root_symlink.is_file.return_value = True

        ignored_symlink = MagicMock()
        ignored_symlink.relative_to.return_value = Path(".mypy_cache") / "symlink.py"
        ignored_symlink.is_dir.return_value = False
        ignored_symlink.is_file.return_value = True

        # A symlink that has an excluded name, but points to an included name
        symlink_excluded_name = MagicMock()
        symlink_excluded_name.relative_to.return_value = Path("excluded_name")
        symlink_excluded_name.resolve.return_value = root / "included_name.py"
        symlink_excluded_name.is_dir.return_value = False
        symlink_excluded_name.is_file.return_value = True

        # A symlink that has an included name, but points to an excluded name
        symlink_included_name = MagicMock()
        symlink_included_name.relative_to.return_value = Path("included_name.py")
        symlink_included_name.resolve.return_value = root / "excluded_name"
        symlink_included_name.is_dir.return_value = False
        symlink_included_name.is_file.return_value = True

        path = MagicMock()
        path.iterdir.return_value = [
            regular,
            outside_root_symlink,
            ignored_symlink,
            symlink_excluded_name,
            symlink_included_name,
        ]

        files = list(
            black.gen_python_files(
                path.iterdir(),
                root,
                include,
                exclude,
                None,
                None,
                report,
                {path: gitignore},
                verbose=False,
                quiet=False,
            )
        )
        assert files == [regular, symlink_included_name]

        path.iterdir.assert_called_once()
        outside_root_symlink.resolve.assert_called_once()
        ignored_symlink.resolve.assert_not_called()

    def test_get_sources_symlink_and_force_exclude(self) -> None:
        with TemporaryDirectory() as tempdir:
            tmp = Path(tempdir).resolve()
            actual = tmp / "actual"
            actual.mkdir()
            symlink = tmp / "symlink"
            symlink_or_skip(symlink, actual)

            actual_proj = actual / "project"
            actual_proj.mkdir()
            (actual_proj / "module.py").write_text("print('hello')", encoding="utf-8")

            symlink_proj = symlink / "project"

            with change_directory(symlink_proj):
                assert_collected_sources(
                    src=["module.py"],
                    root=symlink_proj.resolve(),
                    expected=["module.py"],
                )

                absolute_module = symlink_proj / "module.py"
                assert_collected_sources(
                    src=[absolute_module],
                    root=symlink_proj.resolve(),
                    expected=[absolute_module],
                )

                # a few tricky tests for force_exclude
                flat_symlink = symlink_proj / "symlink_module.py"
                symlink_or_skip(flat_symlink, actual_proj / "module.py")
                assert_collected_sources(
                    src=[flat_symlink],
                    root=symlink_proj.resolve(),
                    force_exclude=r"/symlink_module.py",
                    expected=[],
                )

                target = actual_proj / "target"
                target.mkdir()
                (target / "another.py").write_text("print('hello')", encoding="utf-8")
                symlink_or_skip(symlink_proj / "nested", target)

                assert_collected_sources(
                    src=[symlink_proj / "nested" / "another.py"],
                    root=symlink_proj.resolve(),
                    force_exclude=r"nested",
                    expected=[],
                )
                assert_collected_sources(
                    src=[symlink_proj / "nested" / "another.py"],
                    root=symlink_proj.resolve(),
                    force_exclude=r"target",
                    expected=[symlink_proj / "nested" / "another.py"],
                )

    def test_get_sources_force_exclude_with_parent_dir_path(self) -> None:
        with TemporaryDirectory() as tempdir:
            root = Path(tempdir).resolve()
            (root / "pyproject.toml").write_text("[tool.black]", encoding="utf-8")
            (root / "src").mkdir()
            (root / "generated").mkdir()
            (root / "generated" / "gen.py").write_text("x = 1", encoding="utf-8")
            (root / "other").mkdir()
            (root / "other" / "ok.py").write_text("x = 1", encoding="utf-8")

            srcs: list[str | Path] = [
                "../generated/gen.py",
                root / "src" / ".." / "generated" / "gen.py",
            ]
            with change_directory(root / "src"):
                for src in srcs:
                    assert_collected_sources(
                        src=[src],
                        root=root,
                        force_exclude=r"^/generated/",
                        expected=[],
                    )
                assert_collected_sources(
                    src=["-"],
                    root=root,
                    force_exclude=r"^/generated/",
                    stdin_filename="../generated/gen.py",
                    expected=[],
                )
                assert_collected_sources(
                    src=["../other/ok.py"],
                    root=root,
                    force_exclude=r"^/generated/",
                    expected=["../other/ok.py"],
                )

    def test_get_sources_parent_dir_path_through_symlink(self) -> None:
        # link/../../a/x/mod.py is root/a/x/mod.py on disk, but collapsing the
        # ".." without following the symlink would leave the root.
        with TemporaryDirectory() as tempdir:
            root = Path(tempdir).resolve() / "root"
            (root / "a" / "b").mkdir(parents=True)
            (root / "a" / "x").mkdir()
            (root / "a" / "x" / "mod.py").write_text("x = 1", encoding="utf-8")
            (root / "pyproject.toml").write_text("[tool.black]", encoding="utf-8")
            symlink_or_skip(root / "link", root / "a" / "b")

            # Windows removes ".." before following symlinks, so there the path
            # points outside the root to a file that doesn't exist.
            src = "link/../../a/x/mod.py"
            expected = [] if sys.platform == "win32" else [src]
            with change_directory(root):
                assert_collected_sources(
                    src=[src],
                    root=root,
                    force_exclude=r"^/generated/",
                    expected=expected,
                )

    def test_get_sources_with_stdin_symlink_outside_root(
        self,
    ) -> None:
        with TemporaryDirectory() as tempdir:
            tmp = Path(tempdir).resolve()

            root = tmp / "root"
            root.mkdir()
            (root / "pyproject.toml").write_text("[tool.black]", encoding="utf-8")

            target = tmp / "outside_root" / "a.py"
            target.parent.mkdir()
            target.write_text("print('hello')", encoding="utf-8")
            symlink_or_skip(root / "a.py", target)

            stdin_filename = str(root / "a.py")
            assert_collected_sources(
                root=root,
                src=["-"],
                expected=[],
                stdin_filename=stdin_filename,
            )

    def test_get_sources_with_stdin(self) -> None:
        src = ["-"]
        expected = ["-"]
        assert_collected_sources(
            src,
            root=THIS_DIR.resolve(),
            expected=expected,
            include="",
            exclude=r"/exclude/|a\.py",
        )

    def test_get_sources_with_stdin_filename(self) -> None:
        src = ["-"]
        stdin_filename = str(THIS_DIR / "data/collections.py")
        expected = [f"__BLACK_STDIN_FILENAME__{stdin_filename}"]
        assert_collected_sources(
            src,
            root=THIS_DIR.resolve(),
            expected=expected,
            exclude=r"/exclude/a\.py",
            stdin_filename=stdin_filename,
        )

    def test_get_sources_with_stdin_filename_and_exclude(self) -> None:
        # Exclude shouldn't exclude stdin_filename since it is mimicking the
        # file being passed directly. This is the same as
        # test_exclude_for_issue_1572
        path = DATA_DIR / "include_exclude_tests"
        src = ["-"]
        stdin_filename = str(path / "b/exclude/a.py")
        expected = [f"__BLACK_STDIN_FILENAME__{stdin_filename}"]
        assert_collected_sources(
            src,
            root=THIS_DIR.resolve(),
            expected=expected,
            exclude=r"/exclude/|a\.py",
            stdin_filename=stdin_filename,
        )

    def test_get_sources_with_stdin_filename_and_extend_exclude(self) -> None:
        # Extend exclude shouldn't exclude stdin_filename since it is mimicking the
        # file being passed directly. This is the same as
        # test_exclude_for_issue_1572
        src = ["-"]
        path = THIS_DIR / "data" / "include_exclude_tests"
        stdin_filename = str(path / "b/exclude/a.py")
        expected = [f"__BLACK_STDIN_FILENAME__{stdin_filename}"]
        assert_collected_sources(
            src,
            root=THIS_DIR.resolve(),
            expected=expected,
            extend_exclude=r"/exclude/|a\.py",
            stdin_filename=stdin_filename,
        )

    def test_get_sources_with_stdin_filename_and_force_exclude(self) -> None:
        # Force exclude should exclude the file when passing it through
        # stdin_filename
        path = THIS_DIR / "data" / "include_exclude_tests"
        stdin_filename = str(path / "b/exclude/a.py")
        assert_collected_sources(
            src=["-"],
            root=THIS_DIR.resolve(),
            expected=[],
            force_exclude=r"/exclude/|a\.py",
            stdin_filename=stdin_filename,
        )

    def test_get_sources_with_stdin_filename_and_force_exclude_and_symlink(
        self,
    ) -> None:
        # Force exclude should exclude a symlink based on the symlink, not its target
        with TemporaryDirectory() as tempdir:
            tmp = Path(tempdir).resolve()
            (tmp / "exclude").mkdir()
            (tmp / "exclude" / "a.py").write_text("print('hello')", encoding="utf-8")
            symlink_or_skip(tmp / "symlink.py", tmp / "exclude" / "a.py")

            stdin_filename = str(tmp / "symlink.py")
            expected = [f"__BLACK_STDIN_FILENAME__{stdin_filename}"]
            with change_directory(tmp):
                assert_collected_sources(
                    src=["-"],
                    root=tmp,
                    expected=expected,
                    force_exclude=r"exclude/a\.py",
                    stdin_filename=stdin_filename,
                )


class TestDeFactoAPI:
    """Test that certain symbols that are commonly used externally keep working.

    We don't (yet) formally expose an API (see issue #779), but we should endeavor to
    keep certain functions that external users commonly rely on working.

    """

    def test_format_str(self) -> None:
        # format_str and Mode should keep working
        assert (
            black.format_str("print('hello')", mode=black.Mode()) == 'print("hello")\n'
        )

        # you can pass line length
        assert (
            black.format_str("print('hello')", mode=black.Mode(line_length=42))
            == 'print("hello")\n'
        )

        # invalid input raises InvalidInput
        with pytest.raises(black.InvalidInput):
            black.format_str("syntax error", mode=black.Mode())

    def test_format_file_contents(self) -> None:
        # You probably should be using format_str() instead, but let's keep
        # this one around since people do use it
        assert (
            black.format_file_contents("x=1", fast=True, mode=black.Mode()) == "x = 1\n"
        )

        with pytest.raises(black.NothingChanged):
            black.format_file_contents("x = 1\n", fast=True, mode=black.Mode())

    def test_subscript_chain_long_line_performance(self) -> None:
        # Issue #5270: consecutive subscript trailers should not trigger quadratic
        # RHS omit search. Without pruning unreachable omits, right_hand_split is
        # called quadratically (>2500 times for n=100). With prefix pruning, calls
        # remain linearly bounded (O(n)).
        n = 100
        code = "x = a" + "".join(f"[{i}]" for i in range(n))
        with patch(
            "black.linegen.right_hand_split", wraps=black.linegen.right_hand_split
        ) as mock_rhs:
            black.format_str(code, mode=black.Mode())
        assert mock_rhs.call_count < 2 * n


class TestASTSafety(BlackBaseTestCase):
    def check_ast_equivalence(
        self, source: str, dest: str, *, should_fail: bool = False
    ) -> None:
        # If we get a failure, make sure it's not because the code itself
        # is invalid, since that will also cause assert_equivalent() to throw
        # ASTSafetyError.
        source = textwrap.dedent(source)
        dest = textwrap.dedent(dest)
        black.parse_ast(source)
        black.parse_ast(dest)
        if should_fail:
            with self.assertRaises(ASTSafetyError):
                black.assert_equivalent(source, dest)
        else:
            black.assert_equivalent(source, dest)

    def test_assert_equivalent_basic(self) -> None:
        self.check_ast_equivalence("{}", "None", should_fail=True)
        self.check_ast_equivalence("1+2", "1    +   2")
        self.check_ast_equivalence("hi # comment", "hi")

    def test_assert_equivalent_del(self) -> None:
        self.check_ast_equivalence("del (a, b)", "del a, b")

    def test_assert_equivalent_strings(self) -> None:
        self.check_ast_equivalence('x = "x"', 'x = " x "', should_fail=True)
        self.check_ast_equivalence(
            '''
            """docstring  """
            ''',
            '''
            """docstring"""
            ''',
        )
        self.check_ast_equivalence(
            '''
            """docstring  """
            ''',
            '''
            """ddocstring"""
            ''',
            should_fail=True,
        )
        self.check_ast_equivalence(
            '''
            class A:
                """

                docstring


                """
            ''',
            '''
            class A:
                """docstring"""
            ''',
        )
        self.check_ast_equivalence(
            """
            def f():
                " docstring  "
            """,
            '''
            def f():
                """docstring"""
            ''',
        )
        self.check_ast_equivalence(
            """
            async def f():
                "   docstring  "
            """,
            '''
            async def f():
                """docstring"""
            ''',
        )
        self.check_ast_equivalence(
            """
            if __name__ == "__main__":
                "  docstring-like  "
            """,
            '''
            if __name__ == "__main__":
                """docstring-like"""
            ''',
        )
        self.check_ast_equivalence(r'def f(): r" \n "', r'def f(): "\\n"')
        self.check_ast_equivalence('try: pass\nexcept: " x "', 'try: pass\nexcept: "x"')

        self.check_ast_equivalence(
            'def foo(): return " x "', 'def foo(): return "x"', should_fail=True
        )

    def test_assert_equivalent_fstring(self) -> None:
        major, minor = sys.version_info[:2]
        if major < 3 or (major == 3 and minor < 12):
            pytest.skip("relies on 3.12+ syntax")
        # https://github.com/psf/black/issues/4268
        self.check_ast_equivalence(
            """print(f"{"|".join([a,b,c])}")""",
            """print(f"{" | ".join([a,b,c])}")""",
            should_fail=True,
        )
        self.check_ast_equivalence(
            """print(f"{"|".join(['a','b','c'])}")""",
            """print(f"{" | ".join(['a','b','c'])}")""",
            should_fail=True,
        )

    def test_equivalency_ast_parse_failure_includes_error(self) -> None:
        with pytest.raises(SourceASTParseError) as err:
            black.assert_equivalent("a«»a  = 1", "a«»a  = 1")

        err.match("--safe")
        # Unfortunately the SyntaxError message has changed in newer versions so we
        # can't match it directly.
        err.match("invalid character")
        err.match(r"\(<unknown>, line 1\)")

    def test_target_version_exceeds_runtime_warning(self) -> None:
        max_target = max(TargetVersion, key=lambda tv: tv.value)
        if sys.version_info[1] >= max_target.value:
            pytest.skip("no target version higher than runtime available")
        target_name = f"py3{sys.version_info[1] + 1}"
        code = "x = 1\n"
        args = ["--target-version", target_name, "--code", code]
        result = BlackRunner().invoke(black.main, args)
        stderr = result.stderr_bytes.decode() if result.stderr_bytes else ""
        assert "Warning:" in stderr

    def test_target_version_exceeds_runtime_no_warning_with_fast(self) -> None:
        max_target = max(TargetVersion, key=lambda tv: tv.value)
        if sys.version_info[1] >= max_target.value:
            pytest.skip("no target version higher than runtime available")
        target_name = f"py3{sys.version_info[1] + 1}"
        code = "x = 1\n"
        args = ["--fast", "--target-version", target_name, "--code", code]
        result = BlackRunner().invoke(black.main, args)
        stderr = result.stderr_bytes.decode() if result.stderr_bytes else ""
        assert "Warning:" not in stderr

    def test_target_version_at_runtime_no_warning(self) -> None:
        current_minor = sys.version_info[1]
        target_name = f"py3{current_minor}"
        code = "x = 1\n"
        args = ["--target-version", target_name, "--code", code]
        result = BlackRunner().invoke(black.main, args)
        stderr = result.stderr_bytes.decode() if result.stderr_bytes else ""
        assert "Warning:" not in stderr

    def test_mixed_target_versions_with_runtime_no_warning(self) -> None:
        """Regression test for #5164: no spurious warning when target includes
        the runtime version alongside higher versions."""
        current_minor = sys.version_info[1]
        higher_target = f"py3{current_minor + 1}"
        runtime_target = f"py3{current_minor}"
        code = "x = 1\n"
        args = [
            "--target-version",
            runtime_target,
            "--target-version",
            higher_target,
            "--code",
            code,
        ]
        result = BlackRunner().invoke(black.main, args)
        stderr = result.stderr_bytes.decode() if result.stderr_bytes else ""
        assert "Warning:" not in stderr

    @pytest.mark.incompatible_with_mypyc
    def test_target_version_exceeds_runtime_clear_error_message(self) -> None:
        max_target = max(TargetVersion, key=lambda tv: tv.value)
        if sys.version_info[1] >= max_target.value:
            pytest.skip("no target version higher than runtime available")
        future_target = TargetVersion[f"PY3{sys.version_info[1] + 1}"]
        mode = Mode(target_versions={future_target})
        with patch.object(
            black,
            "assert_equivalent",
            side_effect=ASTSafetyError("mocked parse failure"),
        ):
            with pytest.raises(ASTSafetyError) as exc_info:
                black.check_stability_and_equivalence("x = 1\n", "x = 1\n", mode=mode)
            assert "INTERNAL ERROR" not in str(exc_info.value)


try:
    with open(black.__file__, encoding="utf-8") as _bf:
        black_source_lines = _bf.readlines()
except UnicodeDecodeError:
    if not black.COMPILED:
        raise


def tracefunc(
    frame: types.FrameType, event: str, arg: Any
) -> Callable[[types.FrameType, str, Any], Any]:
    """Show function calls `from black/__init__.py` as they happen.

    Register this with `sys.settrace()` in a test you're debugging.
    """
    if event != "call":
        return tracefunc

    stack = len(inspect.stack()) - 19
    stack *= 2
    filename = frame.f_code.co_filename
    lineno = frame.f_lineno
    func_sig_lineno = lineno - 1
    funcname = black_source_lines[func_sig_lineno].strip()
    while funcname.startswith("@"):
        func_sig_lineno += 1
        funcname = black_source_lines[func_sig_lineno].strip()
    if "black/__init__.py" in filename:
        print(f"{' ' * stack}{lineno}:{funcname}")
    return tracefunc


def test_supports_feature_requires_target_version() -> None:
    from black.mode import Feature, supports_feature

    with pytest.raises(ValueError, match="At least one target Python version"):
        supports_feature(set(), Feature.TRAILING_COMMA_IN_CALL)


def test_cache_stat_error_is_a_miss(tmp_path: Path) -> None:
    """An OSError when checking the cache file (e.g. file name too long,
    see #4172 and #4174) must be a cache miss, not a formatting failure."""
    from unittest.mock import patch

    cache_file = get_cache_file(DEFAULT_MODE, tmp_path)
    with patch.object(type(cache_file), "exists", side_effect=OSError("too long")):
        cache = black.Cache.read(DEFAULT_MODE, tmp_path)
    assert cache.file_data == {}


def test_find_project_root_hg_directory(tmp_path: Path) -> None:
    """A .hg directory marks the project root, like .git (files.py 99-101)."""
    repo = tmp_path / "repo"
    src = repo / "src"
    src.mkdir(parents=True)
    (repo / ".hg").mkdir()
    src_file = src / "foo.py"
    src_file.touch()
    assert black.find_project_root((src_file,)) == (repo.resolve(), ".hg directory")


def test_symlink_outside_root_is_reported(tmp_path: Path) -> None:
    """A symlink outside the root is ignored and reported (files.py 300-305)."""
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside.py"
    outside.write_text("x = 1\n", encoding="utf-8")
    link = root / "link.py"
    symlink_or_skip(link, outside)
    report = MagicMock()
    assert black.files.resolves_outside_root_or_cannot_stat(link, root, report) is True
    report.path_ignored.assert_called_once_with(
        link, f"is a symbolic link that points outside {root}"
    )
    assert black.files.resolves_outside_root_or_cannot_stat(link, root) is True


def test_unresolvable_path_is_reported(tmp_path: Path) -> None:
    """A path that cannot be resolved is ignored as unreadable (files.py 292-297)."""
    report = MagicMock()
    with patch.object(Path, "resolve", side_effect=OSError("cannot stat")):
        assert (
            black.files.resolves_outside_root_or_cannot_stat(
                tmp_path / "f.py", tmp_path, report
            )
            is True
        )
    reason = report.path_ignored.call_args[0][1]
    assert reason.startswith("cannot be read because")
    with patch.object(Path, "resolve", side_effect=OSError("cannot stat")):
        assert (
            black.files.resolves_outside_root_or_cannot_stat(
                tmp_path / "g.py", tmp_path
            )
            is True
        )


def test_ipynb_skipped_without_jupyter_deps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A notebook is skipped without Jupyter dependencies (files.py 443-446)."""
    monkeypatch.setattr(
        "black.files.jupyter_dependencies_are_installed", lambda warn: False
    )
    notebook = tmp_path / "notebook.ipynb"
    notebook.write_text("{}", encoding="utf-8")
    report = MagicMock()
    sources = list(
        black.files.gen_python_files(
            [tmp_path],
            tmp_path,
            include=DEFAULT_INCLUDE,
            exclude=DEFAULT_EXCLUDE,
            extend_exclude=None,
            force_exclude=None,
            report=report,
            gitignore_dict=None,
            verbose=False,
            quiet=False,
        )
    )
    assert sources == []


def test_force_exclude_skips_file(tmp_path: Path) -> None:
    """A file matching --force-exclude is skipped and reported (files.py 412-415)."""
    src = tmp_path / "skipme.py"
    src.write_text("x = 1\n", encoding="utf-8")
    report = MagicMock()
    sources = list(
        black.files.gen_python_files(
            [tmp_path],
            tmp_path,
            include=DEFAULT_INCLUDE,
            exclude=DEFAULT_EXCLUDE,
            extend_exclude=None,
            force_exclude=re.compile(r"skipme"),
            report=report,
            gitignore_dict=None,
            verbose=False,
            quiet=False,
        )
    )
    assert sources == []
    report.path_ignored.assert_called_once_with(
        src, "matches the --force-exclude regular expression"
    )


def test_write_github_outputs_unwritable_is_ignored(tmp_path: Path) -> None:
    """An unwritable GitHub outputs file is silently skipped (report.py 136-137)."""
    report = Report()
    report.done(Path("f1"), black.Changed.NO)
    report.write_github_outputs(tmp_path)
