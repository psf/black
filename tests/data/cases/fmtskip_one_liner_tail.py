# A `# fmt: skip` on the opening bracket of a one-liner compound statement hides
# the statement header too. The rest of the expression must stay on the line of
# the hidden closing bracket instead of being split or wrapped apart from it.

def f(): return (  # fmt: skip
    a
) + b

async def g(): return (  # fmt: skip
    a
) if cond else d

def h(): (  # fmt: skip
    a
) + b

if x: y = (  # fmt: skip
    a
) + b

if x: (  # fmt: skip
    a
) if cond else d

for i in items: out.append((  # fmt: skip
    i
) * 2)

while cond: total = (  # fmt: skip
    a
) or default

class C: value = (  # fmt: skip
    a
).attr
