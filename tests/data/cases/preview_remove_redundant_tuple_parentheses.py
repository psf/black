# flags: --preview
# Remove redundant parentheses around tuples in unpacking assignments and
# return statements.

# Issue examples: the whole statement fits on one line.
a, b, c = 1, 2, 3
a, b, c = 1, 2, 3


def f():
    return d, e, f


def g():
    return 1, 2, 3


# Too long overall but the left-hand side fits: only the right-hand side
# is parenthesized.
a, b, c = (
    some_really_really_really_long_variable_name_1,
    some_really_really_really_long_variable_name_2,
)

# Left-hand side too long but the right-hand side fits: the left-hand side
# is exploded, the right-hand side stays on one line.
(
    some_really_really_really_long_variable_name_1,
    some_really_really_really_long_variable_name_2,
) = (1, 2)

# Both sides too long: both are exploded.
(
    some_really_really_really_long_variable_name_1,
    some_really_really_really_long_variable_name_2,
) = (
    some_really_really_really_long_variable_name_3,
    some_really_really_really_long_variable_name_4,
)

# A function call on the right-hand side is wrapped instead of exploding
# the left-hand side.
first_item, second_item = (
    some_looooooooong_module.some_looooooooooooooong_function_name(
        first_argument, second_argument, third_argument
    )
)

# The parentheses stay when the target is a single name, ...
x = (1, 2, 3)
# ... when the right-hand side has more than one top-level element, ...
a, b = (1, 2), 3
# ... when returning more than one top-level element, ...


def h():
    return (1, 2), 3


# ... for a one-tuple, ...


def i():
    return (x,)


# ... and when the tuple contains a walrus.
a, b = (x := 1, 2)

# Starred elements, lambdas, conditionals and nested tuples lose their
# redundant parentheses too.
a, b = *c, d
a, b = lambda x: x, 1
a, b = x if y else z, w
a, b = (1, 2), 3
a, b = 1, 2

# Chained unpacking assignment.
a, b = c, d = 1, 2

# A comment inside the parentheses keeps them.
a, b = (
    1,  # comment
    2,
)

# A trailing comment does not keep them.
a, b = 1, 2  # trailing comment


# A long returned tuple is split with its parentheses.
def j():
    return (
        some_really_really_really_long_variable_name_1,
        some_really_really_really_long_variable_name_2,
    )


# output
# Remove redundant parentheses around tuples in unpacking assignments and
# return statements.

# Issue examples: the whole statement fits on one line.
a, b, c = 1, 2, 3
a, b, c = 1, 2, 3


def f():
    return d, e, f


def g():
    return 1, 2, 3


# Too long overall but the left-hand side fits: only the right-hand side
# is parenthesized.
a, b, c = (
    some_really_really_really_long_variable_name_1,
    some_really_really_really_long_variable_name_2,
)

# Left-hand side too long but the right-hand side fits: the left-hand side
# is exploded, the right-hand side stays on one line.
(
    some_really_really_really_long_variable_name_1,
    some_really_really_really_long_variable_name_2,
) = (1, 2)

# Both sides too long: both are exploded.
(
    some_really_really_really_long_variable_name_1,
    some_really_really_really_long_variable_name_2,
) = (
    some_really_really_really_long_variable_name_3,
    some_really_really_really_long_variable_name_4,
)

# A function call on the right-hand side is wrapped instead of exploding
# the left-hand side.
first_item, second_item = (
    some_looooooooong_module.some_looooooooooooooong_function_name(
        first_argument, second_argument, third_argument
    )
)

# The parentheses stay when the target is a single name, ...
x = (1, 2, 3)
# ... when the right-hand side has more than one top-level element, ...
a, b = (1, 2), 3
# ... when returning more than one top-level element, ...


def h():
    return (1, 2), 3


# ... for a one-tuple, ...


def i():
    return (x,)


# ... and when the tuple contains a walrus.
a, b = (x := 1, 2)

# Starred elements, lambdas, conditionals and nested tuples lose their
# redundant parentheses too.
a, b = *c, d
a, b = lambda x: x, 1
a, b = x if y else z, w
a, b = (1, 2), 3
a, b = 1, 2

# Chained unpacking assignment.
a, b = c, d = 1, 2

# A comment inside the parentheses keeps them.
a, b = (
    1,  # comment
    2,
)

# A trailing comment does not keep them.
a, b = 1, 2  # trailing comment


# A long returned tuple is split with its parentheses.
def j():
    return (
        some_really_really_really_long_variable_name_1,
        some_really_really_really_long_variable_name_2,
    )
