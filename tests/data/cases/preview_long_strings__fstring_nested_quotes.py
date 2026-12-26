# flags: --unstable
# Regression tests for unstable string merging with f-string replacement fields
# containing nested braces or preceded by escaped braces.
a = (
    f'a\'b\'c { {1} and "x" } '
    f'd"e'
)
b = (
    f'a\'b\'c {{{"x"}}} '
    f'd"e'
)

# output

# Regression tests for unstable string merging with f-string replacement fields
# containing nested braces or preceded by escaped braces.
a = f'a\'b\'c { {1} and "x" } d"e'
b = f'a\'b\'c {{{"x"}}} d"e'
