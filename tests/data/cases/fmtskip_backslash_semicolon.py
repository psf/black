# `# fmt: skip` on a semicolon-separated line with a backslash continuation.
# The continuation does not end the logical line, so the whole line stays unformatted.
x = 1 + \
    2; y = 3  # fmt: skip
z  =  4

a = 1; b = 2 + \
    3; c = 4  # fmt: skip

x = 1 \
    + 2; y = 3  # fmt: skip

assert a and \
    b; c = 1  # fmt: skip

import a, \
    b; c = 1  # fmt: skip

from a import b, \
    c; d = 1  # fmt: skip


def foo():
    j  =  3
    x = 1 + \
        2; y = 3  # fmt: skip
    return x + y


def bar():
    return a + \
        b; c = 1  # fmt: skip


def after_comment_ending_with_backslash():
    a  =  1  # note\
    b = 2 + \
        3; c = 4  # fmt: skip


x = 1 + \
\
    2; y = 3  # fmt: skip

# output
# `# fmt: skip` on a semicolon-separated line with a backslash continuation.
# The continuation does not end the logical line, so the whole line stays unformatted.
x = 1 + \
    2; y = 3  # fmt: skip
z = 4

a = 1; b = 2 + \
    3; c = 4  # fmt: skip

x = 1 \
    + 2; y = 3  # fmt: skip

assert a and \
    b; c = 1  # fmt: skip

import a, \
    b; c = 1  # fmt: skip

from a import b, \
    c; d = 1  # fmt: skip


def foo():
    j = 3
    x = 1 + \
        2; y = 3  # fmt: skip
    return x + y


def bar():
    return a + \
        b; c = 1  # fmt: skip


def after_comment_ending_with_backslash():
    a = 1  # note\
    b = 2 + \
        3; c = 4  # fmt: skip


x = 1 + \
\
    2; y = 3  # fmt: skip
