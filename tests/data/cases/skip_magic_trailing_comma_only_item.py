# flags: --skip-magic-trailing-comma
items = [
    # comment
    (first | second),
]
items = {
    # comment
    (first | second),
}
items = [
    # comment
    ("first" "second"),
]
items = [
    # comment
    (first | second),  # trailing comment
]
items = [(first | second),]
# These keep their parentheses
items = [
    # comment
    (first, second),
]
items = [
    # comment
    (first | second), third,
]
# The comma stays if a comment comes after it
items = [
    (first | second),
    # comment
]
items = [
    first | second,
    # comment
]
# The comment before the comma is kept
items = [
    (first | second)
    # comment
    ,
]
items = {
    (first | second)  # comment
    ,
}
items = [
    # before
    (first | second)
    # comment
    ,  # trailing comment
]

# output
items = [
    # comment
    first
    | second
]
items = {
    # comment
    first
    | second
}
items = [
    # comment
    "first"
    "second"
]
items = [
    # comment
    first
    | second  # trailing comment
]
items = [first | second]
# These keep their parentheses
items = [
    # comment
    (first, second)
]
items = [
    # comment
    (first | second),
    third,
]
# The comma stays if a comment comes after it
items = [
    (first | second),
    # comment
]
items = [
    first | second,
    # comment
]
# The comment before the comma is kept
items = [
    first
    | second
    # comment
]
items = {first | second}  # comment
items = [
    # before
    first
    | second
    # comment
    # trailing comment
]
