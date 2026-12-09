# flags: --line-ranges=44-44
# NOTE: If you need to modify this file, pay special attention to the --line-ranges=
# flag above as it's formatting specifically these lines.

# `# fmt: skip` on the opening bracket of an `async with` / `async for` header
# hides the code before the bracket and leaves the rest of the header below it.
# Statements outside the range must stay intact.
async def fetch():
    async with (  # fmt: skip
        ctx
    ) in b and c:
        x  =  1


async def walk():
    async for item in (  # fmt: skip
        items
    ) or other:
        y  =  2


async def negated():
    async with not (  # fmt: skip
        ctx
    ) or b as c:
        pass


async def comma_items():
    async with a, (  # fmt: skip
        b
    ) as c:
        x  =  1


async def for_list():
    async for x in [  # fmt: skip
        1,
        2,
    ]:
        y  =  2


z  =  3

# output

# flags: --line-ranges=44-44
# NOTE: If you need to modify this file, pay special attention to the --line-ranges=
# flag above as it's formatting specifically these lines.

# `# fmt: skip` on the opening bracket of an `async with` / `async for` header
# hides the code before the bracket and leaves the rest of the header below it.
# Statements outside the range must stay intact.
async def fetch():
    async with (  # fmt: skip
        ctx
    ) in b and c:
        x  =  1


async def walk():
    async for item in (  # fmt: skip
        items
    ) or other:
        y  =  2


async def negated():
    async with not (  # fmt: skip
        ctx
    ) or b as c:
        pass


async def comma_items():
    async with a, (  # fmt: skip
        b
    ) as c:
        x  =  1


async def for_list():
    async for x in [  # fmt: skip
        1,
        2,
    ]:
        y  =  2


z = 3
