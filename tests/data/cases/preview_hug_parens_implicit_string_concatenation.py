# flags: --preview
# Keep explicit parentheses around an implicitly concatenated string in a
# collection. Without them, the strings look like they are missing a comma.
pages = [
    (
        "Nomenclatural statement. The LSID for this publication is: "
        f"urn:lsid:zoobank.org:pub:{LSID}"
    )
]
values = {
    (
        "Nomenclatural statement. The LSID for this publication is: "
        "urn:lsid:zoobank.org:pub:0000-0000-0000"
    )
}
foo([
    (
        "Nomenclatural statement. The LSID for this publication is: "
        "urn:lsid:zoobank.org:pub:0000-0000-0000"
    )
])
foo(*[
    (
        "Nomenclatural statement. The LSID for this publication is: "
        "urn:lsid:zoobank.org:pub:0000-0000-0000"
    )
])
nested = [[
    (
        "Nomenclatural statement. The LSID for this publication is: "
        "urn:lsid:zoobank.org:pub:0000-0000-0000"
    )
]]

# No parentheses are added when there were none.
pages = [
    "Nomenclatural statement. The LSID for this publication is: "
    f"urn:lsid:zoobank.org:pub:{LSID}"
]

# Parentheses that stay visible are still hugged.
call((
    "Nomenclatural statement. The LSID for this publication is: "
    f"urn:lsid:zoobank.org:pub:{LSID}"
))

# Other expressions are hugged as before.
pages = [
    a_very_long_name_number_one_xxxxxxxxxxxxxxxxxxxx
    + another_long_name_number_two_yyyyyyyyyyyyyyyyyyyy
]
