# flags: --preview
# Regression test for https://github.com/psf/black/issues/3432
class Foo:
    def bar(
        self,
        baz: typing.Callable[
            # Preserve this comment when splitting the annotation.
            [SpecialisationT, SpecialisationT], SpecialisationT
        ] = lambda i, j: j
        - i,  # difference
    ):
        ...


def compare(
    key: Callable[[SomeVeryLongTypeName, AnotherVeryLongTypeName], bool] = lambda a, b: a == b,
    reverse: bool = False,
): ...


def transform(
    key: Callable[[SomeVeryLongTypeName, AnotherVeryLongTypeName], float] = lambda a, b: f(a) - b,
): ...


def long_default(
    key: Callable[[int], int] = lambda x: some_long_value_that_really_cannot_possibly_fit_on_the_same_line_as_the_lambda + x,
): ...


# output
# Regression test for https://github.com/psf/black/issues/3432
class Foo:
    def bar(
        self,
        baz: typing.Callable[
            # Preserve this comment when splitting the annotation.
            [SpecialisationT, SpecialisationT],
            SpecialisationT,
        ] = lambda i, j: j - i,  # difference
    ): ...


def compare(
    key: Callable[
        [SomeVeryLongTypeName, AnotherVeryLongTypeName], bool
    ] = lambda a, b: a == b,
    reverse: bool = False,
): ...


def transform(
    key: Callable[
        [SomeVeryLongTypeName, AnotherVeryLongTypeName], float
    ] = lambda a, b: f(a) - b,
): ...


def long_default(
    key: Callable[
        [int], int
    ] = lambda x: some_long_value_that_really_cannot_possibly_fit_on_the_same_line_as_the_lambda
    + x,
): ...
