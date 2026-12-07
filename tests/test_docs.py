"""

Test that the docs are up to date.

"""

import re
from collections.abc import Sequence
from itertools import islice
from pathlib import Path

import pytest

from black.mode import UNSTABLE_FEATURES, Preview

DOCS_PATH = Path("docs/the_black_code_style/future_style.md")


def check_feature_list(
    lines: Sequence[str], expected_feature_names: list[str], label: str
) -> str | None:
    start_index = lines.index(f"## {label} style\n")
    if start_index == -1:
        return (
            f"Could not find the {label} features section in {DOCS_PATH}. "
            f'Ensure the "{label} style" heading is present.'
        )
    errors = []
    index = 0
    for line in islice(lines, start_index + 1, None):
        if line.startswith("## "):
            break
        if not line.startswith("### "):
            continue

        match = re.search(r"^### `([a-z\d_]+)`$", line)
        if not match:
            continue
        if expected_feature_names[index] != match.group(1):
            return (
                f"Expected {expected_feature_names[index]} feature, found"
                f" {match.group(1)} feature. Please ensure the {label} features"
                f" list is updated and sorted in {DOCS_PATH}"
            )
        index += 1

    if index != len(expected_feature_names):
        missing = ", ".join(expected_feature_names[index:])
        return (
            f"The following features are missing from the list of {label} features:"
            f" {missing}. Please document them under the {label}-features label in"
            f" {DOCS_PATH}"
        )
    else:
        return None


def test_feature_lists_are_up_to_date() -> None:
    repo_root = Path(__file__).parent.parent
    if not (repo_root / "docs").exists():
        pytest.skip("docs not found")
    with (repo_root / DOCS_PATH).open(encoding="utf-8") as f:
        future_style = f.readlines()
    preview_error = check_feature_list(
        future_style,
        sorted(feature.name for feature in set(Preview) - UNSTABLE_FEATURES),
        "Preview",
    )
    assert preview_error is None, preview_error
    unstable_error = check_feature_list(
        future_style, sorted(feature.name for feature in UNSTABLE_FEATURES), "Unstable"
    )
    assert unstable_error is None, unstable_error
