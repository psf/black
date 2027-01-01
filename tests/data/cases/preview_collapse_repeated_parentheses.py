# flags: --preview --minimum-version=3.10
if not ((x and y)):
    pass

if data and (
    (
        some_really_really_long_function_name()
        and another_really_really_long_function_name()
    )
):
    pass

total = price * (((1 + tax)))
negative = -((a + b))
attribute = ((a + b)).real
call = ((lambda: 1))()
conditional = ((a if b else c)) + 1
walrus = x and ((y := 1))
elements = [((a + b)), ((c, d)), *((e + f))]
print(((a, b)), ((a,)), ((a + b)), key=((a or b)))
print(((x for x in y)))
print((((), (()))))
for x in ((*a, *b)):
    pass


async def f():
    return a or ((await b)), ((yield))


# All comments are kept
value = a * ((  # opening
    b + c  # content
    # closing
))
value = a * (
    # before
    (b + c)  # after
    # last
)
value = a * (  # one
    (  # two
        b + c  # three
    )  # four
)  # five

# These parentheses make a tuple
with ((a, b)):
    pass
with ((a,)):
    pass
with ((a, b)) as c:
    pass
with ((open("file"))) as c, ((d)):
    pass

# fmt: off
value = a * ((b + c))
# fmt: on
value = a * ((b + c))  # fmt: skip



# output

if not (x and y):
    pass

if data and (
    some_really_really_long_function_name()
    and another_really_really_long_function_name()
):
    pass

total = price * (1 + tax)
negative = -(a + b)
attribute = (a + b).real
call = (lambda: 1)()
conditional = (a if b else c) + 1
walrus = x and (y := 1)
elements = [(a + b), (c, d), *(e + f)]
print((a, b), (a,), (a + b), key=(a or b))
print(x for x in y)
print(((), (())))
for x in (*a, *b):
    pass


async def f():
    return a or (await b), (yield)


# All comments are kept
value = a * (  # opening
    b + c  # content
    # closing
)
value = a * (
    # before
    b + c  # after
    # last
)
value = a * (  # one
    # two
    b + c  # three
    # four
)  # five

# These parentheses make a tuple
with ((a, b)):
    pass
with ((a,)):
    pass
with (a, b) as c:
    pass
with open("file") as c, d:
    pass

# fmt: off
value = a * ((b + c))
# fmt: on
value = a * ((b + c))  # fmt: skip
