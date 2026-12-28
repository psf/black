# flags: --ignore-fmt-comments
c =    6  # fmt: skip
j =     1 # fmt: skip

print () # fmt:skip

if (
    a == 3
    and b    != 9  # fmt: skip
    and c is not None
):
    print("I'm good!")

def foo(): return "mock"  # fmt: skip
if True: print("yay")  # fmt: skip
for i in range(10): print(i)  # fmt: skip
if True: print("this"); print("that")  # fmt: skip
while True: print("loop"); break  # fmt: skip
for x in [1, 2]: print(x); print("done")  # fmt: skip
def f(x: int): return x # fmt: skip
while j < 10: j += 1  # fmt: skip

t = (
    {"foo": "very long string", "bar": "another very long string", "baz": "we should run out of space by now"},  # fmt: skip
)
l2 = ["But this list shouldn't", "even though it also has", "way too many characters in it"]  # fmt: skip
b = [c for c in "A very long string that would normally generate some kind of collapse, since it is this long"] # fmt: skip

v = (
    foo_dict  # fmt: skip
    .setdefault("a", {})
    .setdefault("b", {})
    .setdefault("c", {})
    .setdefault("d", {})
    .setdefault("e", {})
)


async def afn():
    async with give_me_async_context(): print("a"); print("b")  # fmt: skip
    async for i in some_async_iter(): print(i); print("done")  # fmt: skip
    async def inner(): x = 1; return x  # fmt: skip


# Make sure a leading comment is not removed.
def some_func(  unformatted,  args  ):  # fmt: skip
    print("I am some_func")
    return 0
    # Make sure this comment is not removed.


# Make sure a leading comment is not removed.
class SomeClass(  Unformatted,  SuperClasses  ):  # fmt: skip
    def some_method(  self,  unformatted,  args  ):  # fmt: skip
        print("I am some_method")
        return 0

    async def some_async_method(  self,  unformatted,  args  ):  # fmt: skip
        print("I am some_async_method")
        await asyncio.sleep(1)


# Make sure a leading comment is not removed.
if  unformatted_call(  args  ):  # fmt: skip
    print("First branch")
    # Make sure this is not removed.
elif  another_unformatted_call(  args  ):  # fmt: skip
    print("Second branch")
else  :  # fmt: skip
    print("Last branch")


while  some_condition(  unformatted,  args  ):  # fmt: skip
    print("Do something")


for  i  in  some_iter(  unformatted,  args  ):  # fmt: skip
    print("Do something")


async def test_async_for():
    async  for  i  in  some_async_iter(  unformatted,  args  ):  # fmt: skip
        print("Do something")


try  :  # fmt: skip
    some_call()
except  UnformattedError  as  ex:  # fmt: skip
    handle_exception()
finally  :  # fmt: skip
    finally_call()


with  give_me_context(  unformatted,  args  ):  # fmt: skip
    print("Do something")


async def test_async_with():
    async  with  give_me_async_context(  unformatted,  args  ):  # fmt: skip
        print("Do something")

# output
c = 6  # fmt: skip
j = 1  # fmt: skip

print()  # fmt:skip

if a == 3 and b != 9 and c is not None:  # fmt: skip
    print("I'm good!")


def foo():
    return "mock"  # fmt: skip


if True:
    print("yay")  # fmt: skip
for i in range(10):
    print(i)  # fmt: skip
if True:
    print("this")
    print("that")  # fmt: skip
while True:
    print("loop")
    break  # fmt: skip
for x in [1, 2]:
    print(x)
    print("done")  # fmt: skip


def f(x: int):
    return x  # fmt: skip


while j < 10:
    j += 1  # fmt: skip

t = (
    {
        "foo": "very long string",
        "bar": "another very long string",
        "baz": "we should run out of space by now",
    },  # fmt: skip
)
l2 = [
    "But this list shouldn't",
    "even though it also has",
    "way too many characters in it",
]  # fmt: skip
b = [
    c
    for c in "A very long string that would normally generate some kind of collapse, since it is this long"
]  # fmt: skip

v = (
    foo_dict.setdefault("a", {})  # fmt: skip
    .setdefault("b", {})
    .setdefault("c", {})
    .setdefault("d", {})
    .setdefault("e", {})
)


async def afn():
    async with give_me_async_context():
        print("a")
        print("b")  # fmt: skip
    async for i in some_async_iter():
        print(i)
        print("done")  # fmt: skip

    async def inner():
        x = 1
        return x  # fmt: skip


# Make sure a leading comment is not removed.
def some_func(unformatted, args):  # fmt: skip
    print("I am some_func")
    return 0
    # Make sure this comment is not removed.


# Make sure a leading comment is not removed.
class SomeClass(Unformatted, SuperClasses):  # fmt: skip
    def some_method(self, unformatted, args):  # fmt: skip
        print("I am some_method")
        return 0

    async def some_async_method(self, unformatted, args):  # fmt: skip
        print("I am some_async_method")
        await asyncio.sleep(1)


# Make sure a leading comment is not removed.
if unformatted_call(args):  # fmt: skip
    print("First branch")
    # Make sure this is not removed.
elif another_unformatted_call(args):  # fmt: skip
    print("Second branch")
else:  # fmt: skip
    print("Last branch")


while some_condition(unformatted, args):  # fmt: skip
    print("Do something")


for i in some_iter(unformatted, args):  # fmt: skip
    print("Do something")


async def test_async_for():
    async for i in some_async_iter(unformatted, args):  # fmt: skip
        print("Do something")


try:  # fmt: skip
    some_call()
except UnformattedError as ex:  # fmt: skip
    handle_exception()
finally:  # fmt: skip
    finally_call()


with give_me_context(unformatted, args):  # fmt: skip
    print("Do something")


async def test_async_with():
    async with give_me_async_context(unformatted, args):  # fmt: skip
        print("Do something")
