# flags: --fast

lazy = "still an identifier"


def eager():
    lazy = "still an identifier"
    return lazy


flattened = [*item for item in items]
generator = (*item for item in items)
combined = {*members for members in groups}
merged = {**mapping for mapping in mappings}
total = sum(*item for item in items)


async def collect():
    return [*item async for item in items_async]


x = 1

lazy import a

if True:
    pass
try:
    pass
except Exception:
    pass


if True:
    pass

d = {1: lazy}


def f(x: lazy = 1):
    pass


slice_lazy = a[1:lazy]
ann: lazy

lazy = 1
lazy

lazy  # comment

# output

lazy = "still an identifier"


def eager():
    lazy = "still an identifier"
    return lazy


flattened = [*item for item in items]
generator = (*item for item in items)
combined = {*members for members in groups}
merged = {**mapping for mapping in mappings}
total = sum(*item for item in items)


async def collect():
    return [*item async for item in items_async]


x = 1
lazy import a

if True:
    pass
try:
    pass
except Exception:
    pass


if True:
    pass

d = {1: lazy}


def f(x: lazy = 1):
    pass


slice_lazy = a[1:lazy]
ann: lazy

lazy = 1
lazy

lazy  # comment
