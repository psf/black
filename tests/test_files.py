from packaging.specifiers import SpecifierSet

from black.files import strip_specifier_set


def test_strip_specifier_set_preserves_arbitrary_equality() -> None:
    specifiers = SpecifierSet("===foo")
    assert strip_specifier_set(specifiers) == specifiers


def test_strip_specifier_set_mixed_arbitrary_and_pep440() -> None:
    assert strip_specifier_set(SpecifierSet("===foo,>=3.10.2")) == SpecifierSet(
        "===foo,>=3.10"
    )
