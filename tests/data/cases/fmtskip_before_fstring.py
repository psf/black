# A `# fmt: skip` line followed by an f-string, inside a statement that is
# also skipped. The comment is before the f-string, not inside it, so the
# newline after it must not be kept twice.

print(
    c,  # fmt: skip
    f"x",
)  # fmt: skip

print(
    c,  # fmt: skip
    f"{x}",
    d,
)  # fmt: skip

x = [
    a,  # fmt: skip
    f"{b}",
]  # fmt: skip

x = (
    a +  # fmt: skip
    f"x"
)  # fmt: skip
