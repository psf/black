import pathlib

import pytest
from click.testing import CliRunner

from black import jupyter_dependencies_are_installed, main
from tests.util import get_case_path

pytestmark = pytest.mark.no_jupyter

runner = CliRunner()


@pytest.mark.parametrize("use_code", [False, True])
def test_explicit_ipynb_reports_missing_dependencies(use_code: bool) -> None:
    source = get_case_path("jupyter", "notebook_trailing_newline.ipynb").read_text(
        encoding="utf-8"
    )
    args = ["--code", source] if use_code else ["-"]
    result = runner.invoke(main, ["--ipynb", *args], input=source)
    assert result.exit_code == 123
    assert 'pip install "black[jupyter]"' in result.output
    assert "No module named" not in result.output


def test_ipynb_diff_with_no_change_single() -> None:
    jupyter_dependencies_are_installed.cache_clear()
    path = get_case_path("jupyter", "notebook_trailing_newline.ipynb")
    result = runner.invoke(main, [str(path)])
    expected_output = (
        "Skipping .ipynb files as Jupyter dependencies are not installed.\n"
        'You can fix this by running ``pip install "black[jupyter]"``\n'
    )
    assert expected_output in result.output


def test_ipynb_diff_with_no_change_dir(tmp_path: pathlib.Path) -> None:
    jupyter_dependencies_are_installed.cache_clear()
    runner = CliRunner()
    nb = get_case_path("jupyter", "notebook_trailing_newline.ipynb")
    tmp_nb = tmp_path / "notebook.ipynb"
    tmp_nb.write_bytes(nb.read_bytes())
    result = runner.invoke(main, [str(tmp_path)])
    expected_output = (
        "Skipping .ipynb files as Jupyter dependencies are not installed.\n"
        'You can fix this by running ``pip install "black[jupyter]"``\n'
    )
    assert expected_output in result.output
