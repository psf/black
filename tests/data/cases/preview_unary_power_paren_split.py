# flags: --preview

# Issue #1735: lines that only differ in `**` vs `//` should break the same way.
# The `**` line must not lose its optional parens around the whole comparison
# just because the power expression under the unary `+` ends in a bracket.
def test_this():
    if True:
        assert StrCalc.calculate_string("+{num_l}**+{num_r}".format(num_l=num_l, num_r=num_r)) == +num_l ** +num_r
        assert StrCalc.calculate_string("+{num_l}//+{num_r}".format(num_l=num_l, num_r=num_r)) == +num_l // +num_r

# output

# Issue #1735: lines that only differ in `**` vs `//` should break the same way.
# The `**` line must not lose its optional parens around the whole comparison
# just because the power expression under the unary `+` ends in a bracket.
def test_this():
    if True:
        assert (
            StrCalc.calculate_string(
                "+{num_l}**+{num_r}".format(num_l=num_l, num_r=num_r)
            )
            == +(num_l**+num_r)
        )
        assert (
            StrCalc.calculate_string(
                "+{num_l}//+{num_r}".format(num_l=num_l, num_r=num_r)
            )
            == +num_l // +num_r
        )
