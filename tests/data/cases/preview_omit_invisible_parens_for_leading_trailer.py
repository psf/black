# flags: --preview --line-length 20

# https://github.com/psf/black/issues/1840
# Similarly structured code should break the same way: a comparison whose
# left side is a call splits on the call's brackets instead of wrapping
# the whole expression in parentheses.
assert foo == func(loooooooooong_args)
assert func(loooooooooong_args) == foo

# A method call on the left of a comparison splits the same way.
assert obj.method(loooooooooong_args) == foo

# A subscript on the left of a comparison splits on its brackets.
assert some_dict[looooooong_key] == foo

# When the remainder after the call is too long, the parens are kept.
assert func(loooooooooong_args) == some_other_loooooong_name

# An assignment whose value is a comparison splits the same way.
x = func(loooooooooong_args) == foo

# output

# https://github.com/psf/black/issues/1840
# Similarly structured code should break the same way: a comparison whose
# left side is a call splits on the call's brackets instead of wrapping
# the whole expression in parentheses.
assert foo == func(
    loooooooooong_args
)
assert func(
    loooooooooong_args
) == foo

# A method call on the left of a comparison splits the same way.
assert obj.method(
    loooooooooong_args
) == foo

# A subscript on the left of a comparison splits on its brackets.
assert some_dict[
    looooooong_key
] == foo

# When the remainder after the call is too long, the parens are kept.
assert (
    func(
        loooooooooong_args
    )
    == some_other_loooooong_name
)

# An assignment whose value is a comparison splits the same way.
x = func(
    loooooooooong_args
) == foo
