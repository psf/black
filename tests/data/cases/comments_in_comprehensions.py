# Regression tests for https://github.com/psf/black/issues/4296.

[
    x
    for
    # comment
    x, y in ["AB",]
]

[
    [
        x
        for x
        # comment
        in [
            # comment
            "ABC"
        ]
    ]
]

{
    (
        lambda
        # comment
        x: [
            # comment
        ]
    )
}

async def f():
    return [
        x
        async for
        # comment
        x, y in ["AB",]
    ]

for (a, b), c in [
    # comment
    z,
]:
    pass

# Inline comments on the forced split must not be dropped.
[
    [
        x
        for x
        # comment
        in [  # trailing comment
            # comment
            "ABC"
        ]
    ]
]

[
    [
        x
        for x
        # comment
        in [  # type: ignore[attr-defined]
            # comment
            "ABC"
        ]
    ]
]

# Don't add a trailing comma where a comment splits the loop target.
[
    x
    for (
        # comment
        first_value_with_a_rather_long_descriptive_name, second_value_with_a_rather_long_descriptive_name
        # comment
        , third
    ) in y
]

[
    x
    for [
        # comment
        first_value_with_a_rather_long_descriptive_name, second_value_with_a_rather_long_descriptive_name
        # comment
        ,
    ] in y
]

[
    x
    for target[
        # comment
        first_value_with_a_rather_long_descriptive_name, second_value_with_a_rather_long_descriptive_name
        # comment
        + third
    ] in y
]

[
    x
    for (
        # comment
        first_value_with_a_rather_long_descriptive_name_xxxxxxxxxxx, target[[a for (second_value_with_a_rather_long_descriptive_name_yyyy
        # comment
        ) in c]]
    ) in y
]

# The same goes for other collections split by a comment, here after a lambda.
handlers = register(
    [
        lambda
        # comment
        : reload_settings(),
        some_long_condition_name_number_one and some_long_condition_name_number_two or
        # comment
        default_condition,
    ],
    name,
)

# A trailing comma is fine if the comment is after the last parameter of a lambda.
handlers = register(
    [
        lambda
        # comment
        : first_value_with_a_rather_long_descriptive_name,
        lambda first_parameter_name, second_parameter_name
        # comment
        : second_value_with_a_rather_long_descriptive_name,
    ],
    name,
)

# output

# Regression tests for https://github.com/psf/black/issues/4296.

[
    x
    for
    # comment
    x, y in [
        "AB",
    ]
]

[
    [x for x
    # comment
    in [
    # comment
    "ABC"]]
]

{
    lambda
    # comment
    x: [
        # comment
    ]
}


async def f():
    return [
        x
        async for
        # comment
        x, y in [
            "AB",
        ]
    ]


for (a, b), c in [
    # comment
    z,
]:
    pass

# Inline comments on the forced split must not be dropped.
[
    [x for x
    # comment
    in [  # trailing comment
    # comment
    "ABC"]]
]

[
    [x for x
    # comment
    in [  # type: ignore[attr-defined]
    # comment
    "ABC"]]
]

# Don't add a trailing comma where a comment splits the loop target.
[
    x
    for (
    # comment
    first_value_with_a_rather_long_descriptive_name,
    second_value_with_a_rather_long_descriptive_name
    # comment
    , third) in y
]

[
    x
    for [
    # comment
    first_value_with_a_rather_long_descriptive_name,
    second_value_with_a_rather_long_descriptive_name
    # comment
    ,
    ] in y
]

[
    x
    for target[
    # comment
    first_value_with_a_rather_long_descriptive_name,
    second_value_with_a_rather_long_descriptive_name
    # comment
    + third] in y
]

[
    x
    for (
    # comment
    first_value_with_a_rather_long_descriptive_name_xxxxxxxxxxx,
    target[[a for (second_value_with_a_rather_long_descriptive_name_yyyy
    # comment
    ) in c]]) in y
]

# The same goes for other collections split by a comment, here after a lambda.
handlers = register(
    [lambda
    # comment
    : reload_settings(),
    some_long_condition_name_number_one and some_long_condition_name_number_two or
    # comment
    default_condition,
    ],
    name,
)

# A trailing comma is fine if the comment is after the last parameter of a lambda.
handlers = register(
    [lambda
    # comment
    : first_value_with_a_rather_long_descriptive_name,
    lambda first_parameter_name, second_parameter_name,
    # comment
    : second_value_with_a_rather_long_descriptive_name,
    ],
    name,
)
