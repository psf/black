# flags: --ipynb --preview
# If the parens are removed, `exit` or `quit` exits the kernel
# This (and some other forms) also applies in the REPL, but it's not currently handled
(exit)
(quit)
(((exit)))

# Removing these parens would trigger automagics
(ls)
(pwd)
(history)
(clear)
(ls -l)
(((ls -l)))
(((ls)))
(ls-l)
(((ls-l)))

# If %autocall is on and any of these are callable, removing the parens would call them
# Therefore, any and all names/dotted names are ignored in notebooks
(input)
(foo)
(x)
(a.b)
(a.b.c.d.e.f.g)
(((x)))
(((a.b.c.d.e.f.g)))

# With autocall, removing parens around this causes a syntax error if a is callable
(a if x else g)
(a @ g)
(((a if x else g)))
(((a @ g)))
(a@g)

# Not autocallable, removing parens is safe
(a[0])
([].clear)
(a.b())
(a.b[0])
(((a[0])))
((([].clear)))
(a[0]-b)

# The parens of a tuple are never removed, so there's nothing to add back
(a + b, c)
(a+b, c)

# output
# If the parens are removed, `exit` or `quit` exits the kernel
# This (and some other forms) also applies in the REPL, but it's not currently handled
(exit)
(quit)
(exit)

# Removing these parens would trigger automagics
(ls)
(pwd)
(history)
(clear)
(ls - l)
(ls - l)
(ls)
(ls - l)
(ls - l)

# If %autocall is on and any of these are callable, removing the parens would call them
# Therefore, any and all names/dotted names are ignored in notebooks
(input)
(foo)
(x)
(a.b)
(a.b.c.d.e.f.g)
(x)
(a.b.c.d.e.f.g)

# With autocall, removing parens around this causes a syntax error if a is callable
(a if x else g)
(a @ g)
(a if x else g)
(a @ g)
(a @ g)

# Not autocallable, removing parens is safe
a[0]
[].clear
a.b()
a.b[0]
a[0]
[].clear
a[0] - b

# The parens of a tuple are never removed, so there's nothing to add back
(a + b, c)
(a + b, c)
