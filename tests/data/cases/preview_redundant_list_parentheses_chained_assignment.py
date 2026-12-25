# flags: --preview
# Redundant parentheses around a list with a trailer, in a chained assignment whose
# first line is too long because of a type: ignore comment.
items = cache = (  # type: ignore[assignment]  # the stub declares a tuple, but this is a list
    [first_element_name, second_element_name, third_element_name, fourth_element_name, fifth]
).copy()

items = cache = (  # type: ignore[assignment]  # the stub declares a tuple, but this is a list
    [first_element_name, second_element_name, third_element_name, fourth_element_name, fifth]
)[0]

# output
# Redundant parentheses around a list with a trailer, in a chained assignment whose
# first line is too long because of a type: ignore comment.
items = cache = (
    [  # type: ignore[assignment]  # the stub declares a tuple, but this is a list
        first_element_name,
        second_element_name,
        third_element_name,
        fourth_element_name,
        fifth,
    ]
).copy()

items = cache = (
    [  # type: ignore[assignment]  # the stub declares a tuple, but this is a list
        first_element_name,
        second_element_name,
        third_element_name,
        fourth_element_name,
        fifth,
    ]
)[0]
