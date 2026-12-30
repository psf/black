# A standalone comment after `lambda` splits the collection it is in, and so does the
# next one. A trailing comma must not be added in between, where an element goes on.
handlers = register(
    [
        lambda
        # comment 1
        : reload_settings(),
        some_long_condition_name_number_one and some_long_condition_name_number_two or
        # comment 2
        default_condition,
    ],
    name,
)

# output
# A standalone comment after `lambda` splits the collection it is in, and so does the
# next one. A trailing comma must not be added in between, where an element goes on.
handlers = register(
    [lambda
    # comment 1
    : reload_settings(),
    some_long_condition_name_number_one and some_long_condition_name_number_two or
    # comment 2
    default_condition,
    ],
    name,
)
