# flags: --unstable
foo(
    "This is a really long string that does not fit on a single line of code {} {}"  # comment 1
    .format(x, y)
)

foo(
    "This is a really long string that does not fit on a single line of code %s %s"  # comment 2
    % (x, y),
    z,
)

some_list = [
    first,
    "This is a really long string that does not fit on a single line of code %s %s"  # comment 3
    % (x, y),
]

foo(
    "This is a really long string that does not fit on a single line of code at all"  # comment 4
    , z,  # comment 5
)

foo(
    "This is a really long string that certainly does not fit on a single line of code so it is split {}"  # comment 6
    .format(x)
)

some_list = [
    first,
    "This is a really long string that certainly does not fit on a single line of code so it is split"  # comment 7
    , second,
]

# output

foo(
    "This is a really long string that does not fit on a single line of code {} {}"  # comment 1
    .format(x, y)
)

foo(
    "This is a really long string that does not fit on a single line of code %s %s"  # comment 2
    % (x, y),
    z,
)

some_list = [
    first,
    "This is a really long string that does not fit on a single line of code %s %s"  # comment 3
    % (x, y),
]

foo(
    "This is a really long string that does not fit on a single line of code at all",  # comment 4
    z,  # comment 5
)

foo(
    "This is a really long string that certainly does not fit on a single line of code"
    " so it is split {}".format(x)  # comment 6
)

some_list = [
    first,
    (  # comment 7
        "This is a really long string that certainly does not fit on a single line of"
        " code so it is split"
    ),
    second,
]
