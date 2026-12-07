# flags: --preview --minimum-version=3.12
async def f[T: (str, bytes)](argument_name: list[T], another_long_parameter_name: T) -> list[T]:
    pass


# output


async def f[T: (str, bytes)](
    argument_name: list[T], another_long_parameter_name: T
) -> list[T]:
    pass
