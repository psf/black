# flags: --pyx
import re
cdef int kind(object command):
    match command:
        case [str() as name, *rest] if rest: return 1
        case {"x": x, **others}:
            return 2
        case int()|None:
            return 3
        case _:
            return 0
def describe(point):
    match point:
        case (0, 0):
            return "origin"
        case (x, 0)|(0, x):
            return f"on an axis at {x}"
    return "elsewhere"
# `match` and `case` are still plain names.
match = re.match(r"\d+", "42")
case = match.group(0) if match else None
# output
import re


cdef int kind(object command):
    match command:
        case [str() as name, *rest] if rest:
            return 1
        case {"x": x, **others}:
            return 2
        case int() | None:
            return 3
        case _:
            return 0


def describe(point):
    match point:
        case (0, 0):
            return "origin"
        case (x, 0) | (0, x):
            return f"on an axis at {x}"
    return "elsewhere"


# `match` and `case` are still plain names.
match = re.match(r"\d+", "42")
case = match.group(0) if match else None
