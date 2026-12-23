# flags: --unstable
parser.add_argument(
    "--file",
    help="Directory where the report files go. The report for each module goes there. "
    'The name of a file is the name of its module. '  # fmt: skip
    "The default is the current directory.",
)

parser.add_argument(
    "--file",
    help="Directory where the report files go. The report for each module goes there. "
    # fmt: off
    'The name of a file is the name of its module. '
    # fmt: on
    "The default is the current directory.",
)

messages = {
    "file": "Directory where the report files go. The report for each module goes there. "
    'The name of a file is the name of its module. '  # fmt: skip
    "The default is the current directory.",
}

# The string isn't concatenated with the skipped code
parser.add_argument(
    help="Directory where the report files go. The coverage report for each module goes there.",
    # fmt: off
    choices = [1,2],
    # fmt: on
)

# output

parser.add_argument(
    "--file",
    help="Directory where the report files go. The report for each module goes there. "
    'The name of a file is the name of its module. '  # fmt: skip
    "The default is the current directory.",
)

parser.add_argument(
    "--file",
    help="Directory where the report files go. The report for each module goes there. "
    # fmt: off
    'The name of a file is the name of its module. '
    # fmt: on
    "The default is the current directory.",
)

messages = {
    "file": "Directory where the report files go. The report for each module goes there. "
    'The name of a file is the name of its module. '  # fmt: skip
    "The default is the current directory.",
}

# The string isn't concatenated with the skipped code
parser.add_argument(
    help=(
        "Directory where the report files go. The coverage report for each module goes"
        " there."
    ),
    # fmt: off
    choices = [1,2],
    # fmt: on
)
