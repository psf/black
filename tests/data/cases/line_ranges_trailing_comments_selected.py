# flags: --line-ranges=8-8 --line-ranges=10-10 --line-ranges=16-16
# NOTE: If you need to modify this file, pay special attention to the --line-ranges=
# flag above as it's formatting specifically these lines.
def f():
    if x:
        pass
        #unselected
        #selected
        #unselected
    #selected
    #unselected
    y  =  1


#unselected
#selected

# output
# flags: --line-ranges=8-8 --line-ranges=10-10 --line-ranges=16-16
# NOTE: If you need to modify this file, pay special attention to the --line-ranges=
# flag above as it's formatting specifically these lines.
def f():
    if x:
        pass
        #unselected
        # selected
        #unselected
    # selected
    #unselected
    y  =  1


#unselected
# selected
