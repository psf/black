# flags: --line-ranges=4-4 --line-ranges=15-15 --line-ranges=22-22 --line-ranges=30-30
# NOTE: If you need to modify this file, pay special attention to the --line-ranges=
# flag above as it's formatting specifically these lines.
import  os


# comment
class A:
    pass


@overload
def f(a: int) -> int: ...
@overload
def f(a:  str) -> str: ...
def f(a):
    return a


if a:

    def g(  ):
        return 1

else:
    pass

try:

    class  B:
        x = 1

except E:
    pass

# output
# flags: --line-ranges=4-4 --line-ranges=15-15 --line-ranges=22-22 --line-ranges=30-30
# NOTE: If you need to modify this file, pay special attention to the --line-ranges=
# flag above as it's formatting specifically these lines.
import os


# comment
class A:
    pass


@overload
def f(a: int) -> int: ...
@overload
def f(a: str) -> str: ...
def f(a):
    return a


if a:

    def g():
        return 1

else:
    pass

try:

    class B:
        x = 1

except E:
    pass
