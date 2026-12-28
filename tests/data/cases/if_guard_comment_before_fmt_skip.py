# flags: --preview
# Comments before a `# fmt: skip` line or a `# fmt: off` block inside a case guard
# must be kept.
match command:
    case Point(x=0) if x in [
        "alpha",  # first option
        "beta",  # fmt: skip
        "gamma",
    ]:
        pass
    case Point(x=0) if x in [
        "alpha",
        # keep me
        "beta",  # fmt: skip
        "gamma",
    ]:
        pass
    case Point(x=0) if x in [
        "alpha",  # type: ignore
        "beta",  # fmt: skip
        "gamma",
    ]:
        pass
    case Point(x=0) if x in [
        "alpha",  # first option
        # fmt: off
        "beta",
        # fmt: on
        "gamma",
    ]:
        pass
