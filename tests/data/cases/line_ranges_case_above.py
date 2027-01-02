# flags: --line-ranges=8-9 --minimum-version=3.10
# NOTE: If you need to modify this file, pay special attention to the --line-ranges=
# flag above as it's formatting specifically these lines.
# The first case is not selected, but it has to move along with the selected one.
match x:
  case 1:
    a   =   1
  case  2:
    b   =   2

# output
# flags: --line-ranges=8-9 --minimum-version=3.10
# NOTE: If you need to modify this file, pay special attention to the --line-ranges=
# flag above as it's formatting specifically these lines.
# The first case is not selected, but it has to move along with the selected one.
match x:
    case 1:
        a   =   1
    case 2:
        b = 2
