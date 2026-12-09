# flags: --pyx
cdef extern from "Python.h":
    int PyAwaitable_UnpackValues(object awaitable,...) except -1
    int printf(const char *fmt, ...)
    void takes_anything(...)
    int a_long_function_name_with_varargs(object first_argument_name_that_is_long, object second_argument_name_that_is_long, object third_argument, ...)
ctypedef int (*vcallback)(void *data, ...) noexcept nogil
# output
cdef extern from "Python.h":
    int PyAwaitable_UnpackValues(object awaitable, ...) except -1
    int printf(const char *fmt, ...)
    void takes_anything(...)
    int a_long_function_name_with_varargs(
        object first_argument_name_that_is_long,
        object second_argument_name_that_is_long,
        object third_argument,
        ...
    )


ctypedef int (*vcallback)(void *data, ...) noexcept nogil
