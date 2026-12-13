# flags: --target-version=py312

with (  # fmt: skip
    a
) as b:
    pass

with a as b, (  # fmt: skip
    c
) as d:
    pass

with (  # fmt: skip
    a,
    b,
) as c:
    pass

with (  # fmt: skip
    a
), b as c:
    pass

with (  # fmt: skip
    a
):
    pass


async def f():
    async with (  # fmt: skip
        a
    ) as b:
        pass

    async with a as b, (  # fmt: skip
        c
    ) as d:
        pass


# output

with (  # fmt: skip
    a
) as b:
    pass

with a as b, (  # fmt: skip
    c
) as d:
    pass

with (  # fmt: skip
    a,
    b,
) as c:
    pass

with (  # fmt: skip
    a
), b as c:
    pass

with (  # fmt: skip
    a
):
    pass


async def f():
    async with (  # fmt: skip
        a
    ) as b:
        pass

    async with a as b, (  # fmt: skip
        c
    ) as d:
        pass
