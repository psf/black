# This is a regression test. Issue #3737

a = (  # type: ignore
    int(  # type: ignore
        int(  # type: ignore
            int(  # type: ignore
                6
            )
        )
    )
)

b = (
    6
)

print(   "111") # type: ignore
print(   "111"                         ) # type: ignore
print(   "111"       ) # type: ignore


# output


# This is a regression test. Issue #3737

a = (  # type: ignore
    int(  # type: ignore
        int(  # type: ignore
            6  # type: ignore
        )
    )
)

b = 6

print("111")  # type: ignore
print("111")  # type: ignore
print("111")  # type: ignore