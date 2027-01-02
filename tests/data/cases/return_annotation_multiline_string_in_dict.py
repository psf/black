def create_item(item) -> Annotated[Item, Body({}, example={"description": """
    An item
"""})]: ...


def create_items(item) -> Annotated[Item, Example({1}, {"description": """
    An item
"""})]:
    pass


# output


def create_item(
    item,
) -> Annotated[
    Item,
    Body(
        {},
        example={"description": """
    An item
"""},
    ),
]: ...


def create_items(
    item,
) -> Annotated[
    Item,
    Example(
        {1},
        {"description": """
    An item
"""},
    ),
]:
    pass
