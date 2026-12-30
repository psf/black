# flags: --preview --skip-magic-trailing-comma
print(
    # comment
    (normalize(record) for record in records_loaded_from_the_database_for_today_and_yesterday),
)
print((normalize(record) for record in records),)
print(
    # comment
    (normalize(record) for record in records), other_argument,
)

# output
print(
    # comment
    normalize(record)
    for record in records_loaded_from_the_database_for_today_and_yesterday
)
print(normalize(record) for record in records)
print(
    # comment
    (normalize(record) for record in records),
    other_argument,
)
