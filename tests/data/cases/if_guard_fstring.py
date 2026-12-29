# flags: --preview
# The code inside an f-string in a case guard must be left as it is.
match command:
    case [name, value] if f"{name}={value + 1}" in allowed:
        pass
    case [name, value] if log(f"{value = }"):
        pass
    case [name, value] if f"{ name }: {value if value else 'x':>{width - 2}}" == line:
        pass
    case [name, value] if f"{name!r}: {', '.join(v.strip() for v in value)}" == line and name not in seen:
        pass

# output

# The code inside an f-string in a case guard must be left as it is.
match command:
    case [name, value] if f"{name}={value + 1}" in allowed:
        pass
    case [name, value] if log(f"{value = }"):
        pass
    case [name, value] if f"{ name }: {value if value else 'x':>{width - 2}}" == line:
        pass
    case [name, value] if (
        f"{name!r}: {', '.join(v.strip() for v in value)}" == line and name not in seen
    ):
        pass
