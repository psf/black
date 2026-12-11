# `# fmt: skip` on the opening bracket of a clause header, after a skipped line in
# the body of an earlier clause of the same statement. The whole statement is left
# as is, and no blank line is added before the clause.
if a:
    x = 1  # fmt: skip
elif isinstance(  # fmt: skip
    value, int
):
    pass

try:
    connect()  # fmt: skip
except get_errors(  # fmt: skip
    "network"
):
    pass

if a:
    x = [1,2,3]  # fmt: skip
elif ((  # fmt: skip
    b
)):
    pass

match x:
    case 1:
        y = 1  # fmt: skip
    case Point(  # fmt: skip
        x=0
    ):
        pass

z  =  1

# output
# `# fmt: skip` on the opening bracket of a clause header, after a skipped line in
# the body of an earlier clause of the same statement. The whole statement is left
# as is, and no blank line is added before the clause.
if a:
    x = 1  # fmt: skip
elif isinstance(  # fmt: skip
    value, int
):
    pass

try:
    connect()  # fmt: skip
except get_errors(  # fmt: skip
    "network"
):
    pass

if a:
    x = [1,2,3]  # fmt: skip
elif ((  # fmt: skip
    b
)):
    pass

match x:
    case 1:
        y = 1  # fmt: skip
    case Point(  # fmt: skip
        x=0
    ):
        pass

z = 1
