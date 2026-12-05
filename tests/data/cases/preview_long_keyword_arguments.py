# flags: --preview

# Issue #2893: wrap long keyword argument values in parentheses.
func(
    long_long_long_long_long_long_long_long_long_long_long_arg=
    long_long_long_long_long_class.long_long_long_long_attr
)
func(
    long_long_long_long_long_long_long_long_long_long_long_arg=long_long_long_long_long_class.long_long_long_long_attr,
)
func(
    long_long_long_long_long_long_long_long_long_long_long_arg=long_long_long_long_long_var,
)
func(
    long_long_long_long_long_long_long_long_long_long_long_arg=long_long_long_long_long_class.long_long_long_long_method(),
)
func(
    long_long_long_long_long_long_long_long_long_long_long_arg=long_long_long_long_long_func(arg1, arg2),
)
func(
    long_long_long_long_long_long_long_long_long_long_long_arg="a_long_string_value_without_spaces_here",
)

# Short head with splittable call value splits the call instead of adding parens.
func(
    short_arg=some_function(very_long_argument_one, very_long_argument_two, very_long_argument_three),
)

# Values or names that exceed line length on their own are not wrapped in useless parens.
func(
    short_arg=this_is_a_ridiculously_long_value_that_exceeds_eighty_eight_characters_all_by_itself_yes_it_does,
)
func(
    this_is_a_ridiculously_long_name_and_nobody_in_their_right_mind_would_use_one_like_it=0,
)

# Comments, multiline strings, decorators, and class keywords.
func(
    long_long_long_long_long_long_long_long_long_long_long_arg=long_long_long_long_long_class.long_long_long_long_attr,  # comment
)
func(
    long_long_long_long_long_long_long_long_long_long_long_arg=long_long_long_long_long_class.long_long_long_long_attr,  # type: ignore[arg-type]
)
func(
    long_long_long_long_long_long_long_long_long_long_long_arg="""hello
world""",
)


@decorator(
    long_long_long_long_long_long_long_long_long_long_long_arg=long_long_long_long_long_class.long_long_long_long_attr,
)
def f():
    pass


class MyClass(
    metaclass=long_long_long_long_long_long_long_long_long_long_long_module.LongLongMetaClass
):
    pass


# Short keyword arguments remain untouched.
func(arg=obj.attr, other=123)

# output

# Issue #2893: wrap long keyword argument values in parentheses.
func(
    long_long_long_long_long_long_long_long_long_long_long_arg=(
        long_long_long_long_long_class.long_long_long_long_attr
    )
)
func(
    long_long_long_long_long_long_long_long_long_long_long_arg=(
        long_long_long_long_long_class.long_long_long_long_attr
    ),
)
func(
    long_long_long_long_long_long_long_long_long_long_long_arg=(
        long_long_long_long_long_var
    ),
)
func(
    long_long_long_long_long_long_long_long_long_long_long_arg=(
        long_long_long_long_long_class.long_long_long_long_method()
    ),
)
func(
    long_long_long_long_long_long_long_long_long_long_long_arg=(
        long_long_long_long_long_func(arg1, arg2)
    ),
)
func(
    long_long_long_long_long_long_long_long_long_long_long_arg=(
        "a_long_string_value_without_spaces_here"
    ),
)

# Short head with splittable call value splits the call instead of adding parens.
func(
    short_arg=some_function(
        very_long_argument_one, very_long_argument_two, very_long_argument_three
    ),
)

# Values or names that exceed line length on their own are not wrapped in useless parens.
func(
    short_arg=this_is_a_ridiculously_long_value_that_exceeds_eighty_eight_characters_all_by_itself_yes_it_does,
)
func(
    this_is_a_ridiculously_long_name_and_nobody_in_their_right_mind_would_use_one_like_it=0,
)

# Comments, multiline strings, decorators, and class keywords.
func(
    long_long_long_long_long_long_long_long_long_long_long_arg=(
        long_long_long_long_long_class.long_long_long_long_attr
    ),  # comment
)
func(
    long_long_long_long_long_long_long_long_long_long_long_arg=long_long_long_long_long_class.long_long_long_long_attr,  # type: ignore[arg-type]
)
func(
    long_long_long_long_long_long_long_long_long_long_long_arg="""hello
world""",
)


@decorator(
    long_long_long_long_long_long_long_long_long_long_long_arg=(
        long_long_long_long_long_class.long_long_long_long_attr
    ),
)
def f():
    pass


class MyClass(
    metaclass=(
        long_long_long_long_long_long_long_long_long_long_long_module.LongLongMetaClass
    )
):
    pass


# Short keyword arguments remain untouched.
func(arg=obj.attr, other=123)
