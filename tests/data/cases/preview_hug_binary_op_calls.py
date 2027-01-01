# flags: --preview

# Regression test for https://github.com/psf/black/issues/4092
# Binary operations inside brackets should keep the operator next to its left
# operand when the right operand is a function call that has to break anyway.

f(
    a / f(
        x=x,
    ),
)

Var = c.Struct(
    "name" / WStr,
    "type" / c.Enum(u8, unknown=0, int=1, dword=2, float=3, str=4, array=9),
    "value" / c.Switch(c.this.type, {"unknown": c.Computed(None), "int": i32, "dword": u32, "float": f64, "str": WStr, "array": List(u32)}),
)

# Fits on one line as-is:
f(
    a / f(_76chars____________________________________________________________________),
)

# Fits on one line once broken before the operator, so keep the call unbroken:
f(
    a / f(_77chars_____________________________________________________________________),
)

# Call still exceeds line length after breaking at the operator, so keep `a / f(` together:
f(
    a / f(_79chars_______________________________________________________________________),
)

# Long call name makes `a + func(` exceed line length: break before the operator:
f(
    a + short_name_very_long_long_long_long_long_long_long_long_long_long_long_func(x=x),
)

# Chained operators at the same precedence level and LHS brackets still break at the operator:
f(
    a + b + f(x=x, y=y, z=z, w=w, aaaaaaaaaaa=1, bbbbbbbbbbb=2, ccccccccccc=3, dddddd=4),
)
f(
    g(1, 2) + f(x=x, y=y, z=z, w=w, aaaaaaaaaaa=1, bbbbbbbbbbb=2, ccccccccccc=3, dddddd=4),
)

# output

# Regression test for https://github.com/psf/black/issues/4092
# Binary operations inside brackets should keep the operator next to its left
# operand when the right operand is a function call that has to break anyway.

f(
    a / f(
        x=x,
    ),
)

Var = c.Struct(
    "name" / WStr,
    "type" / c.Enum(u8, unknown=0, int=1, dword=2, float=3, str=4, array=9),
    "value" / c.Switch(
        c.this.type,
        {
            "unknown": c.Computed(None),
            "int": i32,
            "dword": u32,
            "float": f64,
            "str": WStr,
            "array": List(u32),
        },
    ),
)

# Fits on one line as-is:
f(
    a / f(_76chars____________________________________________________________________),
)

# Fits on one line once broken before the operator, so keep the call unbroken:
f(
    a
    / f(_77chars_____________________________________________________________________),
)

# Call still exceeds line length after breaking at the operator, so keep `a / f(` together:
f(
    a / f(
        _79chars_______________________________________________________________________
    ),
)

# Long call name makes `a + func(` exceed line length: break before the operator:
f(
    a
    + short_name_very_long_long_long_long_long_long_long_long_long_long_long_func(x=x),
)

# Chained operators at the same precedence level and LHS brackets still break at the operator:
f(
    a
    + b
    + f(x=x, y=y, z=z, w=w, aaaaaaaaaaa=1, bbbbbbbbbbb=2, ccccccccccc=3, dddddd=4),
)
f(
    g(1, 2)
    + f(x=x, y=y, z=z, w=w, aaaaaaaaaaa=1, bbbbbbbbbbb=2, ccccccccccc=3, dddddd=4),
)
