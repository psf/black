# flags: --unstable
# In raw and bytes literals, \N is not a named escape, so it doesn't have to be
# followed by "{...}".
path = r"C:\Program Files\New Folder\and a file name that is long enough to need splitting.txt"

data = b"a bytes literal that is long enough to need splitting, even in parentheses, with \N in it"

pattern = (
    r"\N{ARABIC LIGATURE UIGHUR KIRGHIZ YEH WITH "
    r"HAMZA ABOVE WITH ALEF MAKSURA ISOLATED FORM}"
)

# output

# In raw and bytes literals, \N is not a named escape, so it doesn't have to be
# followed by "{...}".
path = (
    r"C:\Program Files\New Folder\and a file name that is long enough to need"
    r" splitting.txt"
)

data = (
    b"a bytes literal that is long enough to need splitting, even in parentheses, with"
    b" \N in it"
)

pattern = (
    r"\N{ARABIC LIGATURE UIGHUR KIRGHIZ YEH WITH "
    r"HAMZA ABOVE WITH ALEF MAKSURA ISOLATED FORM}"
)
