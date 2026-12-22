# flags: --unstable --line-length=20
def f(n):
    return ("%.3f" % n).rstrip("0").rstrip(".")


x = ("%s" % n).strip().upper()
foo(("%d" % n).zfill(3).strip())

# output

def f(n):
    return (
        ("%.3f" % n)
        .rstrip("0")
        .rstrip(".")
    )


x = (
    ("%s" % n)
    .strip()
    .upper()
)
foo(
    ("%d" % n)
    .zfill(3)
    .strip()
)
