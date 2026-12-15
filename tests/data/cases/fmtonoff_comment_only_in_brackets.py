x = [
    # comment
    # fmt: off
    # fmt: on
    1,
]

foo(
    a,
    # comment
    # fmt: off
    # fmt: on
    b,
)

y = [  # trailing comment
    # fmt: off
    # fmt: on
    1,
]

# output

x = [
    # comment
    # fmt: off
    # fmt: on
    1,
]

foo(
    a,
    # comment
    # fmt: off
    # fmt: on
    b,
)

y = [  # trailing comment
    # fmt: off
    # fmt: on
    1,
]
