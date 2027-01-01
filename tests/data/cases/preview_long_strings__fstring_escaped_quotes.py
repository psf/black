# flags: --unstable --minimum-version=3.12
message = f"The names were joined with an escaped quote here: {'\', \''.join(names)} and then the text goes on"

error = f"Could not find the file {re.sub(r'\'', '', path)} in any of the directories that were searched"

# output

message = (
    f"The names were joined with an escaped quote here: {'\', \''.join(names)} and then"
    " the text goes on"
)

error = (
    f"Could not find the file {re.sub(r'\'', '', path)} in any of the directories that"
    " were searched"
)
