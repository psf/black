# flags: --target-version=py314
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
    open(path)
) if flag else nullcontext():
    pass

with (  # fmt: skip
    a
) or fallback():
    pass

with (  # fmt: skip
    a
) in b and c:
    pass


async def f():
    async with (  # fmt: skip
        a
    ) as b:
        pass

    async with (  # fmt: skip
        a
    ) as b, c as d, e as g:
        pass


with manager():
    value = (  # fmt: skip
        a + b
    )
    other = 1
