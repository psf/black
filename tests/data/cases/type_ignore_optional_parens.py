x = (
    f(a)  # type: ignore
    .attr  # type: ignore
)

x = (
    f(a)  # type: ignore[arg-type]
    .attr()  # type: ignore[attr-defined]
)

x = (
    a[0]  # type: ignore
    .b  # type: ignore
)

x = (
    (a)  # type: ignore
    + b  # type: ignore
)

x = (
    (a)  # type: ignore
    and b  # type: ignore
)

x = (
    (a)  # type: ignore
    == b  # type: ignore
)

x = (
    [a]  # type: ignore
    + b  # type: ignore
)

x += (
    f(a)  # type: ignore
    .b  # type: ignore
    == g(c)
)

for x in (
    f(a)  # type: ignore
    .b  # type: ignore
):
    pass

x = (
    f(a)  # type: ignore
    .b()  # type: ignore
    == g(c)
)

x = (
    f(a)  # type: ignore
    .b()  # type: ignore
    == g(c)(d)
)

x = (
    f(a)  # type: ignore
    .b()  # type: ignore
    + (g or h)(c)
)

x = (
    g(c)
    + f(a)  # type: ignore
    .b()  # type: ignore
    + g(c)[d](e)
)

# Comments in separate brackets don't need the parentheses
x = f(  # type: ignore[attr-defined]
    a,
).b(  # type: ignore[no-untyped-call]
    c,
)

x = f(
    a  # type: ignore[arg-type]
) + g(  # type: ignore[no-untyped-call]
    b
)

x = f(  # type: ignore[attr-defined]
)(  # type: ignore[no-untyped-call]
    a
)(
    b
)

for x[
    0
] in (
    self.values  # type: ignore[attr-defined]
):  # type: ignore[assignment]
    pass

# These parentheses around the target are kept
for (
    x
) in (
    f()  # type: ignore
    .b  # type: ignore
):
    pass


async def func():
    return (
        (await a)  # type: ignore
        .b  # type: ignore
    )
