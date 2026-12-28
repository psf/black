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

# Long binary expression that fits when wrapped in parentheses.
foo(
    this_is_a_very_looooooooooooooong_parameter_name=some_very_loooooooooooooooooong_variable_name
    + another_very_loooooooooooooooooong_variable_name
)

# Short keyword name with binary expression keeps delimiter splitting.
foo(
    short_arg=some_variable_one
    + some_variable_two
    + some_variable_three
    + some_variable_four
)

# Method chain (DOT_PRIORITY) wraps instead of splitting dots.
foo(
    this_is_a_very_looooooooooooooong_parameter_name=a.b().c().d().e().f().g().h().i().j().k().l()
)

# Redundant parentheses around keyword argument values are removed.
foo(this_is_a_very_looooooooooooooong_parameter_name=(some_very_loooooooooooooooooong))


# Nested keyword argument invisible parens do not break outer second_opinion splits.
def test_assert_regression():
    assert (
        simple_poetry.file.path.parent.resolve().as_posix()
        == tmp_venv.site_packages.find(pth_file)[0]
        .read_text(encoding="utf-8")
        .strip(os.linesep)
    )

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

# Long binary expression that fits when wrapped in parentheses.
foo(
    this_is_a_very_looooooooooooooong_parameter_name=(
        some_very_loooooooooooooooooong_variable_name
        + another_very_loooooooooooooooooong_variable_name
    )
)

# Short keyword name with binary expression keeps delimiter splitting.
foo(
    short_arg=some_variable_one
    + some_variable_two
    + some_variable_three
    + some_variable_four
)

# Method chain (DOT_PRIORITY) wraps instead of splitting dots.
foo(
    this_is_a_very_looooooooooooooong_parameter_name=(
        a.b().c().d().e().f().g().h().i().j().k().l()
    )
)

# Redundant parentheses around keyword argument values are removed.
foo(this_is_a_very_looooooooooooooong_parameter_name=some_very_loooooooooooooooooong)


# Nested keyword argument invisible parens do not break outer second_opinion splits.
def test_assert_regression():
    assert (
        simple_poetry.file.path.parent.resolve().as_posix()
        == tmp_venv.site_packages.find(pth_file)[0]
        .read_text(encoding="utf-8")
        .strip(os.linesep)
    )
