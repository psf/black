# flags: --unstable
message = (
    (
        # Use the short form
        prefix
    )
    + "This is a fairly long message that takes up nearly all of the line so there is no"
    + "and this one mentions the user and also the thing that %s" % {"name": user_name}
)

some_dict = {
    (
        # Use the short form
        prefix
    )
    + "This is a fairly long key that takes up nearly all of the line so there is no space"
    + (
        # Use the long form
        suffix
    )
    + get_name(user): value,
}

# output

message = (
    (
        # Use the short form
        prefix
    ) + (
        "This is a fairly long message that takes up nearly all of the line so there"
        " is no"
    ) + "and this one mentions the user and also the thing that %s" % {
        "name": user_name
    }
)

some_dict = {
    (
        # Use the short form
        prefix
    ) + (
        "This is a fairly long key that takes up nearly all of the line so there is no"
        " space"
    )
    + (
        # Use the long form
        suffix
    )
    + get_name(user): value,
}
