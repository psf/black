import sys
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

PLUGIN = Path(__file__).parent.parent / "autoload" / "black.vim"


class Buffer(list[str]):
    """A stand-in for a Vim buffer that remembers which of its lines were replaced."""

    def __init__(self, name: str, lines: list[str]) -> None:
        super().__init__(lines)
        self.name = name
        self.replaced: list[str] = []

    def __setitem__(self, key: Any, value: Any) -> None:
        self.replaced += self[key] if isinstance(key, slice) else [self[key]]
        super().__setitem__(key, value)


def format_buffer(buffer: Buffer, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = {
        "@%": buffer.name,
        "g:black_use_virtualenv ? 'true' : 'false'": "false",
        "g:black_linelength": "88",
    }
    vim = MagicMock()
    vim.eval.side_effect = lambda expression: settings.get(expression, "0")
    vim.current.buffer = buffer
    monkeypatch.setitem(sys.modules, "vim", vim)

    script = PLUGIN.read_text(encoding="utf-8")
    source = script.split("python3 << EndPython3\n")[1].split("EndPython3\n")[0]
    namespace: dict[str, Any] = {}
    exec(source, namespace)
    namespace["Black"]()


def test_only_changed_lines_are_replaced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    buffer = Buffer(
        str(tmp_path / "file.py"),
        ["import os", "x  =  1", "y = 2", "z = f(1,", "      2)", "def f(): pass"],
    )
    format_buffer(buffer, monkeypatch)
    assert buffer == [
        "import os",
        "",
        "x = 1",
        "y = 2",
        "z = f(1, 2)",
        "",
        "",
        "def f():",
        "    pass",
    ]
    # Replacing these would delete their marks
    assert "import os" not in buffer.replaced
    assert "y = 2" not in buffer.replaced
