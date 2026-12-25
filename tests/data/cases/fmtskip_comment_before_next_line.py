# A comment on its own line after a `# fmt: skip` line, before more code in the
# same brackets, stays where it is and gets no blank lines added.
x = [
    1,  # fmt: skip
    # comment
    2,  # fmt: skip
]

y = [
    1,  # fmt: skip
    # comment
    2,
]

b = (
    "this is "  # fmt: skip
    # comment
    "a string"  # fmt: skip
)

foo(
    a,  # fmt: skip
    # comment
    b,
)
