import re
from collections.abc import Iterator
from dataclasses import replace
from typing import Any
from unittest.mock import patch

import pytest

import black
from black.mode import TargetVersion
from tests.util import (
    all_data_cases,
    assert_format,
    dump_to_stderr,
    read_data,
    read_data_with_mode,
)


@pytest.fixture(autouse=True)
def patch_dump_to_file(request: Any) -> Iterator[None]:
    with patch("black.dump_to_file", dump_to_stderr):
        yield


def check_file(subdir: str, filename: str, *, data: bool = True) -> None:
    args, source, expected = read_data_with_mode(subdir, filename, data=data)
    assert_format(
        source,
        expected,
        args.mode,
        fast=args.fast,
        minimum_version=args.minimum_version,
        lines=args.lines,
        no_preview_line_length_1=args.no_preview_line_length_1,
    )
    if args.minimum_version is not None:
        major, minor = args.minimum_version
        target_version = TargetVersion[f"PY{major}{minor}"]
        mode = replace(args.mode, target_versions={target_version})
        assert_format(
            source,
            expected,
            mode,
            fast=args.fast,
            minimum_version=args.minimum_version,
            lines=args.lines,
            no_preview_line_length_1=args.no_preview_line_length_1,
        )


@pytest.mark.filterwarnings("ignore:invalid escape sequence.*:DeprecationWarning")
@pytest.mark.parametrize("filename", all_data_cases("cases"))
def test_simple_format(filename: str) -> None:
    check_file("cases", filename)


@pytest.mark.parametrize("filename", all_data_cases("line_ranges_formatted"))
def test_line_ranges_line_by_line(filename: str) -> None:
    args, source, expected = read_data_with_mode("line_ranges_formatted", filename)
    assert (
        source == expected
    ), "Test cases in line_ranges_formatted must already be formatted."
    line_count = len(source.splitlines())
    for line in range(1, line_count + 1):
        assert_format(
            source,
            expected,
            args.mode,
            fast=args.fast,
            minimum_version=args.minimum_version,
            lines=[(line, line)],
        )


# =============== #
# Unusual cases
# =============== #


def test_empty() -> None:
    source = expected = ""
    assert_format(source, expected)


def test_fmt_off_without_fmt_on_before_single_item() -> None:
    # The stable style still crashes on these, and the cases in tests/data/cases are
    # also checked in the other style. They can move there once
    # `end_fmt_off_at_closing_bracket` is stable.
    args, source, expected = read_data_with_mode(
        "miscellaneous", "fmtonoff_without_fmt_on_before_single_item"
    )
    actual = black.format_str(source, mode=args.mode)
    assert actual == expected
    black.assert_equivalent(source, actual)
    black.assert_stable(source, actual, mode=args.mode)


def test_patma_invalid() -> None:
    source, expected = read_data("miscellaneous", "pattern_matching_invalid")
    mode = black.Mode(target_versions={black.TargetVersion.PY310})
    with pytest.raises(black.parsing.InvalidInput) as exc_info:
        assert_format(source, expected, mode, minimum_version=(3, 10))

    exc_info.match(
        re.escape(
            "cannot parse for target version Python 3.10: 10:11\n"
            "        case a := b:\n"
            "              ^\n"
            "ParseError: bad input"
        )
    )


# Compiled builds can handle much deeper nesting before they hit the recursion limit.
@pytest.mark.incompatible_with_mypyc
@pytest.mark.parametrize(
    "source",
    [
        pytest.param("x = " + "(" * 5000 + "1" + ")" * 5000 + "\n", id="parentheses"),
        pytest.param("x = " + "-" * 5000 + "1\n", id="unary operators"),
        pytest.param("x = " + "f(" * 5000 + "1" + ")" * 5000 + "\n", id="calls"),
    ],
)
def test_deeply_nested_input(source: str) -> None:
    with pytest.raises(black.InvalidInput, match="nested too deeply"):
        black.format_str(source, mode=black.Mode())


@pytest.mark.incompatible_with_mypyc
def test_recursion_error_in_second_pass_is_not_an_internal_error() -> None:
    # The first pass can add nesting, so input that gets through it can still be too
    # deep for the second one. The depth at which that happens depends on the
    # interpreter, so simulate it.
    with patch("black._format_str_once", side_effect=["x = 1\n", RecursionError]):
        with pytest.raises(black.InvalidInput, match="nested too deeply") as exc_info:
            black.format_str("x=1\n", mode=black.Mode())
    assert "INTERNAL ERROR" not in str(exc_info.value)
