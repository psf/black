# `# fmt: skip` on the last line of a parameter whose type starts on the line above.
# The hidden code runs past the end of the type, through the default value and the
# comma, so the type can't be wrapped in invisible parentheses.

def f(
    a: int
    | None = None,  # fmt: skip
    b: int   =   1,
):
    pass


def g(
    callback: Callable[[int], str]  # comment
    | None = None, flag: bool   =   False,  # fmt: skip
    **kwargs: Any,
) -> None:
    pass

# output

# `# fmt: skip` on the last line of a parameter whose type starts on the line above.
# The hidden code runs past the end of the type, through the default value and the
# comma, so the type can't be wrapped in invisible parentheses.


def f(
    a: int
    | None = None,  # fmt: skip
    b: int = 1,
):
    pass


def g(
    callback: Callable[[int], str]  # comment
    | None = None, flag: bool   =   False,  # fmt: skip
    **kwargs: Any,
) -> None:
    pass
