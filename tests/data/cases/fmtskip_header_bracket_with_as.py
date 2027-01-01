# flags: --minimum-version=3.9
# Regression tests for https://github.com/psf/black/issues/5863.
# `# fmt: skip` on the opening bracket of a `with` header hid the first context
# manager in a STANDALONE_COMMENT, leaving a lone `as` suffix behind.
# `_maybe_wrap_cms_in_parens` then wrapped that fragment, producing unparsable
# code. The skipped header is now left exactly as written.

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
