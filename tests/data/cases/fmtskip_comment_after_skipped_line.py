# A comment on its own line after a `# fmt: skip` line stays on its own line.
# It used to be joined onto the skipped line, and a `# type: ignore` moved that
# way made Black fail with "produced code that is not equivalent to the source".
foo(
    a,  # fmt: skip
    # comment
)

foo(
    a  ,  # fmt: skip
    # first
    # second
)

def f(
    a: int,  # fmt: skip
    # type: ignore
) -> None:
    pass

foo(
    a,
    # fmt: skip
    # comment
)

# output

# A comment on its own line after a `# fmt: skip` line stays on its own line.
# It used to be joined onto the skipped line, and a `# type: ignore` moved that
# way made Black fail with "produced code that is not equivalent to the source".
foo(
    a,  # fmt: skip
    # comment
)

foo(
    a  ,  # fmt: skip
    # first
    # second
)


def f(
    a: int,  # fmt: skip
    # type: ignore
) -> None:
    pass


foo(
    a,
    # fmt: skip
    # comment
)
