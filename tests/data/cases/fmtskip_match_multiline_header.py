# flags: --minimum-version=3.10
x=1
match a, \
    b:  # fmt: skip
    case 1:
        y=2


def f(a, b):
    match a  +  \
        b:  # fmt: skip
        case _:
            return  1


def g(a, b):
    # fmt: off
    # comment
    # fmt: on
    match a, \
        b:  # fmt: skip
        case 1:
            x=1

# output

x = 1
match a, \
    b:  # fmt: skip
    case 1:
        y = 2


def f(a, b):
    match a  +  \
        b:  # fmt: skip
        case _:
            return 1


def g(a, b):
    # fmt: off
    # comment
    # fmt: on
    match a, \
        b:  # fmt: skip
        case 1:
            x = 1
