def first_function_name(  # noqa: E501 this comment is too long to fit on one line with the return type
) -> "SomeClass":
    pass


def second_function_name() -> (  # noqa: E501 this comment is too long to fit on one line with the return type
    "SomeClass"
):
    pass


def third_function_name(  # noqa: E501 a comment that does not fit after the return type
) -> "ThisIsTrulyUnreasonablyExtremelyLongClassNameThisIsTrulyUnreasonablyExtremelyLongName":
    pass


class A:
    def method() -> (  # a comment
        "ThisIsTrulyUnreasonablyExtremelyLongClassNameThisIsTrulyUnreasonablyExtremelyLong"
    ):
        pass


# The comment fits on the line of the string
def fourth_function_name() -> (  # a comment
    "SomeClass"
):
    pass


# output


def first_function_name() -> (  # noqa: E501 this comment is too long to fit on one line with the return type
    "SomeClass"
):
    pass


def second_function_name() -> (  # noqa: E501 this comment is too long to fit on one line with the return type
    "SomeClass"
):
    pass


def third_function_name() -> (  # noqa: E501 a comment that does not fit after the return type
    "ThisIsTrulyUnreasonablyExtremelyLongClassNameThisIsTrulyUnreasonablyExtremelyLongName"
):
    pass


class A:
    def method() -> (  # a comment
        "ThisIsTrulyUnreasonablyExtremelyLongClassNameThisIsTrulyUnreasonablyExtremelyLong"
    ):
        pass


# The comment fits on the line of the string
def fourth_function_name() -> "SomeClass":  # a comment
    pass
