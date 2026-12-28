"""Tests for the Vim plugin helpers in `autoload/black.vim`."""

import ast
from pathlib import Path
from typing import Any

AUTOLOAD = Path(__file__).resolve().parents[1] / "autoload" / "black.vim"


def _plugin_python() -> str:
    text = AUTOLOAD.read_text(encoding="utf-8")
    start = text.index("python3 << EndPython3\n") + len("python3 << EndPython3\n")
    end = text.index("\nEndPython3")
    return text[start:end]


def _load_plugin_functions() -> dict[str, Any]:
    """Return helper functions from the Vim plugin without initializing it."""
    tree = ast.parse(_plugin_python())
    body: list[ast.stmt] = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            body.append(node)
        elif isinstance(node, ast.Import):
            node.names = [alias for alias in node.names if alias.name != "vim"]
            if node.names:
                body.append(node)
        elif isinstance(node, ast.ImportFrom):
            body.append(node)
    namespace: dict[str, Any] = {}
    exec(
        compile(ast.Module(body=body, type_ignores=[]), str(AUTOLOAD), "exec"),
        namespace,
    )
    return namespace


def test_wrapper_keeps_original_base_executable(tmp_path: Path) -> None:
    wrapper = tmp_path / "python3"
    wrapper.write_bytes(b"#!/bin/sh\nexec real-python\n")
    base = tmp_path / "python3-base"
    base.write_bytes(b"\x7fELF")
    select = _load_plugin_functions()["_select_venv_base_executable"]

    assert select(str(wrapper), str(base)) == str(base)


def test_real_binary_keeps_discovered_executable(tmp_path: Path) -> None:
    discovered = tmp_path / "python3"
    discovered.write_bytes(b"\x7fELF")
    base = tmp_path / "python3-base"
    base.write_bytes(b"\x7fELF")
    select = _load_plugin_functions()["_select_venv_base_executable"]

    assert select(str(discovered), str(base)) == str(discovered)


def test_missing_wrapper_falls_back_to_discovered(tmp_path: Path) -> None:
    missing = tmp_path / "missing-python"
    base = tmp_path / "python3-base"
    base.write_bytes(b"\x7fELF")
    select = _load_plugin_functions()["_select_venv_base_executable"]

    assert select(str(missing), str(base)) == str(missing)


def test_initialize_uses_selected_base_executable() -> None:
    source = _plugin_python()
    assert "sys._base_executable = _select_venv_base_executable(" in source
