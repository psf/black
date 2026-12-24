# flags: --unstable --minimum-version=3.14
x = t"This is a long template string with an interpolation near the end of it {value + other_value} done"

call(t"{x['a']}" t"b")
call(t"{x["a"]}" t"b")
call(t"{x["a"]}{y['b']}" t"c")

# output
x = (
    t"This is a long template string with an interpolation near the end of it"
    t" {value + other_value} done"
)

call(t"{x['a']}b")
call(t"{x["a"]}" t"b")
call(t"{x["a"]}{y['b']}" t"c")
