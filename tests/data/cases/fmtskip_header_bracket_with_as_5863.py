# flags: --target-version=py312
# Regression tests for https://github.com/psf/black/issues/5863.
# `# fmt: skip` on an opening bracket in a `with` header that has an `as`
# clause made `_maybe_wrap_cms_in_parens` move the hidden header and the `as`
# clause into new parentheses, producing unparseable output. A header with
# hidden code is now left alone instead of being wrapped.

with (  # fmt: skip
    a
) as b:
    pass

with a as b, (  # fmt: skip
    c
) as d:
    pass

with (  # fmt: skip
    a,
    b,
) as c:
    pass

with (  # fmt: skip
    a
), b as c:
    pass


async def f():
    async with (  # fmt: skip
        a
    ) as b:
        pass
