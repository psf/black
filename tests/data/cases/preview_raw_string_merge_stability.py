# flags: --unstable --line-length=32
def f():
    return self.assertRaisesRegex(ValueError, r"Invalid file object")


class A:
    def f(self):
        x = [
            r"aaaaaaaaaa"
            r"bbbbbbbbbb",
            z,
        ]

# output


def f():
    return (
        self.assertRaisesRegex(
            ValueError,
            r"Invalid file"
            r" object",
        )
    )


class A:
    def f(self):
        x = [
            r"aaaaaaaaaa"
            r"bbbbbbbbbb",
            z,
        ]
