# flags: --preview
total = (
    first  # type: ignore[has-type]
    +  # type: ignore[operator]
    # comment
    second
)

if (
    first  # type: ignore[has-type]
    is not  # type: ignore[comparison-overlap]
    # comment
    second
):
    pass

value = (
    first  # type: ignore[has-type]
    if  # type: ignore[truthy-function]
    # comment
    condition
    else second
)

# The operators without a type ignore still move below the comment.
total = (
    first  # type: ignore[has-type]
    +  # type: ignore[operator]
    # comment
    second  # type: ignore[has-type]
    +  # comment
    # comment
    third +
    # comment
    fourth
)

# A single type ignore doesn't keep the operator from moving.
total = (
    first
    +  # type: ignore[operator]
    # comment
    second
)

# output
total = (
    first  # type: ignore[has-type]
    +  # type: ignore[operator]
    # comment
    second
)

if (
    first  # type: ignore[has-type]
    is not  # type: ignore[comparison-overlap]
    # comment
    second
):
    pass

value = (
    first  # type: ignore[has-type]
    if  # type: ignore[truthy-function]
    # comment
    condition
    else second
)

# The operators without a type ignore still move below the comment.
total = (
    first  # type: ignore[has-type]
    +  # type: ignore[operator]
    # comment
    second  # type: ignore[has-type]  # comment
    # comment
    + third
    # comment
    + fourth
)

# A single type ignore doesn't keep the operator from moving.
total = (
    first  # type: ignore[operator]
    # comment
    + second
)
