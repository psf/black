# flags: --preview

# Implicitly concatenated strings are merged into a single literal when the
# merged line fits within the line length (#1327, #2183).

some_variable = (
    "this string needn't be split "
    "because it's too short"
)

var1 = (
    "test test test test test test test"
    "test test test test test test test"
)

# The unmerged line is 91 characters; merging saves the quotes and space
# between the literals and brings it within the limit.
fits_only_after_merge = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"

# Merging would still exceed the line length, so the concatenation is kept
# split as before.
too_long = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"

fstring = "hello " f"{name}!"

bytes_concat = b"hello " b"world"

print("hello " "world")

# A comment between the literals prevents merging.
with_comment = (
    "a"  # keep
    "b"
)

# Triple-quoted strings are never merged.
triple = """a""" "b"

# `split_implicit_string_concatenations_at_newlines` takes precedence inside
# visible brackets: literals ending in a newline stay on their own line.
tuple_newline = ("aaaaaaaaaa\n" "bbbbbbbbbb",)

# output

# Implicitly concatenated strings are merged into a single literal when the
# merged line fits within the line length (#1327, #2183).

some_variable = "this string needn't be split because it's too short"

var1 = "test test test test test test testtest test test test test test test"

# The unmerged line is 91 characters; merging saves the quotes and space
# between the literals and brings it within the limit.
fits_only_after_merge = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaabbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"

# Merging would still exceed the line length, so the concatenation is kept
# split as before.
too_long = (
    "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
)

fstring = f"hello {name}!"

bytes_concat = b"hello world"

print("hello world")

# A comment between the literals prevents merging.
with_comment = (
    "a"  # keep
    "b"
)

# Triple-quoted strings are never merged.
triple = """a""" "b"

# `split_implicit_string_concatenations_at_newlines` takes precedence inside
# visible brackets: literals ending in a newline stay on their own line.
tuple_newline = (
    "aaaaaaaaaa\n"
    "bbbbbbbbbb",
)
