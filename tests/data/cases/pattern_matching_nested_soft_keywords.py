# flags: --minimum-version=3.12
match (a, {"kind": type(a), "match": match}):
    case ({"type": type}, b) if b[case:match]:
        pass


match [{"kind": type}, lambda: match(lambda: case)]:
    case [{"case": case}]:
        type X = type[int]


match (items[start:type]):
    case _:
        pass


match(a, {"kind": type(a)})
type[a:match] = case
