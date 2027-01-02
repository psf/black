# flags: --line-ranges=8-9
# NOTE: If you need to modify this file, pay special attention to the --line-ranges=
# flag above as it's formatting specifically these lines.
class Above:
  """Not selected, so this stays as written."""

  x   =   1
@decorator
class  Selected( ):
  y   =   2

# output
# flags: --line-ranges=8-9
# NOTE: If you need to modify this file, pay special attention to the --line-ranges=
# flag above as it's formatting specifically these lines.
class Above:
  """Not selected, so this stays as written."""

  x   =   1


@decorator
class Selected:
    y   =   2
