# flags: --line-ranges=9-9
# NOTE: If you need to modify this file, pay special attention to the --line-ranges=
# flag above as it's formatting specifically these lines.
x  =  1
if cond():
    pass
# fmt: off
else:
    t = (1,)
# fmt: on

# output
# flags: --line-ranges=9-9
# NOTE: If you need to modify this file, pay special attention to the --line-ranges=
# flag above as it's formatting specifically these lines.
x  =  1
if cond():
    pass
# fmt: off
else:
    t = (1,)
# fmt: on
