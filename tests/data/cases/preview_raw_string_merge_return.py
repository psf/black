# flags: --unstable --line-length=32

def f():
    return self.assertRaisesRegex(ValueError, r"Invalid file object")

# output

def f():
    return (
        self.assertRaisesRegex(
            ValueError,
            r"Invalid file"
            r" object",
        )
    )
