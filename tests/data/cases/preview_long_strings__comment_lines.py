# flags: --unstable
call = (
    handler
    # comment
    ("message")
)
call_result = [
    get_handler()
    # comment
    ("message")
]
method = (
    "Hello {}".
    # comment
    format(name)
)
after_percent = (
    ("Hello %s" % name)
    # comment
    .upper()
)
index = (
    ("Hello %s" % name)
    # comment
    [0]
)
product = (
    count *
    # comment
    ("Hello %s" % name)
)
power = (
    ("%s" % name)
    # comment
    ** other
)
# The parentheses can still be removed here
total = (
    prefix
    # comment
    + ("message")
)
value = {
    key:
    # comment
    ("message"),
}

# output
call = (
    handler
    # comment
    ("message")
)
call_result = [
    get_handler()
    # comment
    ("message")
]
method = (
    "Hello {}".
    # comment
    format(name)
)
after_percent = (
    ("Hello %s" % name)
    # comment
    .upper()
)
index = (
    ("Hello %s" % name)
    # comment
    [0]
)
product = (
    count
    # comment
    * ("Hello %s" % name)
)
power = (
    ("%s" % name)
    # comment
    ** other
)
# The parentheses can still be removed here
total = (
    prefix
    # comment
    + "message"
)
value = {
    key:
    # comment
    "message",
}
