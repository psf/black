# Regression tests for quote normalization of f-strings whose replacement fields
# contain nested braces, escaped braces before a field, or quotes.
a = f'a\'b\'c { {1} and "x" }'
b = f'it\'s a\'s b\'s { {1: 2}[1] or "hello" }'
c = f'a\'b\'c { {k: k for k in [1]} and "x" }'
d = f'a\'b\'c {({1}) and "x"}'
e = f'\'\'{{{"hello"}}}'
f = f'{{{d["b"]}}}\'\'\''
g = f"a\"b\"c\" { {1} and 'x' }"
i = f'a\'b\'c { {1} and "x" = }'
j = f'''\'''\''' { {1} and """hello""" }'''
k = f'\" {{{ "hello" }}}'
l = f'{{it\'s}} {{{x}}} {{it\'s}}'
m = f'a\'b { {1} }'
n = f'''{d["b"]}'''
o = f'\'\'{{{v:">5}}}'

# output

# Regression tests for quote normalization of f-strings whose replacement fields
# contain nested braces, escaped braces before a field, or quotes.
a = f'a\'b\'c { {1} and "x" }'
b = f'it\'s a\'s b\'s { {1: 2}[1] or "hello" }'
c = f'a\'b\'c { {k: k for k in [1]} and "x" }'
d = f'a\'b\'c {({1}) and "x"}'
e = f'\'\'{{{"hello"}}}'
f = f'{{{d["b"]}}}\'\'\''
g = f"a\"b\"c\" { {1} and 'x' }"
i = f'a\'b\'c { {1} and "x" = }'
j = f'''\'''\''' { {1} and """hello""" }'''
k = f'" {{{ "hello" }}}'
l = f"{{it's}} {{{x}}} {{it's}}"
m = f"a'b { {1} }"
n = f"""{d["b"]}"""
o = f'\'\'{{{v:">5}}}'
