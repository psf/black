(some_long_attribute_name  # a comment that does not fit on the same line as the function call
) = call(value)

(some_long_attribute_name  # a comment that does not fit on the same line as the function call
) += -(value)

(some_long_attribute_name  # a comment that does not fit on the same line as the function call
) = other + call(value)

(some.attribute  # a comment that does not fit on the same line, whatever is done
) = call(value)  # another comment

(some_long_attribute_name  # short comment
) = call(value)

(some_long_attribute_name  # short comment
) = call(value,)

# output

some_long_attribute_name = call(
    value
)  # a comment that does not fit on the same line as the function call

some_long_attribute_name += -(
    value
)  # a comment that does not fit on the same line as the function call

some_long_attribute_name = other + call(
    value
)  # a comment that does not fit on the same line as the function call

some.attribute = (  # a comment that does not fit on the same line, whatever is done
    call(value)
)  # another comment

some_long_attribute_name = call(value)  # short comment

some_long_attribute_name = call(  # short comment
    value,
)
