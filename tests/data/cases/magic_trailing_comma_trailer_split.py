a = [1,][2]()
b = [1,][2](3)
c = foo(1,)[2](3)
d = foo(1,)[2][3]
e = foo(1, [2,])(3)
some_func_result = some_func(
    "Some arg with a comma",
)[0][0]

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
some_func_result = some_func(
    "Some arg with a comma",
)[0][0]
