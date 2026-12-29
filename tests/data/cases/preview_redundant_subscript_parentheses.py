# flags: --preview
a[(1)]
a[((1))]
a[(1, 2)]
a[(((1, 2)))]
a[(1,)]
a[(((1,)))]
a[()]
a[((()))]
a[(x for x in y)]
a[(((x for x in y)))]
a[((1, 2) + (3, 4))]
a[(yield)]
a[(((yield)))]
a[(yield x)]
a[(((yield x)))]
result = some_very_long_mapping_name[(first_very_long_variable_name + second_very_long_variable_name)]

# Preserve comments
a[
    # comment before paren
    (1)
]
a[(1)  # comment after paren
]

# We should also handle multidimensional cases
a[(1, 2), :]
a[(((1, 2))), :]

# Comments stay with their item if there are several
df.loc[
    (
        (df["status"] == "active")
        & (df["amount"] > 100)
        # & (df["region"] == "EU")
    ),
    ["status", "amount"],
]
values[
    :,
    (
        columns >= start
        # and columns < stop
    )
]
Row = tuple[
    (
        SomeVeryLongTypeName[int]  # number of rows
    ),
    (
        Callable[[int, AnotherLongTypeName], str]  # formats a single row
    )
]
df.loc[
    rows_with_a_long_name_so_that_the_subscript_is_split,
    (  # selected columns
        columns_to_keep_in_the_result
    ),
]

# output
a[1]
a[1]
a[(1, 2)]
a[(1, 2)]
a[(1,)]
a[(1,)]
a[()]
a[()]
a[(x for x in y)]
a[(x for x in y)]
a[(1, 2) + (3, 4)]
a[(yield)]
a[(yield)]
a[(yield x)]
a[(yield x)]
result = some_very_long_mapping_name[
    first_very_long_variable_name + second_very_long_variable_name
]

# Preserve comments
a[
    # comment before paren
    1
]
a[1]  # comment after paren

# We should also handle multidimensional cases
a[(1, 2), :]
a[(1, 2), :]

# Comments stay with their item if there are several
df.loc[
    (
        (df["status"] == "active") & (df["amount"] > 100)
        # & (df["region"] == "EU")
    ),
    ["status", "amount"],
]
values[
    :,
    (
        columns >= start
        # and columns < stop
    ),
]
Row = tuple[
    SomeVeryLongTypeName[int],  # number of rows
    Callable[[int, AnotherLongTypeName], str],  # formats a single row
]
df.loc[
    rows_with_a_long_name_so_that_the_subscript_is_split,
    columns_to_keep_in_the_result,  # selected columns
]
