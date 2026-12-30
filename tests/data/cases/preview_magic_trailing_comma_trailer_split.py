# flags: --preview
a = [1,][2]()
b = [1,][2](3)
c = foo(1,)[2](3)
d = foo(1,)[2][3]
e = foo(1, [2,])(3)
f = foo(1,)[2]  # comment
g = foo(
    1,
    2,
)[0]  # comment
h = [1,][2](3)  # comment
i = [
    # comment
    1,
    2
] + [
    3  # comment
]
if [
    # comment
    1,
    2
] + [
    3  # comment
]:
    pass
with (
    [
        # comment
        1,
        2
    ] + [3]  # comment
) as j:
    pass
k = foo(
    1,
    2,
)[
    0  # comment
](3)
with (
    [
        # comment
        1,
        2
    ] + [3]  # this comment would make the closing line one column longer than allowed.
) as l:
    pass

# output
a = [
    1,
][2]()
b = [
    1,
][2](3)
c = foo(
    1,
)[2](3)
d = foo(
    1,
)[2][3]
e = foo(
    1,
    [
        2,
    ],
)(3)
f = foo(
    1,
)[2]  # comment
g = foo(
    1,
    2,
)[0]  # comment
h = [
    1,
][2](3)  # comment
i = [
    # comment
    1,
    2,
] + [3]  # comment
if [
    # comment
    1,
    2,
] + [3]:  # comment
    pass

with [
    # comment
    1,
    2,
] + [3] as j:  # comment
    pass

k = foo(
    1,
    2,
)[
    0  # comment
](3)
with [
    # comment
    1,
    2,
] + [
    3
] as l:  # this comment would make the closing line one column longer than allowed.
    pass
