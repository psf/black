# flags: --unstable
# Test for https://github.com/psf/black/issues/3410
class X:
    def generate_shared_lib_init(self) -> None:
        emitter.emit_lines(
            "{",
            (
                'static PyModuleDef def = {{ PyModuleDef_HEAD_INIT, "{}", NULL, -1, NULL, NULL }};'.format(
                    shared_lib_name(self.group_name)
                )
            ),
        )


emit(
    "A long string with {}. This string is so long that it is ridiculous. It can't fit on one line at alllll.".format(
        "formatting"
    ),
)

# output
# Test for https://github.com/psf/black/issues/3410
class X:
    def generate_shared_lib_init(self) -> None:
        emitter.emit_lines(
            "{",
            (
                'static PyModuleDef def = {{ PyModuleDef_HEAD_INIT, "{}", NULL, -1,'
                " NULL, NULL }};"
            ).format(shared_lib_name(self.group_name)),
        )


emit(
    (
        "A long string with {}. This string is so long that it is ridiculous. It can't"
        " fit on one line at alllll."
    ).format("formatting"),
)
