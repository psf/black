# flags: --preview
def asdf():
    for item in items:
        yield item, "this is a really long string describing item. you'd expect black to put parentheses around the tuple."


# output
def asdf():
    for item in items:
        yield (
            item,
            "this is a really long string describing item. you'd expect black to put parentheses around the tuple.",
        )
