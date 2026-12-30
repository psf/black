# flags: --preview
for first, *(second, third) in rows:
    pass
for first, *[second, third] in rows:
    pass
for first, *(row.rest) in rows:
    pass
for *(row[0]), last in rows:
    pass
for first, *(  # comment
    rest
) in rows:
    pass
for (first, *(second, third)) in rows:
    pass
for first, * rest in rows:
    pass


async def f():
    async for first, *(second, third) in rows:
        pass


a = [first for first, *(second, third) in rows]
b = {first for first, *(row.rest) in rows if first}
c = (first for first, *(rest  # comment
) in rows)

# Not unpacking
for x in a * (b, c):
    pass
for x[a * (b + c)] in rows:
    pass

# output

for first, *(second, third) in rows:
    pass

for first, *[second, third] in rows:
    pass

for first, *row.rest in rows:
    pass

for *row[0], last in rows:
    pass

for first, *rest in rows:  # comment
    pass

for (first, *(second, third)) in rows:
    pass

for first, *rest in rows:
    pass


async def f():
    async for first, *(second, third) in rows:
        pass


a = [first for first, *(second, third) in rows]
b = {first for first, *row.rest in rows if first}
c = (first for first, *rest in rows)  # comment

# Not unpacking
for x in a * (b, c):
    pass

for x[a * (b + c)] in rows:
    pass
