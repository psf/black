# flags: --preview --skip-magic-trailing-comma
# The text of a self-documenting expression must keep its trailing comma.
match x:
    case y if f"{[1, 2,]=}" in z:
        pass
