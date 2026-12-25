# flags: --preview --line-length=30
# A comment right after the opening paren does not make the operand multiline:
# Black can move it out of the parens, so the next pass would remove them.
with (a, ((  # comment
    value) is not (a if c else b)) as f):
    pass

with (a, ((  # comment
    value) == (a if c else b)) as f):
    pass

assert (  # comment
    value
) is not other

assert (
    # comment
    value
) is not other

# A comment on its own line before the closing paren does.
if value == (  # comment
    other
    # comment
):
    pass

assert (value  # comment
) == (other
# comment
)

assert (
    value  # comment
    # comment
) is not other

# output
# A comment right after the opening paren does not make the operand multiline:
# Black can move it out of the parens, so the next pass would remove them.
with (
    a,
    value is not (  # comment
        a if c else b
    ) as f,
):
    pass

with (
    a,
    value == (  # comment
        a if c else b
    ) as f,
):
    pass

assert (  # comment
    value
) is not other

assert (
    # comment
    value
) is not other

# A comment on its own line before the closing paren does.
if value == (  # comment
    other
    # comment
):
    pass

assert value == (  # comment
    other
    # comment
)

assert (
    value  # comment
    # comment
) is not other
