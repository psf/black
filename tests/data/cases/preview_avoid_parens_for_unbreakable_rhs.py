# flags: --preview

# A long f-string return just over the line length should not be wrapped in
# parentheses, even though it would fit on the indented line (#1257).
def f(x) -> str:
    return f'{x}/b/c/d/d/d/dadfjsadjsaidoaisjdsfjaofjdfijaidfjaodfjaoifjodjafojdoajaaaaa'


def g(x) -> str:
    return f'{x}/b/c/d/d/d/dadfjsadjsaidoaisjdsfjaofjdfijaidfjaodfjaoifjodjafojdoajaaaaaaaa'


# A long plain string return just over the line length should not be wrapped
# either.
def h() -> str:
    return "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"


# An annotated assignment whose string fits on the indented line should not be
# wrapped either.
class A:
    attr: str = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"


# A splittable right-hand side should still be wrapped and split.
def i() -> str:
    return "short" + "short" + "short" + "short" + "short" + "short" + "short" + "short" + "short"


# output

# A long f-string return just over the line length should not be wrapped in
# parentheses, even though it would fit on the indented line (#1257).
def f(x) -> str:
    return f"{x}/b/c/d/d/d/dadfjsadjsaidoaisjdsfjaofjdfijaidfjaodfjaoifjodjafojdoajaaaaa"


def g(x) -> str:
    return f"{x}/b/c/d/d/d/dadfjsadjsaidoaisjdsfjaofjdfijaidfjaodfjaoifjodjafojdoajaaaaaaaa"


# A long plain string return just over the line length should not be wrapped
# either.
def h() -> str:
    return "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"


# An annotated assignment whose string fits on the indented line should not be
# wrapped either.
class A:
    attr: str = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"


# A splittable right-hand side should still be wrapped and split.
def i() -> str:
    return (
        "short"
        + "short"
        + "short"
        + "short"
        + "short"
        + "short"
        + "short"
        + "short"
        + "short"
    )
