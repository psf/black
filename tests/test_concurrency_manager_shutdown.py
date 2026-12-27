from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import pytest

import black.concurrency as concurrency
from black import Mode, WriteBack
from black.report import Report


class FakeManager:
    shutdown_called: bool

    def __init__(self) -> None:
        self.shutdown_called = False

    def Lock(self) -> object:
        return object()

    def shutdown(self) -> None:
        self.shutdown_called = True


def test_manager_shutdown_called_for_diff(monkeypatch: Any, tmp_path: Path) -> None:
    """
    schedule_formatting() creates multiprocessing.Manager() for DIFF/COLOR_DIFF
    and must shut it down deterministically.
    """
    fake_manager = FakeManager()

    monkeypatch.setattr(concurrency, "Manager", lambda: fake_manager)

    src = tmp_path / "a.py"
    # An already formatted file never writes a diff or uses the fake lock.
    src.write_text("x = 1\n", encoding="utf8")
    report = Report()

    async def run() -> None:
        loop = asyncio.get_running_loop()
        with ProcessPoolExecutor(max_workers=1) as executor:
            await concurrency.schedule_formatting(
                sources={src},
                fast=False,
                write_back=WriteBack.DIFF,
                mode=Mode(),
                report=report,
                loop=loop,
                executor=executor,
                no_cache=True,
            )

    asyncio.run(run())

    assert report.same_count == 1
    assert fake_manager.shutdown_called is True


@pytest.mark.skipif(sys.platform == "win32", reason="Windows does not use AF_UNIX")
def test_diff_with_one_worker_and_long_tmpdir(tmp_path: Path) -> None:
    long_tmpdir = tmp_path / ("tmp" * 40)
    long_tmpdir.mkdir()
    first = tmp_path / "first.py"
    second = tmp_path / "second.py"
    first.write_text("x=1\n", encoding="utf-8")
    second.write_text("y=2\n", encoding="utf-8")

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "black",
            "--diff",
            "--workers",
            "1",
            "--no-cache",
            first.name,
            second.name,
        ],
        env={**os.environ, "TMPDIR": str(long_tmpdir)},
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode == 0, result.stderr
    assert "-x=1\n+x = 1\n" in result.stdout
    assert "-y=2\n+y = 2\n" in result.stdout
    assert first.read_text(encoding="utf-8") == "x=1\n"
    assert second.read_text(encoding="utf-8") == "y=2\n"


def test_is_tempdir_too_long_for_unix_sockets(monkeypatch: Any) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(tempfile, "gettempdir", lambda: "/long" * 50)
    assert concurrency._is_tempdir_too_long_for_unix_sockets() is False

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(tempfile, "gettempdir", lambda: "/tmp")
    assert concurrency._is_tempdir_too_long_for_unix_sockets() is False

    monkeypatch.setattr(tempfile, "gettempdir", lambda: "/var/folders/" + "a" * 80)
    assert concurrency._is_tempdir_too_long_for_unix_sockets() is True

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(tempfile, "gettempdir", lambda: "/tmp")
    assert concurrency._is_tempdir_too_long_for_unix_sockets() is False

    monkeypatch.setattr(tempfile, "gettempdir", lambda: "/tmp/" + "a" * 80)
    assert concurrency._is_tempdir_too_long_for_unix_sockets() is True


def test_schedule_formatting_long_tempdir_error(
    monkeypatch: Any, tmp_path: Path
) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(tempfile, "gettempdir", lambda: "/very/long/temp/dir" * 10)

    err_messages: list[str] = []
    monkeypatch.setattr(concurrency, "err", lambda msg: err_messages.append(msg))

    src = tmp_path / "a.py"
    src.write_text("x=1\n", encoding="utf8")

    async def run() -> None:
        loop = asyncio.get_running_loop()
        with ProcessPoolExecutor(max_workers=1) as executor:
            await concurrency.schedule_formatting(
                sources={src},
                fast=False,
                write_back=WriteBack.DIFF,
                mode=Mode(),
                report=Report(),
                loop=loop,
                executor=executor,
                no_cache=True,
            )

    with pytest.raises(SystemExit) as exc_info:
        asyncio.run(run())

    assert exc_info.value.code == 1
    assert any("AF_UNIX path limit" in m for m in err_messages)


@pytest.mark.parametrize(
    "exc",
    [OSError("AF_UNIX path too long"), EOFError()],
    ids=["oserror", "eoferror"],
)
def test_schedule_formatting_manager_failure_error(
    monkeypatch: Any, tmp_path: Path, exc: Exception
) -> None:
    def failing_manager() -> Any:
        raise exc

    monkeypatch.setattr(concurrency, "Manager", failing_manager)

    err_messages: list[str] = []
    monkeypatch.setattr(concurrency, "err", lambda msg: err_messages.append(msg))

    src = tmp_path / "a.py"
    src.write_text("x=1\n", encoding="utf8")

    async def run() -> None:
        loop = asyncio.get_running_loop()
        with ProcessPoolExecutor(max_workers=1) as executor:
            await concurrency.schedule_formatting(
                sources={src},
                fast=False,
                write_back=WriteBack.DIFF,
                mode=Mode(),
                report=Report(),
                loop=loop,
                executor=executor,
                no_cache=True,
            )

    with pytest.raises(SystemExit) as exc_info:
        asyncio.run(run())

    assert exc_info.value.code == 1
    assert any(
        "Cannot start multiprocessing manager for --diff" in m for m in err_messages
    )
