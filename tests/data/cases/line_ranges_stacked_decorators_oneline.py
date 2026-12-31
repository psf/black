# flags: --line-ranges=4-4 --line-ranges=17-17 --line-ranges=21-21 --line-ranges=26-26
# NOTE: If you need to modify this file, pay special attention to the --line-ranges=
# flag above as it's formatting specifically these lines.
first_selected  =  1


class A:
    @property
    @abstractmethod
    def f(self) -> int: ...

    @dec1
    # comment between stacked decorators
    @dec2  # fmt: skip
    async def g( self ) -> None: ...

    x  =  1


class B:
    before  =  3

    @property
    def untouched( self ) -> int: ...

    y  =  2


# output

# flags: --line-ranges=4-4 --line-ranges=17-17 --line-ranges=21-21 --line-ranges=26-26
# NOTE: If you need to modify this file, pay special attention to the --line-ranges=
# flag above as it's formatting specifically these lines.
first_selected = 1


class A:
    @property
    @abstractmethod
    def f(self) -> int: ...

    @dec1
    # comment between stacked decorators
    @dec2  # fmt: skip
    async def g( self ) -> None: ...

    x = 1


class B:
    before = 3

    @property
    def untouched( self ) -> int: ...

    y = 2
