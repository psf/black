# flags: --ignore-fmt-comments
# fmt: off
from third_party import (X,
                         Y, Z)
# fmt: on

# fmt: off
def func_no_args():
  a; b; c
  if True: raise RuntimeError
  if False: ...
  for i in range(10):
    print(i)
    continue
  exec('new-style exec', {}, {})
  return None
async def coroutine(arg, exec=False):
 'Single-line docstring. Multiline is harder to reformat.'
 async with some_connection() as conn:
     await conn.do_what_i_mean('SELECT bobby, tables FROM xkcd', timeout=2)
 await asyncio.sleep(1)
@asyncio.coroutine
@some_decorator(
with_args=True,
many_args=[1,2,3]
)
def function_signature_stress_test(number:int,no_annotation=None,text:str='default',* ,debug:bool=False,**kwargs) -> str:
 return text[number:-1]
# fmt: on

[
    (1, 2),
    # fmt: off
    (3,
       4),
    # fmt: on
    (5, 6),
]

# fmt: off
x = [
    1, 2,
    3, 4,
]
# fmt: on

something = {
    # fmt: off
    key: 'value',
}

# fmt: off
yield  'hello'
# No formatting to the end of the file
l=[1,2,3]
d={'a':1,
   'b':2}

# output
# fmt: off
from third_party import X, Y, Z

# fmt: on


# fmt: off
def func_no_args():
    a
    b
    c
    if True:
        raise RuntimeError
    if False:
        ...
    for i in range(10):
        print(i)
        continue
    exec("new-style exec", {}, {})
    return None


async def coroutine(arg, exec=False):
    "Single-line docstring. Multiline is harder to reformat."
    async with some_connection() as conn:
        await conn.do_what_i_mean("SELECT bobby, tables FROM xkcd", timeout=2)
    await asyncio.sleep(1)


@asyncio.coroutine
@some_decorator(with_args=True, many_args=[1, 2, 3])
def function_signature_stress_test(
    number: int,
    no_annotation=None,
    text: str = "default",
    *,
    debug: bool = False,
    **kwargs,
) -> str:
    return text[number:-1]


# fmt: on

[
    (1, 2),
    # fmt: off
    (3, 4),
    # fmt: on
    (5, 6),
]

# fmt: off
x = [
    1,
    2,
    3,
    4,
]
# fmt: on

something = {
    # fmt: off
    key: "value",
}

# fmt: off
yield "hello"
# No formatting to the end of the file
l = [1, 2, 3]
d = {"a": 1, "b": 2}
