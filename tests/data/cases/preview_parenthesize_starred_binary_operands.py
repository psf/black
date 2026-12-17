# flags: --preview
result = (*2 * (0,), 0)
combined = [*left + right]
print(*left | right)
print(*base**exponent)
print(*(left + right))
print(*items, *make_items(), *mapping[key], **options)
first, *rest = items


# output
result = (*(2 * (0,)), 0)
combined = [*(left + right)]
print(*(left | right))
print(*(base**exponent))
print(*(left + right))
print(*items, *make_items(), *mapping[key], **options)
first, *rest = items
