# flags: --minimum-version=3.15
gen = (* a or b for a in c)
gen = (*a and b for a in c)
gen = (* not a for a in c)
gen = (*a==b for a in c)
gen = (*a not in b for a in c)
gen = (*a if a else () for a in c)
gen = (*lambda:a for a in c)
merged = {** a or b for a in c}
merged = {**a and b for a in c}
merged = {** not a for a in c}
merged = {**a==b for a in c}
merged = {**a not in b for a in c}
merged = {**a if a else {} for a in c}
merged = {**lambda:a for a in c}
async def collect():
    return (*item or () async for item in items_async)
gen = (*some_long_iterable_of_default_items or some_other_long_iterable_of_fallback_items for a in c)
merged = {**some_long_mapping_of_default_items or some_other_long_mapping_of_fallback_items or yet_another_mapping for a in c}
gen = (*some_long_iterable_of_default_items if some_long_condition_holds else some_other_long_iterable_of_fallback_items for a in c)
merged = {**some_long_mapping_of_default_items if some_long_condition_holds else some_other_long_mapping_of_fallback_items for a in c}

# The first element of a parenthesized tuple is parsed by the same grammar rule.
values = (* a . b, c)
for (*head, last) in pairs:
    pass
with (*managers, last):
    pass
window = items[(*lower, 0) : upper]

# output
gen = (*a or b for a in c)
gen = (*a and b for a in c)
gen = (*not a for a in c)
gen = (*a == b for a in c)
gen = (*a not in b for a in c)
gen = (*a if a else () for a in c)
gen = (*lambda: a for a in c)
merged = {**a or b for a in c}
merged = {**a and b for a in c}
merged = {**not a for a in c}
merged = {**a == b for a in c}
merged = {**a not in b for a in c}
merged = {**a if a else {} for a in c}
merged = {**lambda: a for a in c}


async def collect():
    return (*item or () async for item in items_async)


gen = (
    *some_long_iterable_of_default_items or some_other_long_iterable_of_fallback_items
    for a in c
)
merged = {
    **some_long_mapping_of_default_items
    or some_other_long_mapping_of_fallback_items
    or yet_another_mapping
    for a in c
}
gen = (
    *(
        some_long_iterable_of_default_items
        if some_long_condition_holds
        else some_other_long_iterable_of_fallback_items
    )
    for a in c
)
merged = {
    **(
        some_long_mapping_of_default_items
        if some_long_condition_holds
        else some_other_long_mapping_of_fallback_items
    )
    for a in c
}

# The first element of a parenthesized tuple is parsed by the same grammar rule.
values = (*a.b, c)
for (*head, last) in pairs:
    pass
with (*managers, last):
    pass
window = items[(*lower, 0) : upper]
