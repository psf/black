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
