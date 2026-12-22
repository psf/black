# Fits in 88 characters after `) -> `, but not after `def trailing(a, b) -> `
def trailing(a, b) -> (
    "collections.OrderedDict[str, list[tuple[int, some_package.SomeLongClassName]]]"  # noqa: F821
):
    pass


class C:
    # Too long after `    ) -> `, so the parentheses stay
    def indented(self) -> (
        "collections.OrderedDict[str, list[tuple[int, some_package.SomeLongClassName]]]"  # noqa: F821
    ):
        pass


def no_parameters() -> (
    "collections.OrderedDict[str, list[tuple[int, some_package.SomeLongClassName]]]"  # noqa: F821
):
    pass


def own_line() -> (
    "collections.OrderedDict[str, list[tuple[int, some_package.SomeLongClassName]]]"
    # circular import
):
    pass


def own_line_with_parameters(a, b) -> (
    "collections.OrderedDict[str, list[tuple[int, some_package.SomeLongClassName]]]"
    # circular import
):
    pass


def trailing_and_own_line(a, b) -> (
    "collections.OrderedDict[str, list[tuple[int, some_package.SomeLongClassName]]]"  # noqa: F821
    # circular import
):
    pass


def above_and_trailing() -> (  # quoted, SomeLongClassName is only imported for type checking
    "collections.OrderedDict[str, some_package.SomeLongClassName]"  # noqa: F821
):
    pass


# Only the first line of the string counts
def multiline() -> (
    """collections.OrderedDict[
    str, list[tuple[int, some_package.SomeLongClassName, some_package.SomeLongClassName]]]"""
):
    pass

# output

# Fits in 88 characters after `) -> `, but not after `def trailing(a, b) -> `
def trailing(
    a, b
) -> (
    "collections.OrderedDict[str, list[tuple[int, some_package.SomeLongClassName]]]"
):  # noqa: F821
    pass


class C:
    # Too long after `    ) -> `, so the parentheses stay
    def indented(
        self,
    ) -> (
        "collections.OrderedDict[str, list[tuple[int, some_package.SomeLongClassName]]]"  # noqa: F821
    ):
        pass


def no_parameters() -> (
    "collections.OrderedDict[str, list[tuple[int, some_package.SomeLongClassName]]]"  # noqa: F821
):
    pass


def own_line() -> (
    "collections.OrderedDict[str, list[tuple[int, some_package.SomeLongClassName]]]"
    # circular import
):
    pass


def own_line_with_parameters(a, b) -> (
    "collections.OrderedDict[str, list[tuple[int, some_package.SomeLongClassName]]]"
    # circular import
):
    pass


def trailing_and_own_line(a, b) -> (
    "collections.OrderedDict[str, list[tuple[int, some_package.SomeLongClassName]]]"  # noqa: F821
    # circular import
):
    pass


def above_and_trailing() -> (  # quoted, SomeLongClassName is only imported for type checking
    "collections.OrderedDict[str, some_package.SomeLongClassName]"  # noqa: F821
):
    pass


# Only the first line of the string counts
def multiline() -> """collections.OrderedDict[
    str, list[tuple[int, some_package.SomeLongClassName, some_package.SomeLongClassName]]]""":
    pass
