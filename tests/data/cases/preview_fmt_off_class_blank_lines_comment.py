# flags: --preview

import os
# comment
# fmt: off
class C:
    def foo(self):
        print(os.sep)
# fmt: on

import re


# first comment
# second comment
# fmt: off
class D:
    pass
# fmt: on

import json
# comment
class E: pass  # fmt: skip

# output

import os


# comment
# fmt: off
class C:
    def foo(self):
        print(os.sep)
# fmt: on

import re


# first comment
# second comment
# fmt: off
class D:
    pass
# fmt: on

import json


# comment
class E: pass  # fmt: skip
