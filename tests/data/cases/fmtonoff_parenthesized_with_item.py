# `# fmt: off` before a bracketed expression in the parentheses of a `with` statement.
with (
    # fmt: off
    (open( "a" ))
    # fmt: on
):
    pass

with (
    # fmt: off
    (first_manager, second_manager)
    # fmt: on
):
    pass


async def f():
    async with (
        # fmt: off
        (open( "a" ))
    ):
        pass
