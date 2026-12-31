# flags: --line-ranges=5-5
# NOTE: If you need to modify this file, pay special attention to the --line-ranges=
# flag above as it's formatting specifically these lines.
class A:
    x  =  1

    def f(self):
        if self:
            pass
            #unselected, end of the inner block
              #unselected, extra indentation



            #unselected, after blank lines
        #unselected, end of the outer block

    def g(self):
        pass
        #unselected, end of the class
    #unselected, end of the class body


def h():
    match x:
        case 1:
            pass
            #unselected, end of the case block
        #unselected, end of the match block



#unselected, end of the file
  #unselected, extra indentation

# output
# flags: --line-ranges=5-5
# NOTE: If you need to modify this file, pay special attention to the --line-ranges=
# flag above as it's formatting specifically these lines.
class A:
    x = 1

    def f(self):
        if self:
            pass
            #unselected, end of the inner block
              #unselected, extra indentation



            #unselected, after blank lines
        #unselected, end of the outer block

    def g(self):
        pass
        #unselected, end of the class
    #unselected, end of the class body


def h():
    match x:
        case 1:
            pass
            #unselected, end of the case block
        #unselected, end of the match block



#unselected, end of the file
  #unselected, extra indentation
