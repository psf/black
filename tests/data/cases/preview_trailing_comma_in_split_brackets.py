# flags: --preview


# A single argument split onto its own line gains a trailing comma.
some_function_name(argument1_is_a_very_long_argument_name_that_goes_on_and_on_and_on_and_on)

# Keyword arguments too.
some_function_name(argument1_is_a_very_long_argument_name_that_goes_on_and_on_and_on_and_on=1)

# A nested comma does not count as a top-level comma.
some_function_name(other_function(argument1_is_a_very_long_argument_name_that_goes_on_and_on, argument2))

# No trailing comma after a bare generator expression (syntax error).
some_function_name(argument1_is_a_very_long_argument_name_that_goes_on_and_on_and_on_and_on for x in y)

# Lists, dicts and sets behave the same way.
some_variable = [argument1_is_a_very_long_argument_name_that_goes_on_and_on_and_on_and_on]

some_variable = {"key_is_a_very_long_argument_name_that_goes_on_and_on_and_on_and_on": value_here}

some_variable = {argument1_is_a_very_long_argument_name_that_goes_on_and_on_and_on_and_on}

# Subscripts never gain a comma (it would make a tuple index).
x = some_dict[argument1_is_a_very_long_argument_name_that_goes_on_and_on_and_on_and_on]

# Grouping parentheses never gain a comma (it would make a tuple).
x = (argument1_is_a_very_long_argument_name_that_goes_on_and_on_and_on_and_on + 1)


# output


# A single argument split onto its own line gains a trailing comma.
some_function_name(
    argument1_is_a_very_long_argument_name_that_goes_on_and_on_and_on_and_on,
)

# Keyword arguments too.
some_function_name(
    argument1_is_a_very_long_argument_name_that_goes_on_and_on_and_on_and_on=1,
)

# A nested comma does not count as a top-level comma.
some_function_name(
    other_function(
        argument1_is_a_very_long_argument_name_that_goes_on_and_on, argument2
    ),
)

# No trailing comma after a bare generator expression (syntax error).
some_function_name(
    argument1_is_a_very_long_argument_name_that_goes_on_and_on_and_on_and_on for x in y
)

# Lists, dicts and sets behave the same way.
some_variable = [
    argument1_is_a_very_long_argument_name_that_goes_on_and_on_and_on_and_on,
]

some_variable = {
    "key_is_a_very_long_argument_name_that_goes_on_and_on_and_on_and_on": value_here,
}

some_variable = {
    argument1_is_a_very_long_argument_name_that_goes_on_and_on_and_on_and_on,
}

# Subscripts never gain a comma (it would make a tuple index).
x = some_dict[argument1_is_a_very_long_argument_name_that_goes_on_and_on_and_on_and_on]

# Grouping parentheses never gain a comma (it would make a tuple).
x = argument1_is_a_very_long_argument_name_that_goes_on_and_on_and_on_and_on + 1
