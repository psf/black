# flags: --line-ranges=5-5
# NOTE: If you need to modify this file, pay special attention to the --line-ranges=
# flag above as it's formatting specifically these lines.
class A:
  x  =  1
  def f(self):
    pass
    #reindented with its block
  #reindented with its block

#unselected

# output
# flags: --line-ranges=5-5
# NOTE: If you need to modify this file, pay special attention to the --line-ranges=
# flag above as it's formatting specifically these lines.
class A:
    x = 1
    def f(self):
        pass
        # reindented with its block
    # reindented with its block

#unselected
