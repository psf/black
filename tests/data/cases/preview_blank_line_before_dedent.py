# flags: --preview

# Regression test for https://github.com/psf/black/issues/3406
# Under --preview, Black inserts a blank line before an indentation decrease,
# except before lines that continue the logical block (else, elif, except,
# finally, case). One blank line is used even at module level.

if something:
    do_something()
    do_more_something()
elif something_else:
    do_something_else()
    try:
        do_more_something_else()
    except SomethingElseError:
        handle_something_else_error()
else:
    do_another_thing()
if unrelated_condition:
    do_unrelated_thing()
not_part_of_the_if_above()
maybe_related_to_the_line_above()
if some_condition:
    do_whatever()


def some_function():
    if something:
        do_something()
        do_more_something()
    elif something_else:
        do_something_else()
        try:
            do_more_something_else()
        except SomethingElseError:
            handle_something_else_error()
    else:
        do_another_thing()
    if unrelated_condition:
        do_unrelated_thing()
    not_part_of_the_if_above()
    maybe_related_to_the_line_above()
    if some_condition:
        do_whatever()


def with_try_except_finally():
    try:
        risky()
    except ValueError:
        handle()
    finally:
        cleanup()
    after_try()


def with_match():
    match x:
        case 1:
            one()
        case 2:
            two()
    after_match()


def nested_dedent():
    if a:
        if b:
            deep()
    shallow()


def with_return():
    if x:
        return 1
    return 2


def with_comment():
    if x:
        y()
    # comment about z
    z()


def one_line_suite():
    if x: y()
    z()


def after_def():
    x()
y = 1

# output

# Regression test for https://github.com/psf/black/issues/3406
# Under --preview, Black inserts a blank line before an indentation decrease,
# except before lines that continue the logical block (else, elif, except,
# finally, case). One blank line is used even at module level.

if something:
    do_something()
    do_more_something()
elif something_else:
    do_something_else()
    try:
        do_more_something_else()
    except SomethingElseError:
        handle_something_else_error()
else:
    do_another_thing()

if unrelated_condition:
    do_unrelated_thing()

not_part_of_the_if_above()
maybe_related_to_the_line_above()
if some_condition:
    do_whatever()


def some_function():
    if something:
        do_something()
        do_more_something()
    elif something_else:
        do_something_else()
        try:
            do_more_something_else()
        except SomethingElseError:
            handle_something_else_error()
    else:
        do_another_thing()

    if unrelated_condition:
        do_unrelated_thing()

    not_part_of_the_if_above()
    maybe_related_to_the_line_above()
    if some_condition:
        do_whatever()


def with_try_except_finally():
    try:
        risky()
    except ValueError:
        handle()
    finally:
        cleanup()

    after_try()


def with_match():
    match x:
        case 1:
            one()
        case 2:
            two()

    after_match()


def nested_dedent():
    if a:
        if b:
            deep()

    shallow()


def with_return():
    if x:
        return 1

    return 2


def with_comment():
    if x:
        y()

    # comment about z
    z()


def one_line_suite():
    if x:
        y()

    z()


def after_def():
    x()


y = 1
