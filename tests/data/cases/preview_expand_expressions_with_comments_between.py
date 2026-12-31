# flags: --preview
# 1
def f():
    return (
        # check the type_info node is the var (not a decorated function, etc.)
        var.name in var.info.names
        and var.info.names[var.name].node is var
        and not var.is_classvar
        # variables without annotations are treated as classvar
        and not var.is_inferred
    )


x = (
    # 2
    aaa and bbb
)

x = (
    aaa and bbb
    # 3
)

x = [
    item for item in items
    # 4
]

x = (
    # 5 leading
    aaa
    and foo(
        bbb,
        # 5 nested
        ccc,
    )
    and ddd
)

x = (
    # 6
    foo.bar(1).baz(2).qux(3)  # between trailers
)

x = (
    1
    # 7
    == 2
)

x = (
    a
    # 8
    not in b
)

x = (
    a
    # 9
    is not b
)


async def f():
    return [
        x
        # 10
        async for x in items
    ]


x = (
    a
    # 11a
    not in b
)

x = (
    a
    # 11b
    is not b
)


async def f():
    return [
        x
        # 11c
        async for x in items
    ]


x = [
    x
    for x in items
    # 12
    if x
]

x = (
    aaa
    # 13 first
    # 13 second
    and bbb
)

x = (
    aaa
    # 14 first
    and bbb
    # 14 second
    and ccc
)

x = (
    aaa
    # 15
    and bbb
    and ccc
)

x = (
    1
    # 16
    == 2
)

x = (
    aaa +
    # 17
    bbb
    == ccc
)

y = (
    x
    == aaa +
    # 18
    bbb
)

x = aaa and (
    bbb
    # 19
    or ccc
)

x = (
    "aaa"
    # 20
    "bbb"
    "ccc"
)

x = (
    aaa
    and
    # fmt: off
    bbb  +  21
    # fmt: on
    and ccc
)

x = (
    aaa
    and
    bbb  +  22  # fmt: skip
    and ccc
)

x = (
    foo.bar
    # 23
    (1)
    .baz(2)
    .qux(3)
)

x = (
    1
    # 24
    == 2  # trailing
)

x = (
    aaa and  # 25 first
    # 25 second
    bbb
)

x = (
    aaa  # 26 first
    # 26 second
    and  # 26 third
    # 26 fourth
    bbb  # 26 fifth
)

x = (
    a not in  # 27 first
    # 27 second
    b
)

x = [
    x for x in items if  # 28 first
    # 28 second
    x
]

# output
# 1
def f():
    return (
        # check the type_info node is the var (not a decorated function, etc.)
        var.name in var.info.names
        and var.info.names[var.name].node is var
        and not var.is_classvar
        # variables without annotations are treated as classvar
        and not var.is_inferred
    )


x = (
    # 2
    aaa and bbb
)

x = (
    aaa and bbb
    # 3
)

x = [
    item for item in items
    # 4
]

x = (
    # 5 leading
    aaa
    and foo(
        bbb,
        # 5 nested
        ccc,
    )
    and ddd
)

x = (
    # 6
    foo.bar(1).baz(2).qux(3)  # between trailers
)

x = (
    1
    # 7
    == 2
)

x = (
    a
    # 8
    not in b
)

x = (
    a
    # 9
    is not b
)


async def f():
    return [
        x
        # 10
        async for x in items
    ]


x = (
    a
    # 11a
    not in b
)

x = (
    a
    # 11b
    is not b
)


async def f():
    return [
        x
        # 11c
        async for x in items
    ]


x = [
    x
    for x in items
    # 12
    if x
]

x = (
    aaa
    # 13 first
    # 13 second
    and bbb
)

x = (
    aaa
    # 14 first
    and bbb
    # 14 second
    and ccc
)

x = (
    aaa
    # 15
    and bbb
    and ccc
)

x = (
    1
    # 16
    == 2
)

x = (
    aaa +
    # 17
    bbb
    == ccc
)

y = (
    x
    == aaa +
    # 18
    bbb
)

x = aaa and (
    bbb
    # 19
    or ccc
)

x = (
    "aaa"
    # 20
    "bbb"
    "ccc"
)

x = (
    aaa
    and
    # fmt: off
    bbb  +  21
    # fmt: on
    and ccc
)

x = (
    aaa
    and
    bbb  +  22  # fmt: skip
    and ccc
)

x = (
    foo
    .bar
    # 23
    (1)
    .baz(2)
    .qux(3)
)

x = (
    1
    # 24
    == 2  # trailing
)

x = (
    aaa  # 25 first
    # 25 second
    and bbb
)

x = (
    aaa  # 26 first
    # 26 second
    # 26 third
    # 26 fourth
    and bbb  # 26 fifth
)

x = (
    a  # 27 first
    # 27 second
    not in b
)

x = [
    x
    for x in items  # 28 first
    # 28 second
    if x
]
