# flags: --preview
x = (
    codeA   # commentA
    .codeB  # commentB
    .codeC  # commentC
)
x = (
    codeA()  # commentA
    .codeB()  # commentB
)
x = (
    codeA.codeB  # commentB
    .codeC
    .codeD  # commentD
)
foo(
    codeA  # commentA
    .codeB  # commentB
)


def func():
    return (
        codeA[0]  # commentA
        .codeB  # commentB
    )


# A lone comment does not merge with another one, so the chain is still joined.
x = (
    codeA  # commentA
    .codeB
)
x = (
    codeA
    .codeB  # commentB
)

# output
x = (
    codeA  # commentA
    .codeB  # commentB
    .codeC  # commentC
)
x = (
    codeA()  # commentA
    .codeB()  # commentB
)
x = (
    codeA.codeB  # commentB
    .codeC.codeD  # commentD
)
foo(
    codeA  # commentA
    .codeB  # commentB
)


def func():
    return (
        codeA[0]  # commentA
        .codeB  # commentB
    )


# A lone comment does not merge with another one, so the chain is still joined.
x = codeA.codeB  # commentA
x = codeA.codeB  # commentB
