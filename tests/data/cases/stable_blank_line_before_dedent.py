# Regression test for https://github.com/psf/black/issues/3406
# In stable style, no blank line is inserted before an indentation decrease;
# that change is preview-only (see preview_blank_line_before_dedent.py).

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

# output

# Regression test for https://github.com/psf/black/issues/3406
# In stable style, no blank line is inserted before an indentation decrease;
# that change is preview-only (see preview_blank_line_before_dedent.py).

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
