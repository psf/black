# flags: --line-ranges=7-7
# NOTE: If you need to modify this file, pay special attention to the --line-ranges=
# flag above as it's formatting specifically these lines.
class A:
  def f(self):
    return  1
  #selected


x  =  1

# output

# flags: --line-ranges=7-7
# NOTE: If you need to modify this file, pay special attention to the --line-ranges=
# flag above as it's formatting specifically these lines.
class A:
    def f(self):
        return  1
    # selected


x  =  1
