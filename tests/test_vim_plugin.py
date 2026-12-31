import sys
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

PLUGIN = Path(__file__).parent.parent / "autoload" / "black.vim"


class Buffer(list[str]):
    """A stand-in for a Vim buffer."""

    def __init__(self, name: str, lines: list[str]) -> None:
        super().__init__(lines)
        self.name = name


@pytest.mark.parametrize(
    "kwargs, expected",
    [
        ({}, ["a = 1", "b = 2", "c = 3"]),
        ({"lines": "2-2"}, ["a  =  1", "b = 2", "c  =  3"]),
        ({"lines": "2-3"}, ["a  =  1", "b = 2", "c = 3"]),
    ],
)
def test_format_lines(
    kwargs: dict[str, str],
    expected: list[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buffer = Buffer(str(tmp_path / "file.py"), ["a  =  1", "b  =  2", "c  =  3"])
    settings = {
        "@%": buffer.name,
        "g:black_use_virtualenv ? 'true' : 'false'": "false",
        "g:black_linelength": "88",
        "g:black_target_version": "",
    }
    vim = MagicMock()
    vim.eval.side_effect = lambda expression: settings.get(expression, "0")
    vim.current.buffer = buffer
    monkeypatch.setitem(sys.modules, "vim", vim)

    script = PLUGIN.read_text(encoding="utf-8")
    source = script.split("python3 << EndPython3\n")[1].split("EndPython3\n")[0]
    namespace: dict[str, Any] = {}
    exec(source, namespace)
    namespace["Black"](**kwargs)
    assert buffer == expected
