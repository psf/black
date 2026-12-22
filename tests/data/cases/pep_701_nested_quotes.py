# flags: --minimum-version=3.12
# Regression tests for PEP 701 multiline and nested f-string quote normalization.
a = f'a\'b\'c {
    "hello"
}'
b = f'\'\'{
    "x"=
}'
c = f'a\'b\'c {
    1  # "comment"
}'
d = f'''\'''\''' {
    """hello"""
}'''
e = f'\'\'{{{f"{1}"}}}'
f = f"a\"b\"c\" { {1} and "'" }"
g = f'a\'b {
    x
}'

# output

# Regression tests for PEP 701 multiline and nested f-string quote normalization.
a = f'a\'b\'c {
    "hello"
}'
b = f'\'\'{
    "x"=
}'
c = f'a\'b\'c {
    1  # "comment"
}'
d = f'''\'''\''' {
    """hello"""
}'''
e = f'\'\'{{{f"{1}"}}}'
f = f"a\"b\"c\" { {1} and "'" }"
g = f"a'b {
    x
}"
