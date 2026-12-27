from pathlib import Path

from black.files import _path_is_ignored, get_gitignore


def test_nested_gitignore_negation_reincludes_directory(tmp_path: Path) -> None:
    root = tmp_path
    (root / ".gitignore").write_text(".vscode\n", encoding="utf-8")
    packages = root / "packages"
    packages.mkdir()
    (packages / ".gitignore").write_text("!playground/.vscode\n", encoding="utf-8")
    (packages / "playground" / ".vscode").mkdir(parents=True)
    gitignores = {root: get_gitignore(root), packages: get_gitignore(packages)}

    # The deeper .gitignore's negation wins over the ancestor exclusion.
    assert (
        _path_is_ignored("packages/playground/.vscode", root, gitignores, is_dir=True)
        is False
    )
