# flags: --preview

# Issue #2491: a comparison whose operand is an implicitly concatenated
# string should split at the comparator first, like the equivalent
# single-string comparison, instead of splitting at the string boundary.
x = ("whatever" == "a very long string broken across two lines.  " "If you put this on one line it would be too long.")

# The concatenation on the left-hand side splits the same way.
y = ("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb" == "cccccccccccccccccccccccccc")

# A plain implicit concatenation with no comparison is unaffected.
z = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb" "cccccccccccccccccccccccccccccc"

# output

# Issue #2491: a comparison whose operand is an implicitly concatenated
# string should split at the comparator first, like the equivalent
# single-string comparison, instead of splitting at the string boundary.
x = (
    "whatever"
    == "a very long string broken across two lines.  "
    "If you put this on one line it would be too long."
)

# The concatenation on the left-hand side splits the same way.
y = (
    "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
    == "cccccccccccccccccccccccccc"
)

# A plain implicit concatenation with no comparison is unaffected.
z = (
    "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
    "cccccccccccccccccccccccccccccc"
)
