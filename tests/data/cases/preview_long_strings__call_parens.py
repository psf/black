# flags: --unstable
"a"("b")
b"a"("b")
r"a"("b")
"a"(b"b")
f"{a}"("b")
f"{a}"(f"{b}")
f"{a}"(("b"))
f"{a}"("b" "c")
1("a")
1.0("a")
1j(f"{a}")
1j(("a"))
1j("a" "b")
...("a")
...(("a"))
("a")("b")
(1j)("a")
foo("a")
foo(("a"))
foo(x=("a"))
x = (
    f"{a}"
    # comment
    ("b")
)
x = (
    1j
    # comment
    ("b")
)
x = (
    ...
    # comment
    ("b")
)
x = (
    handler
    # comment
    ("message")
)

# output
"a"("b")
b"a"("b")
r"a"("b")
"a"(b"b")
f"{a}"("b")
f"{a}"(f"{b}")
f"{a}"("b")
f"{a}"("bc")
1("a")
1.0("a")
1j(f"{a}")
1j("a")
1j("ab")
...("a")
...("a")
("a")("b")
(1j)("a")
foo("a")
foo("a")
foo(x="a")
x = (
    f"{a}"
    # comment
    ("b")
)
x = (
    1j
    # comment
    ("b")
)
x = (
    ...
    # comment
    ("b")
)
x = (
    handler
    # comment
    ("message")
)
