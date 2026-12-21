# flags: --preview
# Only hug the outermost pair of brackets with the call parentheses. Hugging
# recursively produces hard-to-read runs of opening parentheses (#4098).
entity_map = CommentedMap(
    [(entity["entity"], entity["value_longer_to_make_it_exceed_the_line_width_and_more"])]
)
entities.append(
    OrderedDict(
        [(entity["entity"], entity["value_longer_to_make_it_exceed_the_line_width_and_more"])]
    )
)

# output

# Only hug the outermost pair of brackets with the call parentheses. Hugging
# recursively produces hard-to-read runs of opening parentheses (#4098).
entity_map = CommentedMap([
    (entity["entity"], entity["value_longer_to_make_it_exceed_the_line_width_and_more"])
])
entities.append(
    OrderedDict([
        (
            entity["entity"],
            entity["value_longer_to_make_it_exceed_the_line_width_and_more"],
        )
    ])
)
