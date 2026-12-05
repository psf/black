

logger = logging.getLogger(__name__)


# case 2 comment after import
#comment

logger = logging.getLogger(__name__)


# case 3 comment after import
# comment
logger = logging.getLogger(__name__)





logger = logging.getLogger(__name__)


# case 4 try catch with import after import
import os

try:
    import os
except Exception:
    pass

try:
    import os
    def func():
        a = 1
except Exception:
    pass


# case 5 multiple imports
import os

for i in range(10):
    print(i)


# case 6 import in function
def func():
    print()
    def func():
        pass
    print()


def func():
    a = 1
    print()


def func():


    a = 1
    print()


def func():



    a = 1
    print()


# case 7 comment after import in a block
def func():
    # comment
    a = 1


try:
    import os
    # comment
except ImportError:
    pass

# output



logger = logging.getLogger(__name__)


# case 2 comment after import

# comment

logger = logging.getLogger(__name__)


# case 3 comment after import

# comment
logger = logging.getLogger(__name__)



logger = logging.getLogger(__name__)


# case 4 try catch with import after import
import os

try:
    import os
except Exception:
    pass

try:
    import os

    def func():
        a = 1

except Exception:
    pass


# case 5 multiple imports
import os

for i in range(10):
    print(i)


# case 6 import in function
def func():
    print()

    def func():
        pass

    print()


def func():

    a = 1
    print()


def func():

    a = 1
    print()


def func():

    a = 1
    print()


# case 7 comment after import in a block
def func():

    # comment
    a = 1


try:
    import os

    # comment
except ImportError:
    pass
