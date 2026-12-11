# flags: --unstable --line-length=8
l3 = [
    "I have",
    "trailing comma",
    "so I should be braked",
]
t3 = (
    "I have",
    "trailing comma",
    "so I should be braked",
)
s3 = {
    "I have",
    "trailing comma",
    "so I should be braked",
}
c3 = [
    "I have",  # c
    "trailing comma",  # c
    "so I should be braked",
]
x = ab not in "cowabunga"
if ab not in "cowabunga":
    pass
x = ab in "a longer string literal value here"

# output

l3 = [
    "I have",
    "trailing comma",
    "so I should be braked",
]
t3 = (
    "I have",
    "trailing comma",
    "so I should be braked",
)
s3 = {
    "I have",
    "trailing comma",
    "so I should be braked",
}
c3 = [
    "I have",  # c
    "trailing comma",  # c
    "so I should be braked",
]
x = (
    ab
    not in "cowabunga"
)
if (
    ab
    not in "cowabunga"
):
    pass
x = (
    ab
    in "a longer"
    " string"
    " literal"
    " value"
    " here"
)
