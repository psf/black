import asyncio
import http.client
import io
import os
import socket
import subprocess
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

import blackd_format
from tests.util import PROJECT_ROOT

UNFORMATTED = "print('hello')\n"
FORMATTED = 'print("hello")\n'


def test_imports_only_stdlib() -> None:
    code = (
        "import sys, blackd_format\n"
        "print(sorted(m for m in ('black', 'blackd', 'aiohttp', 'click')"
        " if m in sys.modules))"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        encoding="utf-8",
        check=True,
        cwd=PROJECT_ROOT,
        env={**os.environ, "PYTHONPATH": str(PROJECT_ROOT / "src")},
    )
    assert result.stdout.strip() == "[]"


def test_build_headers() -> None:
    args = blackd_format.parse_args([
        "-l",
        "100",
        "-t",
        "py311",
        "-t",
        "py312",
        "-S",
        "-C",
        "--skip-source-first-line",
        "--preview",
        "--unstable",
        "--enable-unstable-feature",
        "hug_parens_with_braces_and_square_brackets",
        "--fast",
        "f.py",
        "--ignore-fmt-comments",
    ])
    assert blackd_format.build_headers(args) == {
        "X-Protocol-Version": "1",
        "X-Line-Length": "100",
        "X-Python-Variant": "py311,py312",
        "X-Skip-Source-First-Line": "yes",
        "X-Skip-String-Normalization": "yes",
        "X-Skip-Magic-Trailing-Comma": "yes",
        "X-Preview": "yes",
        "X-Unstable": "yes",
        "X-Enable-Unstable-Feature": "hug_parens_with_braces_and_square_brackets",
        "X-Ignore-Fmt-Comments": "yes",
        "X-Fast-Or-Safe": "fast",
    }


def test_build_headers_defaults() -> None:
    args = blackd_format.parse_args(["f.py"])
    assert blackd_format.build_headers(args) == {"X-Protocol-Version": "1"}


def test_build_headers_pyi() -> None:
    args = blackd_format.parse_args(["--pyi", "f.pyi"])
    assert blackd_format.build_headers(args)["X-Python-Variant"] == "pyi"


def test_format_one_infers_pyi_from_filename(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    stub = tmp_path / "stub.pyi"
    stub.write_text("class Foo: ...\n", encoding="utf-8")
    sent_headers: list[dict[str, str]] = []

    def fake_request_format(
        url: str,
        src: bytes,
        encoding: str,
        headers: dict[str, str],
        timeout: float,
    ) -> bytes | None:
        sent_headers.append(headers)
        return None

    monkeypatch.setattr(blackd_format, "request_format", fake_request_format)
    args = blackd_format.parse_args([str(stub)])
    headers = blackd_format.build_headers(args)
    result = blackd_format.format_one(str(stub), args, headers)
    assert result.changed is blackd_format.Changed.NO
    assert sent_headers == [{"X-Protocol-Version": "1", "X-Python-Variant": "pyi"}]


@pytest.mark.parametrize(
    "argv",
    [
        ["--pyi", "-t", "py312", "f.py"],
        ["--fast", "--safe", "f.py"],
        ["-t", "3.12", "f.py"],
        ["--workers", "0", "f.py"],
        ["--line-length", "0", "f.py"],
        ["--line-length=-5", "f.py"],
        ["--timeout", "-1", "f.py"],
        ["--timeout", "0", "f.py"],
        ["--timeout", "nan", "f.py"],
        ["--timeout", "inf", "f.py"],
        ["-", "-"],
    ],
)
def test_invalid_arguments(argv: list[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        blackd_format.parse_args(argv)
    assert exc.value.code == 2


def test_unreachable_server(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    src = tmp_path / "a.py"
    src.write_bytes(UNFORMATTED.encode())

    code = blackd_format.main([f"--url=http://127.0.0.1:{port}", str(src)])

    assert code == 123
    assert "cannot reach blackd" in capsys.readouterr().err
    assert src.read_bytes().decode() == UNFORMATTED


@pytest.mark.parametrize("url", ["", "http://[::1", "://x"])
def test_invalid_url_is_an_error_not_a_traceback(
    url: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    src = tmp_path / "a.py"
    src.write_bytes(UNFORMATTED.encode())

    code = blackd_format.main([f"--url={url}", str(src)])

    assert code == 123
    assert "invalid blackd URL" in capsys.readouterr().err
    assert src.read_bytes().decode() == UNFORMATTED


@pytest.mark.parametrize(
    ("status", "truncated", "error"),
    [
        (201, False, "unexpected HTTP 201"),
        (202, False, "unexpected HTTP 202"),
        (206, False, "unexpected HTTP 206"),
        (400, True, "HTTP 400: IncompleteRead"),
        (503, True, "HTTP 503: IncompleteRead"),
    ],
)
def test_bad_response_preserves_file(
    status: int,
    truncated: bool,
    error: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            self.rfile.read(int(self.headers["Content-Length"]))
            body = b"unexpected response"
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body[:-1] if truncated else body)

    src = tmp_path / "a.py"
    src.write_bytes(UNFORMATTED.encode())
    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            code = blackd_format.main(
                [f"--url=http://127.0.0.1:{server.server_port}", str(src)]
            )
        finally:
            server.shutdown()
            thread.join()

    assert src.read_bytes().decode() == UNFORMATTED
    assert code == 123
    assert f"blackd returned {error}" in capsys.readouterr().err


@pytest.mark.parametrize(
    "a, b",
    [
        ("print('hello')\n", 'print("hello")\n'),
        ("x=1", "x = 1\n"),
        ("\fx=1\n\fy=2\n", "\fx = 1\n\fy = 2\n"),
        ("a=1\r\nb=2\r\n", "a = 1\r\nb = 2\r\n"),
        ("", "x = 1\n"),
    ],
)
def test_diff_matches_black(a: str, b: str) -> None:
    from black.output import diff

    assert blackd_format.diff(a, b, "In", "Out") == diff(a, b, "In", "Out")


def test_incomplete_response(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def urlopen(*args: object, **kwargs: object) -> None:
        raise http.client.IncompleteRead(b"x = ", 10)

    monkeypatch.setattr(blackd_format.urllib.request, "urlopen", urlopen)
    bad = tmp_path / "a.py"
    bad.write_bytes(UNFORMATTED.encode())
    other = tmp_path / "b.py"
    other.write_bytes(UNFORMATTED.encode())

    code = blackd_format.main(["--url=http://127.0.0.1:1", str(bad), str(other)])

    assert code == 123
    err = capsys.readouterr().err
    assert f"error: cannot format {bad}: error talking to blackd" in err
    assert "2 files failed to reformat." in err


def test_notebook_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    notebook = b'{"cells": [], "metadata": {}, "nbformat": 4, "nbformat_minor": 5}\n'
    src = tmp_path / "nb.ipynb"
    src.write_bytes(notebook)
    monkeypatch.setattr(blackd_format, "request_format", lambda *_: b"changed\n")

    assert blackd_format.main([str(src)]) == 123
    assert src.read_bytes() == notebook
    assert "Jupyter notebooks are not supported" in capsys.readouterr().err


def test_directory_is_rejected(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = blackd_format.main(["--url=http://127.0.0.1:1", str(tmp_path)])
    assert code == 123
    assert "is a directory" in capsys.readouterr().err


@pytest.fixture(scope="module")
def blackd_url() -> Iterator[str]:
    try:
        from aiohttp import web

        import blackd
    except ImportError:
        pytest.skip("needs the 'd' extra")

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    # Not the default ProactorEventLoop on Windows: it pre-creates a socket for a
    # pending AcceptEx that isn't closed on shutdown, which PyPy then reports as an
    # unraisable ResourceWarning in whichever later test triggers garbage collection.
    loop = asyncio.SelectorEventLoop()
    runner = web.AppRunner(blackd.make_app())
    loop.run_until_complete(runner.setup())
    loop.run_until_complete(web.SockSite(runner, sock).start())
    thread = threading.Thread(target=loop.run_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        loop.call_soon_threadsafe(loop.stop)
        thread.join()
        loop.run_until_complete(runner.cleanup())
        loop.close()
        sock.close()


@pytest.mark.blackd
def test_formats_files_in_place(
    blackd_url: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    changed = tmp_path / "changed.py"
    changed.write_bytes(UNFORMATTED.encode())
    unchanged = tmp_path / "unchanged.py"
    unchanged.write_bytes(FORMATTED.encode())

    code = blackd_format.main([f"--url={blackd_url}", str(changed), str(unchanged)])

    assert code == 0
    assert changed.read_bytes().decode() == FORMATTED
    assert unchanged.read_bytes().decode() == FORMATTED
    err = capsys.readouterr().err
    assert f"reformatted {changed}" in err
    assert "1 file reformatted, 1 file left unchanged." in err


@pytest.mark.blackd
def test_check(
    blackd_url: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    src = tmp_path / "a.py"
    src.write_bytes(UNFORMATTED.encode())

    code = blackd_format.main([f"--url={blackd_url}", "--check", str(src)])

    assert code == 1
    assert src.read_bytes().decode() == UNFORMATTED
    captured = capsys.readouterr()
    assert captured.out == ""
    assert f"would reformat {src}" in captured.err
    assert "1 file would be reformatted." in captured.err


@pytest.mark.blackd
def test_check_unchanged(blackd_url: str, tmp_path: Path) -> None:
    src = tmp_path / "a.py"
    src.write_bytes(FORMATTED.encode())
    assert blackd_format.main([f"--url={blackd_url}", "--check", str(src)]) == 0


@pytest.mark.blackd
def test_diff(
    blackd_url: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    src = tmp_path / "a.py"
    src.write_bytes(UNFORMATTED.encode())

    code = blackd_format.main([f"--url={blackd_url}", "--diff", str(src)])

    assert code == 0
    assert src.read_bytes().decode() == UNFORMATTED
    out = capsys.readouterr().out
    assert out.startswith(f"--- {src}\t")
    assert f"\n+++ {src}\t" in out
    assert "\n-print('hello')\n+print(\"hello\")\n" in out


@pytest.mark.blackd
def test_diff_repeated_path(
    blackd_url: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    first, second = tmp_path / "b.py", tmp_path / "a.py"
    for src in (first, second):
        src.write_bytes(UNFORMATTED.encode())
    (tmp_path / "sub").mkdir()
    try:
        (tmp_path / "link.py").symlink_to(first)
    except OSError:
        pass

    code = blackd_format.main([
        f"--url={blackd_url}",
        "--diff",
        "./b.py",
        str(second),
        str(first),
        "b.py",
        "./b.py",
        "sub/../b.py",
        *(["link.py"] if (tmp_path / "link.py").exists() else []),
    ])

    assert code == 0
    captured = capsys.readouterr()
    headers = [
        line.split("\t")[0]
        for line in captured.out.splitlines()
        if line.startswith("--- ")
    ]
    assert headers == ["--- ./b.py", f"--- {second}"]
    assert "2 files would be reformatted." in captured.err


@pytest.mark.blackd
def test_diff_preserves_crlf_when_stdout_is_redirected(
    blackd_url: str, tmp_path: Path
) -> None:
    src = tmp_path / "a.py"
    original = UNFORMATTED.replace("\n", "\r\n").encode()
    src.write_bytes(original)

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "blackd_format",
            f"--url={blackd_url}",
            "--diff",
            str(src),
        ],
        capture_output=True,
        check=True,
    )

    assert b"-print('hello')\r\n" in result.stdout
    assert b'+print("hello")\r\n' in result.stdout
    assert src.read_bytes() == original


@pytest.mark.blackd
def test_diff_uses_source_encoding_when_stdout_cannot_encode_it(
    blackd_url: str, tmp_path: Path
) -> None:
    src = tmp_path / "a.py"
    original = "print('你好')\n".encode()
    src.write_bytes(original)

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "blackd_format",
            f"--url={blackd_url}",
            "--diff",
            str(src),
        ],
        capture_output=True,
        check=True,
        # Redirected stdout on Windows uses the ANSI code page.
        env={**os.environ, "PYTHONIOENCODING": "cp1252"},
    )

    assert "-print('你好')\n".encode() in result.stdout
    assert '+print("你好")\n'.encode() in result.stdout
    assert src.read_bytes() == original


@pytest.mark.blackd
def test_diff_uses_filesystem_encoding_for_filename(
    blackd_url: str, tmp_path: Path, capsysbinary: pytest.CaptureFixture[bytes]
) -> None:
    src = tmp_path / "π.py"
    source = b"# coding: latin-1\nx='\xe9'\n"
    src.write_bytes(source)

    code = blackd_format.main([f"--url={blackd_url}", "--diff", str(src)])

    assert code == 0
    out = capsysbinary.readouterr().out
    for prefix in (b"--- ", b"+++ "):
        assert prefix + os.fsencode(src) + b"\t" in out
    assert b'+x = "\xe9"\n' in out
    assert src.read_bytes() == source


@pytest.mark.blackd
def test_diff_keeps_bom_in_first_line(
    blackd_url: str, tmp_path: Path, capsysbinary: pytest.CaptureFixture[bytes]
) -> None:
    src = tmp_path / "a.py"
    src.write_bytes(b"\xef\xbb\xbfx=1\n")

    code = blackd_format.main([f"--url={blackd_url}", "--diff", str(src)])

    assert code == 0
    out = capsysbinary.readouterr().out
    assert out.startswith(b"--- ")
    assert b"\n-\xef\xbb\xbfx=1\n+\xef\xbb\xbfx = 1\n" in out


@pytest.mark.blackd
def test_stdin(
    blackd_url: str,
    monkeypatch: pytest.MonkeyPatch,
    capsysbinary: pytest.CaptureFixture[bytes],
) -> None:
    stdin = io.TextIOWrapper(io.BytesIO(UNFORMATTED.encode()), encoding="utf-8")
    monkeypatch.setattr(sys, "stdin", stdin)

    code = blackd_format.main([f"--url={blackd_url}", "-q", "-"])

    assert code == 0
    assert capsysbinary.readouterr().out == FORMATTED.encode()


@pytest.mark.blackd
def test_stdin_diff(
    blackd_url: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    stdin = io.TextIOWrapper(io.BytesIO(UNFORMATTED.encode()), encoding="utf-8")
    monkeypatch.setattr(sys, "stdin", stdin)

    code = blackd_format.main([f"--url={blackd_url}", "--diff", "-"])

    assert code == 0
    out = capsys.readouterr().out
    assert out.startswith("--- STDIN\t")
    assert "\n+++ STDOUT\t" in out
    assert "\n-print('hello')\n+print(\"hello\")\n" in out


@pytest.mark.blackd
def test_stdin_check_writes_nothing(
    blackd_url: str,
    monkeypatch: pytest.MonkeyPatch,
    capsysbinary: pytest.CaptureFixture[bytes],
) -> None:
    stdin = io.TextIOWrapper(io.BytesIO(UNFORMATTED.encode()), encoding="utf-8")
    monkeypatch.setattr(sys, "stdin", stdin)

    code = blackd_format.main([f"--url={blackd_url}", "-q", "--check", "-"])

    assert code == 1
    assert capsysbinary.readouterr().out == b""


@pytest.mark.blackd
def test_stdin_echoes_source_when_formatting_fails(
    blackd_url: str,
    monkeypatch: pytest.MonkeyPatch,
    capsysbinary: pytest.CaptureFixture[bytes],
) -> None:
    stdin = io.TextIOWrapper(io.BytesIO(b"def f(:\n"), encoding="utf-8")
    monkeypatch.setattr(sys, "stdin", stdin)

    code = blackd_format.main([f"--url={blackd_url}", "-q", "-"])

    assert code == 123
    assert capsysbinary.readouterr().out == b"def f(:\n"


@pytest.mark.blackd
def test_options_reach_blackd(blackd_url: str, tmp_path: Path) -> None:
    src = tmp_path / "a.py"
    src.write_bytes("x = [1, 2, 3]\n".encode())
    quotes = tmp_path / "b.py"
    quotes.write_bytes("y = 'a'\n".encode())

    code = blackd_format.main(
        [f"--url={blackd_url}", "-l", "10", "-S", str(src), str(quotes)]
    )

    assert code == 0
    assert src.read_bytes().decode() == "x = [\n    1,\n    2,\n    3,\n]\n"
    assert quotes.read_bytes().decode() == "y = 'a'\n"


@pytest.mark.blackd
def test_syntax_error_does_not_stop_other_files(
    blackd_url: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad = tmp_path / "bad.py"
    bad.write_bytes("def f(:\n".encode())
    good = tmp_path / "good.py"
    good.write_bytes(UNFORMATTED.encode())

    code = blackd_format.main([f"--url={blackd_url}", str(bad), str(good)])

    assert code == 123
    assert good.read_bytes().decode() == FORMATTED
    err = capsys.readouterr().err
    assert f"error: cannot format {bad}: cannot parse: 1:6" in err
    assert "1 file reformatted, 1 file failed to reformat." in err


@pytest.mark.blackd
def test_many_files(blackd_url: str, tmp_path: Path) -> None:
    srcs = []
    for i in range(25):
        src = tmp_path / f"f{i}.py"
        src.write_bytes(f"x = {{  'a':{i}  }}\n".encode())
        srcs.append(src)

    code = blackd_format.main([f"--url={blackd_url}", "-q", "-W", "4", *map(str, srcs)])

    assert code == 0
    for i, src in enumerate(srcs):
        assert src.read_bytes().decode() == f'x = {{"a": {i}}}\n'


@pytest.mark.blackd
def test_keeps_source_encoding(blackd_url: str, tmp_path: Path) -> None:
    src = tmp_path / "a.py"
    src.write_bytes("# -*- coding: latin-1 -*-\nx = 'é'\n".encode("latin-1"))

    assert blackd_format.main([f"--url={blackd_url}", "-q", str(src)]) == 0
    assert src.read_bytes() == '# -*- coding: latin-1 -*-\nx = "é"\n'.encode("latin-1")


@pytest.mark.blackd
@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_skip_source_first_line_reads_encoding_after_it(
    blackd_url: str, tmp_path: Path, newline: str
) -> None:
    src = tmp_path / "a.py"
    header = f"header line{newline}# coding: latin-1{newline}"
    src.write_bytes(f"{header}x = 'é'{newline}".encode("latin-1"))

    code = blackd_format.main(
        [f"--url={blackd_url}", "-q", "--skip-source-first-line", str(src)]
    )

    assert code == 0
    assert src.read_bytes() == f'{header}x = "é"{newline}'.encode("latin-1")
