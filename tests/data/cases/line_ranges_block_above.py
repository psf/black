# flags: --line-ranges=15-17
# NOTE: If you need to modify this file, pay special attention to the --line-ranges=
# flag above as it's formatting specifically these lines.
class Above:
  def method(self):
    return  1
    #comment

  async def other(self):
    if self:
      return  2
  #end of the class


#selected
#too
def  selected(): return  4


class Below:
  def method(self):
    return  3

# output

# flags: --line-ranges=15-17
# NOTE: If you need to modify this file, pay special attention to the --line-ranges=
# flag above as it's formatting specifically these lines.
class Above:
  def method(self):
    return  1
    #comment

  async def other(self):
    if self:
      return  2
  #end of the class


# selected
# too
def selected():
    return 4


class Below:
  def method(self):
    return  3
