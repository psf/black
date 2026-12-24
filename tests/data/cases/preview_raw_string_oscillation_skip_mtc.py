# flags: --unstable --line-length=32 --skip-magic-trailing-comma


def g():
    result = self.assertRaisesRegex(rb"Invalid file" rb" object", ValueError)


# output


def g():
    result = (
        self.assertRaisesRegex(
            rb"Invalid file"
            rb" object",
            ValueError,
        )
    )
