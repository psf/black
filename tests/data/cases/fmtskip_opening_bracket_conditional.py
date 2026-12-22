# `# fmt: skip` on an opening bracket can hide the start of a conditional
# expression. The rest of the expression stays after the closing bracket.

x = (  # fmt: skip
    a
) if condition else b

y = [  # fmt: skip
    1, 2] if condition else []

z = a if (  # fmt: skip
    b
) else c

f = lambda: (  # fmt: skip
    a
) if condition else b

while (  # fmt: skip
    a
) if condition else b:
    x  =  1


def f():
    return (  # fmt: skip
        a
    ) if condition else b

# The hidden code can also end in the middle of the condition or a branch.
a = (  # fmt: skip
    b
) + c if d else e

a = b if (  # fmt: skip
    c
) + 1 else d

a = b if [  # fmt: skip
    c
].attr else d

a = b if (  # fmt: skip
    c
) is not None and e else d

a = b if c else (  # fmt: skip
    d
) + 1


def f():
    return b if (  # fmt: skip
        c
    ) + 1 else d

# output

# `# fmt: skip` on an opening bracket can hide the start of a conditional
# expression. The rest of the expression stays after the closing bracket.

x = (  # fmt: skip
    a
) if condition else b

y = [  # fmt: skip
    1, 2] if condition else []

z = a if (  # fmt: skip
    b
) else c

f = lambda: (  # fmt: skip
    a
) if condition else b

while (  # fmt: skip
    a
) if condition else b:
    x = 1


def f():
    return (  # fmt: skip
        a
    ) if condition else b


# The hidden code can also end in the middle of the condition or a branch.
a = (  # fmt: skip
    b
) + c if d else e

a = b if (  # fmt: skip
    c
) + 1 else d

a = b if [  # fmt: skip
    c
].attr else d

a = b if (  # fmt: skip
    c
) is not None and e else d

a = b if c else (  # fmt: skip
    d
) + 1


def f():
    return b if (  # fmt: skip
        c
    ) + 1 else d
