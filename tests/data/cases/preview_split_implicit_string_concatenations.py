# flags: --preview

# splits: after literals ending in a newline, before literals starting with one
ValueError("Invalid input:\n" f" * x={x}\n" f" * y={y}\n" f" * z={z}")
f("x" "\ny", "z")
f("a\n" "\nb")  # comment
f(lambda a, b: "x\n" "y")

# mixed: breaks only at newline boundaries
g("intro:\n" f"{a}" f" mid" f"\n{b}")

# no split: no newline at a boundary
f("Data: " f"{foo: <4} | " f"{bar:8d} | " f"{qux: >16}")
f(r"raw\n" r"\ntail")
f("path\\n" "\\ntail")

# no split: single string, no concatenation
ValueError(f"Invalid input:\n * x={x}\n * y={y}\n * z={z}")
f("aaabbb")  # comment
f("aaabbb", "ccc")
f(g("aabb"))

# no split: concatenation treated as a single atom
x = "a\n" "b"
d = {"key": "x" "\ny"}
msg = (
    "Instructions:\n"
    " 1) ..."
)

# long concatenation without newlines: right-hand split, literals stay joined
f("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb" "cccccccccccccccccccccccccccccccccccccccc")

# long assignment RHS: parens kept, literals split
msg = ("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\n" "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\n" "cccc")

# already split: stable
ValueError(
    "Invalid input:\n"
    f" * x={x}\n"
    f" * y={y}\n"
    f" * z={z}"
)
f(
    "x\n"
    "y",
    "z"
)
f(
    "aaabbb",
)

# nested brackets cascade
outer(g("a\n" "b"), "c" "\nd")

# no split, triple-quoted strings are ignored
f("""a\n""" """\nb""")
f(r"""a\n""" r"""\nb""")
f("""a
""" """
b""")
f(r"""a
""" R"""
b""")
f(f'''{a}\n''' r'''\nb''')
f("""a\
""" "b")
i("""abc
""" "tail")

# output

# splits: after literals ending in a newline, before literals starting with one
ValueError(
    "Invalid input:\n"
    f" * x={x}\n"
    f" * y={y}\n"
    f" * z={z}"
)
f(
    "x"
    "\ny",
    "z"
)
f(
    "a\n"
    "\nb"
)  # comment
f(
    lambda a, b: "x\n"
    "y"
)

# mixed: breaks only at newline boundaries
g(
    "intro:\n"
    f"{a}" f" mid"
    f"\n{b}"
)

# no split: no newline at a boundary
f("Data: " f"{foo: <4} | " f"{bar:8d} | " f"{qux: >16}")
f(r"raw\n" r"\ntail")
f("path\\n" "\\ntail")

# no split: single string, no concatenation
ValueError(f"Invalid input:\n * x={x}\n * y={y}\n * z={z}")
f("aaabbb")  # comment
f("aaabbb", "ccc")
f(g("aabb"))

# no split: concatenation treated as a single atom
x = "a\n" "b"
d = {"key": "x" "\ny"}
msg = "Instructions:\n" " 1) ..."

# long concatenation without newlines: right-hand split, literals stay joined
f(
    "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
    "cccccccccccccccccccccccccccccccccccccccc"
)

# long assignment RHS: parens kept, literals split
msg = (
    "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\n"
    "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\n"
    "cccc"
)

# already split: stable
ValueError(
    "Invalid input:\n"
    f" * x={x}\n"
    f" * y={y}\n"
    f" * z={z}"
)
f(
    "x\n"
    "y",
    "z"
)
f(
    "aaabbb",
)

# nested brackets cascade
outer(
    g(
        "a\n"
        "b"
    ),
    "c"
    "\nd"
)

# no split, triple-quoted strings are ignored
f("""a\n""" """\nb""")
f(r"""a\n""" r"""\nb""")
f(
    """a
"""
    """
b"""
)
f(
    r"""a
"""
    R"""
b"""
)
f(f"""{a}\n""" r"""\nb""")
f("""a\
""" "b")
i("""abc
""" "tail")
