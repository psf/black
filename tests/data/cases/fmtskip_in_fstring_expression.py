# flags: --minimum-version=3.12
# Regression test for https://github.com/psf/black/issues/5708
# Using `# fmt: skip` inside a multiline f-string replacement field should not
# drop the newline after the comment.

x = f"{
    a+b  # fmt: skip
}"

x = f"{
    # fmt: skip
    a+b
}"

x = f"""{
    a  # fmt: skip
} and {
    b  # fmt: skip
}"""

x = f"{
    a+b  # fmt: skip
    + c
}"

x = f"{
    a+b  # fmt: skip

    + c
}"

x = f"hello {
    a+b  # fmt: skip
} world"

x = f"""{
    (
        foo +
        bar
    )  # fmt: skip
}"""

x = f"{
    a+b  # fmt: skip
:10}"

x = f"{a+b  # fmt: skip
}"

x = f"{
    a +
    b+c  # fmt: skip
}"

x = f"{
    [
        1+2,  # fmt: skip
        3+4,
    ]
}"

x = f"{
    a+b  # fmt: skip

}"

x = f"{
    a+b  # fmt: skip
    # comment 1
    # comment 2
}"

x = f"{
    a+b  # fmt: skip
    =}"

x = f"{
    a+b =  # fmt: skip
}"

x = f"{
    a+b
    # fmt: skip
}"

x = f"{
    a+b
    # fmt: skip
    =}"

x = f"{
    a+b =
    # fmt: skip
}"

x = f"{
    a+b  # fmt: skip
    !r:>10}"

x = f"{val:{
    w+1  # fmt: skip
}}"

x = f"{f'{
    a+b  # fmt: skip
}'}"

x = f"{
    a+b  # fmt: skip
    + c+d  # fmt: skip
}"

x = f"{
    a+b#fmt:skip
}"

x = f"{
    a+b  # fmt: skip
}"  # fmt: skip

x = f"{
    a+b
    # fmt: skip
    =}"  # fmt: skip

x = [
    1,
    2,
    f"{
        a+b  # fmt: skip
    }",
    3,
]

# fmt: off
x = f"{
    a+b  # fmt: skip
}"
# fmt: on


def foo():
    return f"{
        a+b  # fmt: skip
    }"
