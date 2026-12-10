# flags: --minimum-version=3.9
args += * extra, "--verbose"
args += *extra,
args += (*extra, "--verbose")
self.paths |= * defaults , * overrides
total @= first, * rest
command += *some_long_list_of_default_arguments, *some_long_list_of_extra_arguments, "--end"

# output
args += *extra, "--verbose"
args += (*extra,)
args += (*extra, "--verbose")
self.paths |= *defaults, *overrides
total @= first, *rest
command += (
    *some_long_list_of_default_arguments,
    *some_long_list_of_extra_arguments,
    "--end",
)
