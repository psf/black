import json
import pathlib
import re
import warnings
from contextlib import AbstractContextManager
from contextlib import ExitStack as does_not_raise
from dataclasses import replace
from decimal import Decimal
from unittest.mock import patch

import pytest
from click.testing import CliRunner
from pytest import MonkeyPatch

from black import (
    Mode,
    NothingChanged,
    _format_str_once,
    format_cell,
    format_file_contents,
    format_file_in_place,
    main,
)
from black.handle_ipynb_magics import (
    Replacement,
    create_token,
    jupyter_dependencies_are_installed,
    unmask_cell,
)
from tests.util import DATA_DIR, get_case_path, read_jupyter_notebook

pytestmark = pytest.mark.jupyter
pytest.importorskip("IPython", reason="IPython is an optional dependency")
pytest.importorskip("tokenize_rt", reason="tokenize-rt is an optional dependency")

JUPYTER_MODE = Mode(is_ipynb=True)

EMPTY_CONFIG = DATA_DIR / "empty_pyproject.toml"

runner = CliRunner()


def test_noop() -> None:
    src = 'foo = "a"'
    with pytest.raises(NothingChanged):
        format_cell(src, fast=True, mode=JUPYTER_MODE)


@pytest.mark.parametrize("n_chars", [1, 2, 3, 4, 5, 17])
def test_create_token_uses_requested_length(n_chars: int) -> None:
    assert len(create_token(n_chars)) == n_chars


def test_unmask_cell_raises_when_token_is_not_unique() -> None:
    replacement = Replacement(mask='b"dead"', src="%time")
    with pytest.raises(NothingChanged):
        unmask_cell(f"{replacement.mask}\nvalue = {replacement.mask}", [replacement])


@pytest.mark.parametrize("fast", [True, False])
def test_trailing_semicolon(fast: bool) -> None:
    src = 'foo = "a" ;'
    result = format_cell(src, fast=fast, mode=JUPYTER_MODE)
    expected = 'foo = "a";'
    assert result == expected


def test_trailing_semicolon_with_comment() -> None:
    src = 'foo = "a" ;  # bar'
    result = format_cell(src, fast=True, mode=JUPYTER_MODE)
    expected = 'foo = "a";  # bar'
    assert result == expected


def test_trailing_semicolon_with_comment_on_next_line() -> None:
    src = "import black;\n\n# this is a comment"
    with pytest.raises(NothingChanged):
        format_cell(src, fast=True, mode=JUPYTER_MODE)


def test_trailing_semicolon_indented() -> None:
    src = "with foo:\n    plot_bar();"
    with pytest.raises(NothingChanged):
        format_cell(src, fast=True, mode=JUPYTER_MODE)


def test_trailing_semicolon_noop() -> None:
    src = 'foo = "a";'
    with pytest.raises(NothingChanged):
        format_cell(src, fast=True, mode=JUPYTER_MODE)


@pytest.mark.parametrize(
    "src",
    (
        pytest.param(";", id="Bare semicolon"),
        pytest.param("   ;  ", id="Indented bare semicolon"),
        pytest.param(";  # comment", id="Semicolon with trailing comment"),
        pytest.param("# comment\n;", id="Comment then standalone semicolon"),
        pytest.param(
            "# fmt: off\n;\n# fmt: on", id="Standalone semicolon inside fmt off"
        ),
        pytest.param("x = 1\n;", id="Standalone semicolon on next line"),
        pytest.param("x = 1\n# comment\n;", id="Standalone semicolon after comment"),
        pytest.param("x = 1;;", id="Double semicolon"),
        pytest.param("x = 1 ; ;", id="Spaced double semicolon"),
        pytest.param("if True:\n    pass\n;", id="Standalone semicolon after dedent"),
        pytest.param(
            "if True:\n    x = 1\n    ;", id="Indented standalone semicolon in block"
        ),
        pytest.param("%%time\n;", id="Cell magic with standalone semicolon"),
        pytest.param(
            "%%time\n# comment\n;",
            id="Cell magic with comment and standalone semicolon",
        ),
    ),
)
def test_invalid_trailing_semicolon_noop(src: str) -> None:
    with pytest.raises(NothingChanged):
        format_cell(src, fast=False, mode=JUPYTER_MODE)


@pytest.mark.parametrize("source", [";", "x=1  # \ud83d", "x='\udcff'"])
def test_notebook_skips_unparseable_cell(source: str) -> None:
    nb = {
        "cells": [
            {
                "cell_type": "code",
                "execution_count": None,
                "metadata": {},
                "outputs": [],
                "source": ["x=1"],
            },
            {
                "cell_type": "code",
                "execution_count": None,
                "metadata": {},
                "outputs": [],
                "source": [source],
            },
        ],
        "metadata": {},
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    result = json.loads(
        format_file_contents(json.dumps(nb), fast=False, mode=JUPYTER_MODE)
    )
    assert result["cells"][0]["source"] == ["x = 1"]
    assert result["cells"][1]["source"] == [source]


@pytest.mark.incompatible_with_mypyc
def test_format_cell_formats_formatted_cell_once() -> None:
    # A formatted cell is formatted once and needs no checks.
    with (
        patch("black._format_str_once", wraps=_format_str_once) as format_once,
        patch("black.check_stability_and_equivalence") as check,
    ):
        with pytest.raises(NothingChanged):
            format_cell('foo = "a";', fast=False, mode=JUPYTER_MODE)
    assert format_once.call_count == 1
    check.assert_not_called()
    # A cell that changes is still checked.
    with patch("black.check_stability_and_equivalence") as check:
        assert format_cell('foo ="a";', fast=False, mode=JUPYTER_MODE) == 'foo = "a";'
    check.assert_called_once()


@pytest.mark.parametrize(
    "mode",
    [
        pytest.param(JUPYTER_MODE, id="default mode"),
        pytest.param(
            replace(JUPYTER_MODE, python_cell_magics={"cust1", "cust2"}),
            id="custom cell magics mode",
        ),
    ],
)
def test_cell_magic(mode: Mode) -> None:
    src = "%%time\nfoo =bar"
    result = format_cell(src, fast=True, mode=mode)
    expected = "%%time\nfoo = bar"
    assert result == expected


def test_cell_magic_noop() -> None:
    src = "%%time\n2 + 2"
    with pytest.raises(NothingChanged):
        format_cell(src, fast=True, mode=JUPYTER_MODE)


@pytest.mark.parametrize(
    "mode",
    [
        pytest.param(JUPYTER_MODE, id="default mode"),
        pytest.param(
            replace(JUPYTER_MODE, python_cell_magics={"cust1", "cust2"}),
            id="custom cell magics mode",
        ),
    ],
)
@pytest.mark.parametrize(
    "src, expected",
    (
        pytest.param("ls =!ls", "ls = !ls", id="System assignment"),
        pytest.param("!ls\n'foo'", '!ls\n"foo"', id="System call"),
        pytest.param("!!ls\n'foo'", '!!ls\n"foo"', id="Other system call"),
        pytest.param("?str\n'foo'", '?str\n"foo"', id="Help"),
        pytest.param("??str\n'foo'", '??str\n"foo"', id="Other help"),
        pytest.param(
            "%matplotlib inline\n'foo'",
            '%matplotlib inline\n"foo"',
            id="Line magic with argument",
        ),
        pytest.param("%time\n'foo'", '%time\n"foo"', id="Line magic without argument"),
        pytest.param(
            "env =  %env var", "env = %env var", id="Assignment to environment variable"
        ),
        pytest.param(
            "变量 =  %env var",
            "变量 = %env var",
            id="Assignment after non-ASCII characters",
        ),
        pytest.param("env =  %env", "env = %env", id="Assignment to magic"),
        pytest.param(
            "%pwd\n" * 17 + "x=1",
            "%pwd\n" * 17 + "x = 1",
            id="More than 16 four-character magics",
        ),
        pytest.param(
            "files: list[str] =!ls",
            "files: list[str] = !ls",
            id="Annotated system assignment",
        ),
        pytest.param(
            "home: str =  %env HOME",
            "home: str = %env HOME",
            id="Annotated assignment to environment variable",
        ),
    ),
)
def test_magic(src: str, expected: str, mode: Mode) -> None:
    result = format_cell(src, fast=True, mode=mode)
    assert result == expected


@pytest.mark.parametrize(
    "src",
    (
        "%%bash\n2+2",
        "%%html --isolated\n2+2",
        "%%writefile e.txt\n  meh\n meh",
    ),
)
def test_non_python_magics(src: str) -> None:
    with pytest.raises(NothingChanged):
        format_cell(src, fast=True, mode=JUPYTER_MODE)


def test_set_input() -> None:
    src = "a = b??"
    with pytest.raises(NothingChanged):
        format_cell(src, fast=True, mode=JUPYTER_MODE)


@pytest.mark.parametrize(
    "src",
    (
        pytest.param("str.split?\nx=1", id="Help after the object"),
        pytest.param("str.split??\nx=1", id="Source after the object"),
        pytest.param("str.*find*?\nx=1", id="Wildcard search"),
        pytest.param(">>> x=1\n>>> print(x)", id="Python prompts"),
        pytest.param("In [1]: x=1\n   ...: print(x)", id="IPython prompts"),
        pytest.param(",print a b\nx=1", id="Auto-quoted call"),
        pytest.param("/print 1\nx=1", id="Auto-parenthesized call"),
    ),
)
def test_rewritten_ipython_syntax_noop(src: str) -> None:
    # Black can only put back what IPython turns these into (`?str.split`,
    # `%psearch str.*find*`, the code without prompts, `print("a", "b")`, ...).
    with pytest.raises(NothingChanged):
        format_cell(src, fast=True, mode=JUPYTER_MODE)


def test_input_already_contains_transformed_magic() -> None:
    src = '%time foo()\nget_ipython().run_cell_magic("time", "", "foo()\\n")'
    with pytest.raises(NothingChanged):
        format_cell(src, fast=True, mode=JUPYTER_MODE)


@pytest.mark.parametrize(
    "src, expected",
    (
        pytest.param(
            "%matplotlib inline\nget_ipython().register_magics(MyMagics)\n'foo'",
            '%matplotlib inline\nget_ipython().register_magics(MyMagics)\n"foo"',
            id="Non-magic expression with non-string arg",
        ),
        pytest.param(
            "%matplotlib inline\nget_ipython().clear_output(wait=True)\n'foo'",
            '%matplotlib inline\nget_ipython().clear_output(wait=True)\n"foo"',
            id="Non-magic expression with keyword arg",
        ),
        pytest.param(
            "%matplotlib inline\nx = get_ipython().ev('1+1')",
            '%matplotlib inline\nx = get_ipython().ev("1+1")',
            id="Non-magic assignment with string arg",
        ),
        pytest.param(
            "%matplotlib inline\nx:int=get_ipython().ev(expr)",
            "%matplotlib inline\nx: int = get_ipython().ev(expr)",
            id="Non-magic annotated assignment with non-string arg",
        ),
        pytest.param(
            "%%time\nget_ipython().register_magics(MyMagics)\n"
            "x = get_ipython().ev('1+1')",
            "%%time\nget_ipython().register_magics(MyMagics)\n"
            'x = get_ipython().ev("1+1")',
            id="Cell magic with non-magic get_ipython calls",
        ),
    ),
)
def test_non_magic_get_ipython_calls(src: str, expected: str) -> None:
    assert format_cell(src, fast=False, mode=JUPYTER_MODE) == expected


def test_bare_question_mark_usage_noop() -> None:
    # IPython transforms standalone `?` into `get_ipython().show_usage()`, which
    # cannot be round-tripped back to `?` and must still be skipped safely.
    with pytest.raises(NothingChanged):
        format_cell("?\nx=1", fast=True, mode=JUPYTER_MODE)


def test_magic_noop() -> None:
    src = "ls = !ls"
    with pytest.raises(NothingChanged):
        format_cell(src, fast=True, mode=JUPYTER_MODE)


@pytest.mark.parametrize("fast", [True, False])
@pytest.mark.parametrize(
    "src",
    (
        pytest.param(
            "installed_packages_in_this_environment = !pip list --format=freeze"
            " --disable-pip-version-check",
            id="System assignment",
        ),
        pytest.param(
            "benchmark_result_for_the_training_loop = %timeit -o"
            " train_model(dataset, epochs=10, batch_size=32)",
            id="Line magic assignment",
        ),
        pytest.param(
            "if True:\n    installed_packages_in_this_environment = !pip list"
            " --format=freeze --disable-pip-version-check",
            id="Indented system assignment",
        ),
        pytest.param(
            "installed_packages_in_this_environment: list[str] = !pip list"
            " --format=freeze --disable-pip-version-check",
            id="Annotated system assignment",
        ),
    ),
)
def test_long_magic_assignment_is_not_wrapped_in_parentheses(
    src: str, fast: bool
) -> None:
    # Wrapping the masked right-hand side in parentheses would put the magic
    # inside them, where IPython no longer recognises it.
    with pytest.raises(NothingChanged):
        format_cell(src, fast=fast, mode=JUPYTER_MODE)


def test_unmask_cell_raises_when_magic_is_no_longer_recognised() -> None:
    replacement = Replacement(mask='b"dead"', src="!ls")
    with pytest.raises(NothingChanged):
        unmask_cell(f"x = (\n    {replacement.mask}\n)", [replacement])


def test_cell_magic_with_magic() -> None:
    src = "%%timeit -n1\nls =!ls"
    result = format_cell(src, fast=True, mode=JUPYTER_MODE)
    expected = "%%timeit -n1\nls = !ls"
    assert result == expected


@pytest.mark.parametrize(
    "src, expected",
    (
        ("x=1\r\ny =  2", "x = 1\r\ny = 2"),
        ("x=1\r\ny =  2\r\n", "x = 1\r\ny = 2"),
        ("x=1\r\ny =  2\r\n\r\n", "x = 1\r\ny = 2"),
    ),
)
def test_cell_crlf_has_no_trailing_carriage_return(src: str, expected: str) -> None:
    result = format_cell(src, fast=True, mode=JUPYTER_MODE)
    assert result == expected


def test_notebook_crlf_cell_source_has_no_trailing_carriage_return() -> None:
    notebook = {
        "cells": [{
            "cell_type": "code",
            "execution_count": None,
            "metadata": {},
            "outputs": [],
            "source": ["x=1\r\n", "y =  2"],
        }],
        "metadata": {},
        "nbformat": 4,
        "nbformat_minor": 4,
    }
    result = format_file_contents(json.dumps(notebook), fast=True, mode=JUPYTER_MODE)
    assert json.loads(result)["cells"][0]["source"] == ["x = 1\r\n", "y = 2"]


@pytest.mark.parametrize(
    "src, expected",
    (
        ("\n\n\n%time \n\n", "%time"),
        ("  \n\t\n%%timeit -n4\nx=2  \n\r\n", "%%timeit -n4\nx = 2"),
        (
            "  \t\n\n%%capture \nx=2 \n%config \n\n%env\n\t  \n \n\n",
            "%%capture\nx = 2\n%config\n\n%env",
        ),
    ),
)
def test_cell_magic_with_empty_lines(src: str, expected: str) -> None:
    result = format_cell(src, fast=True, mode=JUPYTER_MODE)
    assert result == expected


@pytest.mark.parametrize(
    "mode, expected_output, expectation",
    [
        pytest.param(
            JUPYTER_MODE,
            "%%custom_python_magic -n1 -n2\nx=2",
            pytest.raises(NothingChanged),
            id="No change when cell magic not registered",
        ),
        pytest.param(
            replace(JUPYTER_MODE, python_cell_magics={"cust1", "cust2"}),
            "%%custom_python_magic -n1 -n2\nx=2",
            pytest.raises(NothingChanged),
            id="No change when other cell magics registered",
        ),
        pytest.param(
            replace(JUPYTER_MODE, python_cell_magics={"custom_python_magic", "cust1"}),
            "%%custom_python_magic -n1 -n2\nx = 2",
            does_not_raise(),
            id="Correctly change when cell magic registered",
        ),
    ],
)
def test_cell_magic_with_custom_python_magic(
    mode: Mode, expected_output: str, expectation: AbstractContextManager[object]
) -> None:
    with expectation:
        result = format_cell(
            "%%custom_python_magic -n1 -n2\nx=2",
            fast=True,
            mode=mode,
        )
        assert result == expected_output


@pytest.mark.parametrize(
    "src",
    (
        "   %%custom_magic \nx=2",
        "\n\n%%custom_magic\nx=2",
        "# comment\n%%custom_magic\nx=2",
        "\n  \n # comment with %%time\n\t\n %%custom_magic # comment \nx=2",
    ),
)
def test_cell_magic_with_custom_python_magic_after_spaces_and_comments_noop(
    src: str,
) -> None:
    with pytest.raises(NothingChanged):
        format_cell(src, fast=True, mode=JUPYTER_MODE)


def test_cell_magic_nested() -> None:
    src = "%%time\n%%time\n2+2"
    result = format_cell(src, fast=True, mode=JUPYTER_MODE)
    expected = "%%time\n%%time\n2 + 2"
    assert result == expected


@pytest.mark.parametrize(
    "src",
    (
        "%%time\n%%bash\nN=4",
        "%%capture out\n \n%%R\nx <- c(1,2)",
        "%%time\n# comment\n%%bash\nN=4",
        "%%time\n%%capture\n%%bash\nN=4",
    ),
)
def test_non_python_cell_magic_nested_noop(src: str) -> None:
    with pytest.raises(NothingChanged):
        format_cell(src, fast=True, mode=JUPYTER_MODE)


def test_cell_magic_with_non_python_cell_magic_in_string() -> None:
    src = '%%time\ns="""\n%%bash\n"""'
    result = format_cell(src, fast=True, mode=JUPYTER_MODE)
    expected = '%%time\ns = """\n%%bash\n"""'
    assert result == expected


def test_cell_magic_with_magic_noop() -> None:
    src = "%%t -n1\nls = !ls"
    with pytest.raises(NothingChanged):
        format_cell(src, fast=True, mode=JUPYTER_MODE)


def test_automagic() -> None:
    src = "pip install black"
    with pytest.raises(NothingChanged):
        format_cell(src, fast=True, mode=JUPYTER_MODE)


def test_multiline_magic() -> None:
    src = "%time 1 + \\\n2"
    with pytest.raises(NothingChanged):
        format_cell(src, fast=True, mode=JUPYTER_MODE)


def test_multiline_no_magic() -> None:
    src = "1 + \\\n2"
    result = format_cell(src, fast=True, mode=JUPYTER_MODE)
    expected = "1 + 2"
    assert result == expected


def test_cell_magic_with_invalid_body() -> None:
    src = "%%time\nif True"
    with pytest.raises(NothingChanged):
        format_cell(src, fast=True, mode=JUPYTER_MODE)


@pytest.mark.parametrize(
    "src",
    (
        pytest.param("x = (1,", id="Unclosed bracket"),
        pytest.param('x = """abc', id="Unterminated triple-quoted string"),
        pytest.param("if x:\n    a = 1\n  b = 2", id="Inconsistent dedent"),
        pytest.param('!find . -name "*.pyc" -exec rm {} \\;', id="Backslash in shell"),
        pytest.param("%cd C:\\Users\\me", id="Windows path in magic"),
        pytest.param("!echo don't panic", id="Apostrophe in shell"),
    ),
)
def test_cell_that_cant_be_tokenized_noop(src: str) -> None:
    with pytest.raises(NothingChanged):
        format_cell(src, fast=True, mode=JUPYTER_MODE)


@pytest.mark.parametrize(
    "src, expected",
    (
        ('x="\\s"', 'x = "\\s"'),
        ('%matplotlib inline\nx="\\s"', '%matplotlib inline\nx = "\\s"'),
        ('%%time\nx="\\s"', '%%time\nx = "\\s"'),
    ),
)
def test_invalid_escape_sequence_does_not_warn(src: str, expected: str) -> None:
    with warnings.catch_warnings(record=True) as shown:
        warnings.simplefilter("always")
        result = format_cell(src, fast=False, mode=JUPYTER_MODE)
    assert result == expected
    assert not shown


def test_empty_cell() -> None:
    src = ""
    with pytest.raises(NothingChanged):
        format_cell(src, fast=True, mode=JUPYTER_MODE)


def test_entire_notebook_empty_metadata() -> None:
    content = read_jupyter_notebook("jupyter", "notebook_empty_metadata")
    result = format_file_contents(content, fast=True, mode=JUPYTER_MODE)
    expected = (
        "{\n"
        ' "cells": [\n'
        "  {\n"
        '   "cell_type": "code",\n'
        '   "execution_count": null,\n'
        '   "metadata": {\n'
        '    "tags": []\n'
        "   },\n"
        '   "outputs": [],\n'
        '   "source": [\n'
        '    "%%time\\n",\n'
        '    "\\n",\n'
        '    "print(\\"foo\\")"\n'
        "   ]\n"
        "  },\n"
        "  {\n"
        '   "cell_type": "code",\n'
        '   "execution_count": null,\n'
        '   "metadata": {},\n'
        '   "outputs": [],\n'
        '   "source": []\n'
        "  }\n"
        " ],\n"
        ' "metadata": {},\n'
        ' "nbformat": 4,\n'
        ' "nbformat_minor": 4\n'
        "}\n"
    )
    assert result == expected


def test_entire_notebook_trailing_newline() -> None:
    content = read_jupyter_notebook("jupyter", "notebook_trailing_newline")
    result = format_file_contents(content, fast=True, mode=JUPYTER_MODE)
    expected = (
        "{\n"
        ' "cells": [\n'
        "  {\n"
        '   "cell_type": "code",\n'
        '   "execution_count": null,\n'
        '   "metadata": {\n'
        '    "tags": []\n'
        "   },\n"
        '   "outputs": [],\n'
        '   "source": [\n'
        '    "%%time\\n",\n'
        '    "\\n",\n'
        '    "print(\\"foo\\")"\n'
        "   ]\n"
        "  },\n"
        "  {\n"
        '   "cell_type": "code",\n'
        '   "execution_count": null,\n'
        '   "metadata": {},\n'
        '   "outputs": [],\n'
        '   "source": []\n'
        "  }\n"
        " ],\n"
        ' "metadata": {\n'
        '  "interpreter": {\n'
        '   "hash": "e758f3098b5b55f4d87fe30bbdc1367f20f246b483f96267ee70e6c40cb185d8"\n'  # noqa:B950
        "  },\n"
        '  "kernelspec": {\n'
        '   "display_name": "Python 3.8.10 64-bit (\'black\': venv)",\n'
        '   "name": "python3"\n'
        "  },\n"
        '  "language_info": {\n'
        '   "name": "python",\n'
        '   "version": ""\n'
        "  }\n"
        " },\n"
        ' "nbformat": 4,\n'
        ' "nbformat_minor": 4\n'
        "}\n"
    )
    assert result == expected


def test_notebook_indentation_is_preserved() -> None:
    notebook = {
        "cells": [{
            "cell_type": "code",
            "execution_count": None,
            "metadata": {},
            "outputs": [],
            "source": ["x=1\n"],
        }],
        "metadata": {},
        "nbformat": 4,
        "nbformat_minor": 4,
    }
    content = json.dumps(notebook, indent=2) + "\n"
    result = format_file_contents(content, fast=True, mode=JUPYTER_MODE)
    assert '\n  "cells": [' in result
    assert json.loads(result)["cells"][0]["source"] == ["x = 1"]


def test_entire_notebook_no_trailing_newline() -> None:
    content = read_jupyter_notebook("jupyter", "notebook_no_trailing_newline")
    result = format_file_contents(content, fast=True, mode=JUPYTER_MODE)
    expected = (
        "{\n"
        ' "cells": [\n'
        "  {\n"
        '   "cell_type": "code",\n'
        '   "execution_count": null,\n'
        '   "metadata": {\n'
        '    "tags": []\n'
        "   },\n"
        '   "outputs": [],\n'
        '   "source": [\n'
        '    "%%time\\n",\n'
        '    "\\n",\n'
        '    "print(\\"foo\\")"\n'
        "   ]\n"
        "  },\n"
        "  {\n"
        '   "cell_type": "code",\n'
        '   "execution_count": null,\n'
        '   "metadata": {},\n'
        '   "outputs": [],\n'
        '   "source": []\n'
        "  }\n"
        " ],\n"
        ' "metadata": {\n'
        '  "interpreter": {\n'
        '   "hash": "e758f3098b5b55f4d87fe30bbdc1367f20f246b483f96267ee70e6c40cb185d8"\n'  # noqa: B950
        "  },\n"
        '  "kernelspec": {\n'
        '   "display_name": "Python 3.8.10 64-bit (\'black\': venv)",\n'
        '   "name": "python3"\n'
        "  },\n"
        '  "language_info": {\n'
        '   "name": "python",\n'
        '   "version": ""\n'
        "  }\n"
        " },\n"
        ' "nbformat": 4,\n'
        ' "nbformat_minor": 4\n'
        "}"
    )
    assert result == expected


def test_entire_notebook_without_changes() -> None:
    content = read_jupyter_notebook("jupyter", "notebook_without_changes")
    with pytest.raises(NothingChanged):
        format_file_contents(content, fast=True, mode=JUPYTER_MODE)


@pytest.mark.parametrize("surrogate", ["\\ud83d", "\\udcff"])
def test_notebook_with_lone_surrogate(tmp_path: pathlib.Path, surrogate: str) -> None:
    nb = (
        '{"cells": [{"cell_type": "code", "metadata": {}, "outputs": [{"name": '
        f'"stdout", "output_type": "stream", "text": ["{surrogate} \\u00e9"]}}], '
        '"source": ["x=1"]}], "metadata": {}, "nbformat": 4, "nbformat_minor": 5}'
    )
    path = tmp_path / "notebook.ipynb"
    path.write_text(nb, encoding="utf-8")

    result = runner.invoke(main, [str(path), f"--config={EMPTY_CONFIG}"])

    assert result.exit_code == 0, result.output
    content = path.read_text(encoding="utf-8")
    assert surrogate in content
    assert "\u00e9" in content
    assert json.loads(content)["cells"][0]["source"] == ["x = 1"]


@pytest.mark.parametrize(
    "number",
    ["1e1000", "-1e1000", "1e-1000", "0.12345678901234567890123456789"],
)
def test_notebook_numbers_outside_float_range_are_preserved(number: str) -> None:
    # A binary float cannot represent these JSON numbers: 1e1000 overflows
    # to Infinity (not valid JSON), 1e-1000 underflows to 0.0, and the long
    # decimal is rounded. Formatting a cell must not rewrite them.
    content = (
        '{"cells": [{"cell_type": "code", "metadata": {}, "outputs": [],'
        ' "source": ["x=1"]}], "metadata": {"big": '
        + number
        + ', "normal": 1.5}, "nbformat": 4, "nbformat_minor": 5}'
    )

    result = format_file_contents(content, fast=True, mode=JUPYTER_MODE)

    assert "Infinity" not in result
    assert '"normal": 1.5' in result
    notebook = json.loads(result, parse_float=Decimal)
    assert notebook["metadata"]["big"] == Decimal(number)
    assert notebook["cells"][0]["source"] == ["x = 1"]


def test_notebook_numbers_preserved_with_original_indent() -> None:
    # Indentation preservation and exact-number preservation must compose:
    # a two-space-indented notebook keeps both its indent and 1e1000.
    content = (
        "{\n"
        '  "cells": [{"cell_type": "code", "metadata": {}, "outputs": [],'
        ' "source": ["x=1"]}],\n'
        '  "metadata": {"big": 1e1000},\n'
        '  "nbformat": 4,\n'
        '  "nbformat_minor": 5\n'
        "}"
    )

    result = format_file_contents(content, fast=True, mode=JUPYTER_MODE)

    assert '\n  "metadata"' in result
    assert json.loads(result, parse_float=Decimal)["metadata"]["big"] == Decimal(
        "1e1000"
    )


def test_non_python_notebook() -> None:
    content = read_jupyter_notebook("jupyter", "non_python_notebook")

    with pytest.raises(NothingChanged):
        format_file_contents(content, fast=True, mode=JUPYTER_MODE)


def _notebook_with_metadata(metadata: dict[str, object]) -> str:
    cell: dict[str, object] = {
        "cell_type": "code",
        "execution_count": None,
        "metadata": {},
        "outputs": [],
        "source": ["x=1"],
    }
    return json.dumps(
        {"cells": [cell], "metadata": metadata, "nbformat": 4, "nbformat_minor": 5}
    )


def test_non_python_notebook_from_kernelspec() -> None:
    # `language_info` is optional; without it, the kernelspec still says the
    # notebook is not Python.
    content = _notebook_with_metadata(
        {"kernelspec": {"display_name": "R", "language": "R", "name": "ir"}}
    )

    with pytest.raises(NothingChanged):
        format_file_contents(content, fast=True, mode=JUPYTER_MODE)


def test_python_notebook_from_kernelspec() -> None:
    content = _notebook_with_metadata({
        "kernelspec": {
            "display_name": "Python 3",
            "language": "python",
            "name": "python3",
        }
    })

    result = format_file_contents(content, fast=True, mode=JUPYTER_MODE)
    assert '"x = 1"' in result


def test_empty_string() -> None:
    with pytest.raises(NothingChanged):
        format_file_contents("", fast=True, mode=JUPYTER_MODE)


def test_unparseable_notebook() -> None:
    path = get_case_path("jupyter", "notebook_which_cant_be_parsed.ipynb")
    msg = rf"File '{re.escape(str(path))}' cannot be parsed as valid Jupyter notebook\."
    with pytest.raises(ValueError, match=msg):
        format_file_in_place(path, fast=True, mode=JUPYTER_MODE)


@pytest.mark.parametrize(
    "content",
    [
        pytest.param(
            '{"metadata": {}, "nbformat": 3, "nbformat_minor": 0, "worksheets": []}',
            id="version_3",
        ),
        pytest.param('{"metadata": {}, "cells": [{"cell_type": "code"}]}', id="source"),
        pytest.param(
            '{"cells": [{"cell_type": "code", "source": {"x=1": "keep me"}}]}',
            id="object_source",
        ),
        pytest.param('{"metadata": null, "cells": []}', id="metadata"),
        pytest.param("[]", id="list"),
    ],
)
def test_json_which_is_not_a_version_4_notebook(content: str) -> None:
    with pytest.raises(ValueError, match="Not a valid version 4 Jupyter notebook"):
        format_file_contents(content, fast=True, mode=JUPYTER_MODE)


def test_notebook_with_string_source() -> None:
    content = '{"cells": [{"cell_type": "code", "source": "x=1"}]}'
    result = format_file_contents(content, fast=True, mode=JUPYTER_MODE)
    assert json.loads(result)["cells"][0]["source"] == ["x = 1"]


def test_ipynb_diff_with_change() -> None:
    result = runner.invoke(
        main,
        [
            str(get_case_path("jupyter", "notebook_trailing_newline.ipynb")),
            "--diff",
            f"--config={EMPTY_CONFIG}",
        ],
    )
    expected = "@@ -1,3 +1,3 @@\n %%time\n \n-print('foo')\n+print(\"foo\")\n"
    assert expected in result.output


@pytest.mark.parametrize("option", ["--ipynb", "--stdin-filename=example.ipynb"])
def test_ipynb_diff_from_stdin(option: str) -> None:
    notebook = {
        "cells": [
            {"cell_type": "markdown", "source": ["# Title"]},
            {"source": ["unknown=1"]},
            {"cell_type": "code", "source": ["x=1"], "outputs": [{"text": "output"}]},
        ]
    }
    result = runner.invoke(
        main,
        ["-", option, "--diff", f"--config={EMPTY_CONFIG}"],
        input=json.dumps(notebook),
    )
    assert result.exit_code == 0
    assert ":cell_2" in result.stdout
    assert "unknown" not in result.stdout
    assert "-x=1\n+x = 1\n" in result.stdout
    assert "Title" not in result.stdout
    assert "output" not in result.stdout


@pytest.mark.parametrize("from_stdin", [False, True])
@pytest.mark.parametrize("cell_newline", ["\n", "\r\n"])
def test_ipynb_diff_preserves_cell_line_endings(
    tmp_path: pathlib.Path, from_stdin: bool, cell_newline: str
) -> None:
    cell = {"cell_type": "code", "source": ["x=1" + cell_newline, "y=2"]}
    notebook = json.dumps({"cells": [cell]}, indent=1).replace("\n", "\r\n").encode()
    args = ["--diff", f"--config={EMPTY_CONFIG}"]
    if from_stdin:
        result = runner.invoke(main, ["-", "--ipynb", *args], input=notebook)
    else:
        path = tmp_path / "example.ipynb"
        path.write_bytes(notebook)
        result = runner.invoke(main, [str(path), *args])

    assert result.exit_code == 0
    expected = f"-x=1{cell_newline}-y=2\n+x = 1{cell_newline}+y = 2\n"
    assert expected.encode() in result.stdout_bytes


def test_empty_ipynb_diff_from_stdin() -> None:
    result = runner.invoke(
        main, ["-", "--ipynb", "--diff", f"--config={EMPTY_CONFIG}"], input=""
    )
    assert result.exit_code == 0
    assert result.output.startswith("All done!")


def test_ipynb_diff_with_no_change() -> None:
    result = runner.invoke(
        main,
        [
            str(get_case_path("jupyter", "notebook_without_changes.ipynb")),
            "--diff",
            f"--config={EMPTY_CONFIG}",
        ],
    )
    expected = "1 file would be left unchanged."
    assert expected in result.output


def test_cache_isnt_written_if_no_jupyter_deps_single(
    monkeypatch: MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    # Check that the cache isn't written to if Jupyter dependencies aren't installed.
    jupyter_dependencies_are_installed.cache_clear()
    nb = get_case_path("jupyter", "notebook_trailing_newline.ipynb")
    tmp_nb = tmp_path / "notebook.ipynb"
    tmp_nb.write_bytes(nb.read_bytes())
    monkeypatch.setattr("black.jupyter_dependencies_are_installed", lambda warn: False)
    result = runner.invoke(
        main, [str(tmp_path / "notebook.ipynb"), f"--config={EMPTY_CONFIG}"]
    )
    assert "No Python files are present to be formatted. Nothing to do" in result.output
    jupyter_dependencies_are_installed.cache_clear()
    monkeypatch.setattr("black.jupyter_dependencies_are_installed", lambda warn: True)
    result = runner.invoke(
        main, [str(tmp_path / "notebook.ipynb"), f"--config={EMPTY_CONFIG}"]
    )
    assert "reformatted" in result.output


def test_cache_isnt_written_if_no_jupyter_deps_dir(
    monkeypatch: MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    # Check that the cache isn't written to if Jupyter dependencies aren't installed.
    jupyter_dependencies_are_installed.cache_clear()
    nb = get_case_path("jupyter", "notebook_trailing_newline.ipynb")
    tmp_nb = tmp_path / "notebook.ipynb"
    tmp_nb.write_bytes(nb.read_bytes())
    monkeypatch.setattr(
        "black.files.jupyter_dependencies_are_installed", lambda warn: False
    )
    result = runner.invoke(main, [str(tmp_path), f"--config={EMPTY_CONFIG}"])
    assert "No Python files are present to be formatted. Nothing to do" in result.output
    jupyter_dependencies_are_installed.cache_clear()
    monkeypatch.setattr(
        "black.files.jupyter_dependencies_are_installed", lambda warn: True
    )
    result = runner.invoke(main, [str(tmp_path), f"--config={EMPTY_CONFIG}"])
    assert "reformatted" in result.output


def test_ipynb_flag(tmp_path: pathlib.Path) -> None:
    nb = get_case_path("jupyter", "notebook_trailing_newline.ipynb")
    tmp_nb = tmp_path / "notebook.a_file_extension_which_is_definitely_not_ipynb"
    tmp_nb.write_bytes(nb.read_bytes())
    result = runner.invoke(
        main,
        [
            str(tmp_nb),
            "--diff",
            "--ipynb",
            f"--config={EMPTY_CONFIG}",
        ],
    )
    expected = "@@ -1,3 +1,3 @@\n %%time\n \n-print('foo')\n+print(\"foo\")\n"
    assert expected in result.output


def test_skip_source_first_line_ignored_for_ipynb_file(tmp_path: pathlib.Path) -> None:
    nb = get_case_path("jupyter", "notebook_trailing_newline.ipynb")
    expected = format_file_contents(
        nb.read_text(encoding="utf-8"), fast=False, mode=JUPYTER_MODE
    )
    tmp_nb = tmp_path / "notebook.ipynb"
    tmp_nb.write_bytes(nb.read_bytes())
    result = runner.invoke(
        main, [str(tmp_nb), "--skip-source-first-line", f"--config={EMPTY_CONFIG}"]
    )
    assert result.exit_code == 0, result.output
    assert tmp_nb.read_text(encoding="utf-8") == expected


@pytest.mark.parametrize("indent", [None, 1])
@pytest.mark.parametrize(
    "args", [["-", "--ipynb"], ["-", "--stdin-filename=nb.ipynb"], ["--ipynb"]]
)
def test_skip_source_first_line_ignored_for_ipynb_string(
    args: list[str], indent: int | None
) -> None:
    notebook = {
        "cells": [{"cell_type": "code", "source": ["x=1"], "outputs": []}],
        "metadata": {},
    }
    src = json.dumps(notebook, indent=indent)
    if "-" not in args:
        args = [*args, "--code", src]
    result = runner.invoke(
        main,
        [*args, "-q", "--skip-source-first-line", f"--config={EMPTY_CONFIG}"],
        input=src,
    )
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["cells"][0]["source"] == ["x = 1"]


def test_line_ranges_with_ipynb_file(tmp_path: pathlib.Path) -> None:
    # Notebooks detected by their extension can't use --line-ranges either.
    nb = get_case_path("jupyter", "notebook_trailing_newline.ipynb")
    tmp_nb = tmp_path / "notebook.ipynb"
    tmp_nb.write_bytes(nb.read_bytes())
    result = runner.invoke(
        main, [str(tmp_nb), "--line-ranges=1-1", f"--config={EMPTY_CONFIG}"]
    )
    assert result.exit_code == 1
    assert "Cannot use --line-ranges with ipynb files." in result.output
    assert tmp_nb.read_bytes() == nb.read_bytes()


def test_line_ranges_with_ipynb_stdin_filename() -> None:
    nb = get_case_path("jupyter", "notebook_trailing_newline.ipynb")
    result = runner.invoke(
        main,
        [
            "-",
            "--stdin-filename=notebook.ipynb",
            "--line-ranges=1-1",
            f"--config={EMPTY_CONFIG}",
        ],
        input=nb.read_bytes(),
    )
    assert result.exit_code == 1
    assert "Cannot use --line-ranges with ipynb files." in result.output


def test_ipynb_and_pyi_flags() -> None:
    nb = get_case_path("jupyter", "notebook_trailing_newline.ipynb")
    result = runner.invoke(
        main,
        [
            str(nb),
            "--pyi",
            "--ipynb",
            "--diff",
            f"--config={EMPTY_CONFIG}",
        ],
    )
    assert isinstance(result.exception, SystemExit)
    expected = "Cannot pass both `pyi` and `ipynb` flags!\n"
    assert result.output == expected


def test_unable_to_replace_magics(monkeypatch: MonkeyPatch) -> None:
    src = '%%time\na = b"foo"'
    monkeypatch.setattr("secrets.token_hex", lambda _: "foo")
    with pytest.raises(
        AssertionError, match="Black was not able to replace IPython magic"
    ):
        format_cell(src, fast=True, mode=JUPYTER_MODE)


def test_stdin_crlf_without_trailing_newline() -> None:
    # Notebooks saved on Windows use CRLF endings and often lack a final newline,
    # so the trailing-newline fixup in `format_stdin_to_stdout()` runs. stdout is
    # written with newline translation, so the fixup must add "\n" rather than the
    # detected "\r\n", which used to produce "\r\r\n".
    nb = get_case_path("jupyter", "notebook_without_changes.ipynb")
    contents = nb.read_text(encoding="utf8").rstrip("\n").replace("\n", "\r\n")
    result = runner.invoke(
        main,
        ["-", "--ipynb", f"--config={EMPTY_CONFIG}"],
        input=contents.encode(),
    )
    assert result.exit_code == 0
    assert result.stdout_bytes.startswith(contents.encode() + b"\r\n")


def test_ipynb_diff_only_code_cells() -> None:
    import json

    from black.output import ipynb_diff

    a = {
        "cells": [
            {"cell_type": "code", "source": ["x = 1\n"]},
            {"cell_type": "markdown", "source": ["# Title\n"]},
        ]
    }
    b = {
        "cells": [
            {"cell_type": "code", "source": ["x = 2\n"]},
            {"cell_type": "markdown", "source": ["# Changed\n"]},
        ]
    }
    result = ipynb_diff(json.dumps(a), json.dumps(b), "a.ipynb", "b.ipynb")
    assert "-x = 1" in result
    assert "+x = 2" in result
    assert "a.ipynb:cell_0" in result
    # markdown cells are not diffed
    assert "Title" not in result
    assert "Changed" not in result
