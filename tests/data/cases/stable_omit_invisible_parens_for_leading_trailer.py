# flags: --line-length 20

# https://github.com/psf/black/issues/1840
# Stable style is unchanged: a comparison whose left side is a call is
# still wrapped in parentheses.
assert foo == func(loooooooooong_args)
assert func(loooooooooong_args) == foo

# output

# https://github.com/psf/black/issues/1840
# Stable style is unchanged: a comparison whose left side is a call is
# still wrapped in parentheses.
assert foo == func(
    loooooooooong_args
)
assert (
    func(
        loooooooooong_args
    )
    == foo
)
