x = (
    f(a)  # comment
)  # type: int

x = (
    a["key"]  # comment
)  # type: int

x = (
    [1, 2]  # comment
)  # type: List[int]

x = (
    a + f(b)  # comment
)  # type: int

x = (
    f(a)  # type: ignore[arg-type]
)  # type: int

some_long_target_name = (
    some_function_name(argument_number_one, argument_number_two, argument_number_three)  # comment
)  # type: int

for x in (
    f(a)  # comment
):  # type: int
    pass

with (
    f(a)  # comment
) as x:  # type: int
    pass

# These parentheses are still removed
x = (
    f(a)
)  # type: int

x = (
    f(a)  # comment
)  # another comment

# output

x = (
    f(a)  # comment
)  # type: int

x = (
    a["key"]  # comment
)  # type: int

x = (
    [1, 2]  # comment
)  # type: List[int]

x = (
    a + f(b)  # comment
)  # type: int

x = (
    f(a)  # type: ignore[arg-type]
)  # type: int

some_long_target_name = (
    some_function_name(
        argument_number_one, argument_number_two, argument_number_three
    )  # comment
)  # type: int

for x in (
    f(a)  # comment
):  # type: int
    pass

with (
    f(a)  # comment
) as x:  # type: int
    pass

# These parentheses are still removed
x = f(a)  # type: int

x = f(a)  # comment  # another comment
