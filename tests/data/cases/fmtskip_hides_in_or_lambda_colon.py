# A `# fmt: skip` line starting with the `in` of a comprehension, or holding the
# `:` of a lambda, hides it in a standalone comment. The closing bracket then
# didn't match, since the depth added after `for` or `lambda` was never removed.

[
    x
    for x
    in [  # fmt: skip
        1
    ]
]

[
    x
    for x
    # comment
    in y  # fmt: skip
    if x
]

{
    k: v
    for k, v
    in d.items()  # fmt: skip
    if v
}


async def f():
    return [
        x
        async for x
        in (  # fmt: skip
            y
        )
    ]


(
    lambda
    :  # fmt: skip
    None
)

(
    lambda
    # comment
    x: [  # fmt: skip
    ]
)

f(
    lambda
    a, b: a + b,  # fmt: skip
    c,
)
