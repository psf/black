# `# fmt: skip` on the opening bracket of an item in a collection or an argument
# list. The hidden code ends in code, not in a comment, so the comma after the
# closing bracket must stay on that line instead of moving to a line of its own.

foo(
    bar=[  # fmt: skip
        1,
    ],
    baz=2,
)

config = {
    "a": [  # fmt: skip
        1,
    ],
    "b": 2,
}

foo(
    [  # fmt: skip
        1,
    ], baz
)

foo(
    [  # fmt: skip
        1,
    ]
    ,
)

foo(
    [  # fmt: skip
        1,
    ].copy(),
    baz,
)


def f(
    a=[  # fmt: skip
        1,
    ],
    b=2,
):
    pass

# output

# `# fmt: skip` on the opening bracket of an item in a collection or an argument
# list. The hidden code ends in code, not in a comment, so the comma after the
# closing bracket must stay on that line instead of moving to a line of its own.

foo(
    bar=[  # fmt: skip
        1,
    ],
    baz=2,
)

config = {
    "a": [  # fmt: skip
        1,
    ],
    "b": 2,
}

foo(
    [  # fmt: skip
        1,
    ],
    baz,
)

foo(
    [  # fmt: skip
        1,
    ],
)

foo(
    [  # fmt: skip
        1,
    ].copy(),
    baz,
)


def f(
    a=[  # fmt: skip
        1,
    ],
    b=2,
):
    pass
