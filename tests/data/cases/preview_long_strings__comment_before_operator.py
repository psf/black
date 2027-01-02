# flags: --unstable
call(
    "This is a long string that does not fit on one line, so it has to be split into two"  # comment
    + name
)
value = (
    "This is a long string that does not fit on one line, so it has to be split into two"  # comment
    not in values
)
call(
    "This is a long string that does not fit on one line,"
    " so it has to be split into two"  # comment
    == name,
    1,
)
# These strings fit on one line, and the comment stays after them
call(
    "This is a string that is split into two parts"
    " that fit on one line"  # comment
    + another_function_call()
)
# A comment between the strings still prevents merging them
call(
    "This is a string that is split"  # first
    " into two parts"  # second
    + name
)
# So does a comment before a `%`
call(
    "This is a long string that does not fit on one line,"
    " so it has to be split into two: %s"  # comment
    % name,
    1,
)

# output
call(
    "This is a long string that does not fit on one line, so it has to be split"
    " into two"  # comment
    + name
)
value = (
    "This is a long string that does not fit on one line, so it has to be split"
    " into two"  # comment
    not in values
)
call(
    "This is a long string that does not fit on one line,"
    " so it has to be split into two"  # comment
    == name,
    1,
)
# These strings fit on one line, and the comment stays after them
call(
    "This is a string that is split into two parts that fit on one line"  # comment
    + another_function_call()
)
# A comment between the strings still prevents merging them
call(
    "This is a string that is split"  # first
    " into two parts" + name  # second
)
# So does a comment before a `%`
call(
    "This is a long string that does not fit on one line,"
    " so it has to be split into two: %s" % name,  # comment
    1,
)
