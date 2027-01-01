"""
Tests for `schedule_formatting`, the multi-file scheduling loop.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Any, Optional

import pytest

import black.concurrency as concurrency
from black import Mode, WriteBack
from black.cache import Cache
from black.report import Report


def test_formats_all_files_and_reports_counts(tmp_path: Path) -> None:
    unformatted = tmp_path / "a.py"
    unformatted.write_text("x=1\n", encoding="utf8")
    formatted = tmp_path / "b.py"
    formatted.write_text("x = 1\n", encoding="utf8")

    report = Report()

    async def run() -> None:
        loop = asyncio.get_running_loop()
        with ThreadPoolExecutor(max_workers=2) as executor:
            await concurrency.schedule_formatting(
                sources={unformatted, formatted},
                fast=False,
                write_back=WriteBack.YES,
                mode=Mode(),
                report=report,
                loop=loop,
                executor=executor,
                no_cache=True,
            )

    asyncio.run(run())

    assert unformatted.read_text(encoding="utf8") == "x = 1\n"
    assert report.change_count == 1
    assert report.same_count == 1
    assert report.failure_count == 0


def test_reports_failed_files_without_aborting_the_run(
    tmp_path: Path, monkeypatch: Any
) -> None:
    sources = {tmp_path / f"test_{i}.py" for i in range(25)}
    for src in sources:
        src.write_text("x = 1\n", encoding="utf8")

    failing = tmp_path / "failing.py"

    def fake_format_file_in_place(
        src: Path,
        fast: bool,
        mode: Mode,
        write_back: WriteBack,
        lock: Optional[object],
    ) -> tuple[bool, None]:
        if src == failing:
            raise OSError("no space left on device")

        return False, None

    monkeypatch.setattr(concurrency, "_format_file_in_place", fake_format_file_in_place)

    report = Report()

    async def run() -> None:
        loop = asyncio.get_running_loop()
        with ThreadPoolExecutor(max_workers=2) as executor:
            await concurrency.schedule_formatting(
                sources=sources | {failing},
                fast=False,
                write_back=WriteBack.CHECK,
                mode=Mode(),
                report=report,
                loop=loop,
                executor=executor,
                no_cache=True,
            )

    asyncio.run(run())

    # The failing file is reported, and every other file still completes: the
    # scheduling loop must drain all tasks, not stop at the first failure.
    assert report.failure_count == 1
    assert report.same_count == len(sources)
    assert report.change_count == 0


class InterferingExecutor(ThreadPoolExecutor):
    """Call `interfere` once `src` is done and Black still has other files to format."""

    def __init__(self, src: Path, interfere: Callable[[], object]) -> None:
        super().__init__(max_workers=1)
        self.src = src
        self.interfere = interfere

    def submit(self, fn: Any, /, *args: Any, **kwargs: Any) -> Future[Any]:
        future = super().submit(fn, *args, **kwargs)
        future.result()
        if args[0] == self.src:
            self.interfere()

        return future


def run_with_cache(
    sources: set[Path], write_back: WriteBack, executor: ThreadPoolExecutor, cache: Path
) -> Report:
    report = Report()

    async def run() -> None:
        with executor:
            await concurrency.schedule_formatting(
                sources=sources,
                fast=False,
                write_back=write_back,
                mode=Mode(),
                report=report,
                loop=asyncio.get_running_loop(),
                executor=executor,
                cache_dir=cache,
            )

    asyncio.run(run())
    return report


@pytest.mark.parametrize(
    "contents, write_back",
    [
        ("x = 1\n", WriteBack.CHECK),
        ("x = 1\n", WriteBack.YES),
        ("x=1\n", WriteBack.YES),
    ],
)
def test_file_edited_during_the_run_is_not_cached(
    tmp_path: Path, contents: str, write_back: WriteBack
) -> None:
    edited = tmp_path / "a.py"
    edited.write_text(contents, encoding="utf8")
    other = tmp_path / "b.py"
    other.write_text("y = 1\n", encoding="utf8")
    executor = InterferingExecutor(
        edited, lambda: edited.write_text("x  =  2\n", encoding="utf8")
    )

    run_with_cache({edited, other}, write_back, executor, tmp_path / "cache")

    cache = Cache.read(Mode(), tmp_path / "cache")
    assert cache.is_changed(edited)
    assert not cache.is_changed(other)


def test_file_deleted_during_the_run(tmp_path: Path) -> None:
    deleted = tmp_path / "a.py"
    deleted.write_text("x = 1\n", encoding="utf8")
    other = tmp_path / "b.py"
    other.write_text("y = 1\n", encoding="utf8")
    executor = InterferingExecutor(deleted, deleted.unlink)

    report = run_with_cache(
        {deleted, other}, WriteBack.YES, executor, tmp_path / "cache"
    )

    assert report.failure_count == 0
    assert not Cache.read(Mode(), tmp_path / "cache").is_changed(other)
