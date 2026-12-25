# `# fmt: skip` on a one-line compound statement whose header is split with a
# backslash. The whole statement must be kept, not only the line of the comment.
if a  and \
   b: pass  # fmt: skip
while a  and \
      b  and \
      c: d  # fmt: skip
for x in \
    y: print( x )  # fmt: skip
with open("a") as f, \
     open("b") as g: pass  # fmt: skip
def f(a,b) \
    -> int: return 1  # fmt: skip
class A \
    (B): x  =  1  # fmt: skip
if a if b \
   else c: d; e  # fmt: skip

if a: pass
elif b  and \
     c: pass  # fmt: skip
else: pass

async def g():
    async with a  as b, \
               c as d: pass  # fmt: skip
    if a  and \
       b: return 1; return 2  # fmt: skip
    return  3

# output
# `# fmt: skip` on a one-line compound statement whose header is split with a
# backslash. The whole statement must be kept, not only the line of the comment.
if a  and \
   b: pass  # fmt: skip
while a  and \
      b  and \
      c: d  # fmt: skip
for x in \
    y: print( x )  # fmt: skip
with open("a") as f, \
     open("b") as g: pass  # fmt: skip
def f(a,b) \
    -> int: return 1  # fmt: skip
class A \
    (B): x  =  1  # fmt: skip
if a if b \
   else c: d; e  # fmt: skip

if a:
    pass
elif b  and \
     c: pass  # fmt: skip
else:
    pass


async def g():
    async with a  as b, \
               c as d: pass  # fmt: skip
    if a  and \
       b: return 1; return 2  # fmt: skip
    return 3
