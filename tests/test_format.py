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


@pytest.mark.incompatible_with_mypyc
def test_safe_format_reuses_stability_check() -> None:
    with patch("black._format_str_once", wraps=black._format_str_once) as format_once:
        assert (
            black.format_file_contents("x=1", fast=False, mode=black.Mode())
            == "x = 1\n"
        )
    assert format_once.call_count == 2


@pytest.mark.incompatible_with_mypyc
def test_safe_format_checks_stability_when_second_pass_changes() -> None:
    # Both results are equivalent, but the second pass has not reached a fixed point.
    with patch(
        "black._format_str_once", side_effect=["x = 1\n", "x = 1\n\n", "x = 1\n\n"]
    ) as format_once:
        assert (
            black.format_file_contents("x=1", fast=False, mode=black.Mode())
            == "x = 1\n\n"
        )
    assert format_once.call_count == 3


@pytest.mark.incompatible_with_mypyc
def test_safe_format_rejects_unstable_second_pass() -> None:
    with patch(
        "black._format_str_once", side_effect=["x = 1\n", "x = 1\n\n", "x = 1\n"]
    ):
        with pytest.raises(AssertionError, match="produced different code"):
            black.format_file_contents("x=1", fast=False, mode=black.Mode())


@pytest.mark.incompatible_with_mypyc
def test_safe_format_checks_equivalence_when_stable() -> None:
    with patch("black._format_str_once", return_value="x = 2\n") as format_once:
        with pytest.raises(black.ASTSafetyError, match="not equivalent"):
            black.format_file_contents("x=1", fast=False, mode=black.Mode())
    assert format_once.call_count == 2


@pytest.mark.incompatible_with_mypyc
def test_explicit_stability_check_still_formats_destination() -> None:
    with patch("black._format_str_once", return_value="x = 1\n\n") as format_once:
        with pytest.raises(AssertionError, match="produced different code"):
            black.check_stability_and_equivalence("x=1", "x = 1\n", mode=black.Mode())
    format_once.assert_called_once()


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


def test_deeply_nested_parentheses() -> None:
    source = "(" * 800 + "1" + ")" * 800
    formatted = black.format_str(source, mode=black.Mode())
    assert formatted.startswith("(\n")
    assert formatted.endswith("\n)\n")
