# `# fmt: skip` on the header of a clause with an indented body, after a one-line
# clause of the same statement. Only the skipped header is left as written.
if x: a  =  1
else:  # fmt: skip
    b  =  2
if x: a  =  1  # fmt: skip
else:  # fmt: skip
    b  =  2
try: a  =  1
except  E:  # fmt: skip
    b  =  2
for i in r: a  =  1  # fmt: skip
else :  # fmt: skip
    b  =  2
while x: a  =  1
else :  # fmt: skip
    b  =  2
if x: a  =  1  # fmt: skip
elif  y :  # fmt: skip
    b  =  2
else:  # fmt: skip
    c  =  3


async def f():
    async for i in r: a  =  1
    else :  # fmt: skip
        b  =  2

# output
# `# fmt: skip` on the header of a clause with an indented body, after a one-line
# clause of the same statement. Only the skipped header is left as written.
if x:
    a = 1
else:  # fmt: skip
    b = 2
if x: a  =  1  # fmt: skip
else:  # fmt: skip
    b = 2
try:
    a = 1
except  E:  # fmt: skip
    b = 2
for i in r: a  =  1  # fmt: skip
else :  # fmt: skip
    b = 2
while x:
    a = 1
else :  # fmt: skip
    b = 2
if x: a  =  1  # fmt: skip
elif  y :  # fmt: skip
    b = 2
else:  # fmt: skip
    c = 3


async def f():
    async for i in r:
        a = 1
    else :  # fmt: skip
        b = 2
