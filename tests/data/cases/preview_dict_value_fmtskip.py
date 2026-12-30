# flags: --preview
settings = {
    "timeout": default_timeout if use_default
               else  30,  # fmt: skip
    "retries":   3,
}
settings = {
    "timeout": base_timeout +
               extra_timeout,  # fmt: skip
    **other_settings,
}
settings = {
    prefix + "timeout": base_timeout +
                        extra_timeout,  # fmt: skip
    "retries": 3,
}
# The comma is not hidden, or there is no value after it
settings = {
    "retries": base_retries +
               extra_retries  # fmt: skip
    ,
    "timeout": base_timeout +
               extra_timeout,  # fmt: skip
}

# output
settings = {
    "timeout": default_timeout
    if use_default
    else  30,  # fmt: skip
    "retries": 3,
}
settings = {
    "timeout": base_timeout
    +
    extra_timeout,  # fmt: skip
    **other_settings,
}
settings = {
    prefix
    + "timeout": base_timeout
    +
    extra_timeout,  # fmt: skip
    "retries": 3,
}
# The comma is not hidden, or there is no value after it
settings = {
    "retries": base_retries +
               extra_retries  # fmt: skip
    ,
    "timeout": base_timeout +
               extra_timeout,  # fmt: skip
}
