# Regression tests for https://github.com/psf/black/issues/3603.
# A `# fmt: skip` comment on a comparison argument inside an exploded call
# used to be ignored: Black split the argument at the comparison operator.
join(
    packages,
    func.coalesce(orders.c.package_id, order_customer_types.c.package_id) == packages.c.id,  # fmt: skip
    isouter=True,
)

result = outer_function(
    inner_function(argument_one, argument_two) == other_function(argument_three, argument_four),  # fmt: skip
    another_argument,
)

join(packages, func.coalesce(orders.c.package_id, order_customer_types.c.package_id) == packages.c.id, isouter=True)  # fmt: skip

value = (
    some_function(argument_one, argument_two) == other_function(argument_three, argument_four)  # fmt: skip
)

if some_function(argument_one, argument_two) == other_function(argument_three, argument_four):  # fmt: skip
    pass

# output

# Regression tests for https://github.com/psf/black/issues/3603.
# A `# fmt: skip` comment on a comparison argument inside an exploded call
# used to be ignored: Black split the argument at the comparison operator.
join(
    packages,
    func.coalesce(orders.c.package_id, order_customer_types.c.package_id) == packages.c.id,  # fmt: skip
    isouter=True,
)

result = outer_function(
    inner_function(argument_one, argument_two) == other_function(argument_three, argument_four),  # fmt: skip
    another_argument,
)

join(packages, func.coalesce(orders.c.package_id, order_customer_types.c.package_id) == packages.c.id, isouter=True)  # fmt: skip

value = (
    some_function(argument_one, argument_two) == other_function(argument_three, argument_four)  # fmt: skip
)

if some_function(argument_one, argument_two) == other_function(argument_three, argument_four):  # fmt: skip
    pass
