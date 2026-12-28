# flags: --preview
# Regression test for https://github.com/psf/black/issues/6015.
# A comment on an item other than the last one must not be moved to the end of
# the collapsed line, where it would merge with the trailing comment.
result = f(
    a,  # first
    b)  # noqa: E501

from x import (
    a,  # first
    b)  # second

items = [
    a,  # first
    b]

items = {
    a,  # first
    b}

mapping = {
    "a": 1,  # first
    "b": 2}

pair = (
    a,  # first
    b)

result = f(
    a,  # first
    b,  # second
    c)  # third

result = f(a,  # first
    b)  # noqa: E501

def func(
    a,  # first
    b): pass

class C(
    A,  # first
    B): pass

result = f(
    g(a,  # first
      b),
    c,
)

if (
    a  # first
    and b
):
    pass

result = (
    a  # first
    + b  # second
)

# Comments on the last item, or after the closing bracket, still collapse.
result = f(
    a,
    b  # last
)

result = f(
    a,
    b)  # last

def func(
    a,
    b  # last
): pass

if (
    a
    and b  # last
):
    pass

# A single argument keeps its comment without being exploded further.
f(
    a,  # only
)

# A comment after an opening bracket is still moved out, as before.
result = f(  # open
    a,
    b)  # close

# A comment on the last argument of an inner call, when the outer call has a
# later argument, must not move past that argument.
value = max(
    abs(
        allowed  # noqa: F821
    ),
    missing)

value = max(
    abs(
        min(
            allowed  # noqa: F821
        )
    ),
    missing)

value = f(
    abs(
        a  # c
    ),
    b)  # noqa: E501

# The same applies to nested lists, tuples, and subscripts.
x = [
    [
        a  # c
    ],
    b]

x = (
    [
        a  # c
    ],
    b)

x = f(
    a[
        0  # c
    ],
    b)

# An inner construct that is the last item of the outer one still collapses.
value = max(
    abs(
        allowed  # noqa: F821
    ))

# output
# Regression test for https://github.com/psf/black/issues/6015.
# A comment on an item other than the last one must not be moved to the end of
# the collapsed line, where it would merge with the trailing comment.
result = f(
    a,  # first
    b,
)  # noqa: E501

from x import (
    a,  # first
    b,
)  # second

items = [
    a,  # first
    b,
]

items = {
    a,  # first
    b,
}

mapping = {
    "a": 1,  # first
    "b": 2,
}

pair = (
    a,  # first
    b,
)

result = f(
    a,  # first
    b,  # second
    c,
)  # third

result = f(
    a,  # first
    b,
)  # noqa: E501


def func(
    a,  # first
    b,
):
    pass


class C(
    A,  # first
    B,
):
    pass


result = f(
    g(
        a,  # first
        b,
    ),
    c,
)

if (
    a  # first
    and b
):
    pass

result = (
    a  # first
    + b  # second
)

# Comments on the last item, or after the closing bracket, still collapse.
result = f(a, b)  # last

result = f(a, b)  # last


def func(a, b):  # last
    pass


if a and b:  # last
    pass

# A single argument keeps its comment without being exploded further.
f(
    a,  # only
)

# A comment after an opening bracket is still moved out, as before.
result = f(a, b)  # open  # close

# A comment on the last argument of an inner call, when the outer call has a
# later argument, must not move past that argument.
value = max(
    abs(allowed),  # noqa: F821
    missing,
)

value = max(
    abs(min(allowed)),  # noqa: F821
    missing,
)

value = f(
    abs(a),  # c
    b,
)  # noqa: E501

# The same applies to nested lists, tuples, and subscripts.
x = [
    [a],  # c
    b,
]

x = (
    [a],  # c
    b,
)

x = f(
    a[0],  # c
    b,
)

# An inner construct that is the last item of the outer one still collapses.
value = max(abs(allowed))  # noqa: F821
