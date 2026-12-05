# `# fmt: skip` on the closing parenthesis line of a multi-line `from` import that
# is followed by another statement. The whole import is left alone.

h  =  1  # fmt: skip
i  =  2


def foo():
    j  =  3

# output
# `# fmt: skip` on the closing parenthesis line of a multi-line `from` import that
# is followed by another statement. The whole import is left alone.

h  =  1  # fmt: skip
i = 2


def foo():
    j = 3
