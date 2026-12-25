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