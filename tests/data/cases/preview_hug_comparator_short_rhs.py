# flags: --preview --line-length=80

# A comparison in a comprehension whose collection RHS still fits on one line.
x = [
    long_var_name in [
        "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
    ]
    for long_var_name in y
]

# output

# A comparison in a comprehension whose collection RHS still fits on one line.
x = [
    long_var_name in [
        "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
    ]
    for long_var_name in y
]
