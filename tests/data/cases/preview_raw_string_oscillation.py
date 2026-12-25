# flags: --unstable --line-length=32


def f():
    return self.assertRaisesRegex(ValueError, r"Invalid file object")


def g():
    result = self.assertRaisesRegex(rb"Invalid file" rb" object", ValueError)


def h():
    # The merged literal has no split point, so wrapping would not help.
    return self.assertRaisesRegex(ValueError, r"invalid_file" r"_object",)


def i():
    return self.assertRaisesRegex(
        "Invalid file object passed"  # why
        " to",
        r"\d+" r"\w+",
    )


# output


def f():
    return (
        self.assertRaisesRegex(
            ValueError,
            r"Invalid file"
            r" object",
        )
    )


def g():
    result = (
        self.assertRaisesRegex(
            rb"Invalid file"
            rb" object",
            ValueError,
        )
    )


def h():
    # The merged literal has no split point, so wrapping would not help.
    return self.assertRaisesRegex(
        ValueError,
        r"invalid_file_object",
    )


def i():
    return (
        self.assertRaisesRegex(
            "Invalid file"
            " object"
            " passed"  # why
            " to",
            r"\d+\w+",
        )
    )
