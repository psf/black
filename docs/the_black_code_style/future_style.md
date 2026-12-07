# The (future of the) Black code style

## Preview style

(labels/preview-style)=

Experimental, potentially disruptive style changes are gathered under the `--preview`
CLI flag. At the end of each year, these changes may be adopted into the default style,
as described in [The Black Code Style](index.md). Because the functionality is
experimental, feedback and issue reports are highly encouraged!

(labels/preview-features)=

Currently, the following features are included in the preview style:

- `hug_parens_with_braces_and_square_brackets`: More compact formatting of nested
  brackets. ([see below](labels/hug-parens))
- `blank_line_after_stub_method`: Add the usual blank lines after a class whose last
  method has an ellipsis body, while keeping consecutive stub methods together.
- `normalize_tstring_prefix`: Lowercase the `T` prefix of t-strings (for example,
  `T"hello"` becomes `t"hello"`).
- `wrap_comprehension_in`: Wrap the `in` clause of list and dictionary comprehensions
  across lines if it would otherwise exceed the maximum line length.
  ([see below](labels/wrap-comprehension-in))
- `simplify_power_operator_hugging`: Use a simpler implementation of the power operator
  "hugging" logic (removing whitespace around `**` in simple expressions), which applies
  also in the rare case the exponentiation is split into separate lines.
  ([see below](labels/simplify-power-operator))
- `split_implicit_string_concatenations_at_newlines`: Put each string literal of an
  implicit string concatenation on its own line inside the surrounding brackets when the
  literal ends with a newline, instead of joining them onto a single line. Note that the
  unstable `string_processing` style merges implicitly concatenated strings and takes
  precedence, so this feature has no effect while it is also enabled.
- `wrap_long_dict_values_in_parens`: Add parentheses around long values in dictionaries.
  ([see below](labels/wrap-long-dict-values))
- `fix_if_guard_explosion_in_case_statement`: fixed exploding of the if guard in case
  patterns which have trailing commas in them, even if the guard expression fits in one
  line
- `pyi_overload_group_blank_lines`: In `.pyi` stub files, improve heuristics around when
  blank lines should appear before, after and within decorated function groups.
  ([see below](labels/pyi-overload-group))
- `pyi_blank_line_before_decorated_class`: In `.pyi` stub files, enforce a blank line
  before a decorated class definition when it follows a function definition.
  ([see below](labels/pyi-blank-line-before-decorated-class))
- `fix_unnecessary_parens_in_indexed_assignment`: Remove unnecessary parentheses around
  the right-hand side of indexed assignments (e.g. `x[key] = expr`) when the subscripted
  target is too long to fit on one line and the expression fits on the tail line.
  ([see below](labels/fix-unnecessary-parens-indexed-assignment))
- `pyi_blank_line_after_function_docstring`: In `.pyi` stub files, enforce a blank line
  after a function or method body that consists of a docstring.
  ([see below](labels/pyi-blank-line-after-function-docstring))
- `hug_comparator`: Don't break a comparator (`not in`, `==`, `is`, ...) away from its
  left operand when the right operand is a bracketed expression that has to break
  anyway; let the bracket explode instead. ([see below](labels/hug-comparator))
- `parenthesize_tuple_in_yield`: Add parentheses around tuple expressions in `yield`
  statements, and remove redundant parentheses around such `yield` expressions.
  ([see below](labels/parenthesize-tuple-in-yield))
- `fmt_off_class_blank_lines`: Preserve two blank lines before a top-level class whose
  definition starts inside a `# fmt: off` block after an import.
- `remove_redundant_generator_parentheses`: Remove redundant parentheses around
  generator expressions. ([see below](labels/remove-redundant-generator-parentheses))
- `symmetric_collection_operations`: Keep optional parentheses around long binary
  operations between collection displays when both operands fit on their own
  delimiter-split line. ([see below](labels/symmetric-collection-operations))
- `remove_redundant_unpacking_parentheses`: Remove redundant parentheses around
  individual variables in unpacking targets.
  ([see below](labels/remove-redundant-unpacking-parentheses))
- `split_commented_method_chains`: Split long method chains consistently when a
  standalone comment separates two calls.
- `fix_magic_trailing_comma_trailer_split`: When a magic trailing comma forces a line to
  split, split only at the brackets holding that comma. Trailers after them, such as
  `[1,][2](3)`, stay on the closing line.
- `keep_dict_keys_with_operators`: Keep dictionary keys containing operators together on
  one line when the value can be wrapped onto a new line.
  ([see below](labels/keep-dict-keys-with-operators))
- `keep_long_single_imports`: Keep `from` imports with one imported name on a single
  line even when they exceed the line length, unless they have comments or a magic
  trailing comma.
- `keep_commented_expressions_together`: Do not split expressions on delimiters (such as
  binary operators, comparisons, or comprehensions) inside brackets that contain a
  standalone comment if the expression fits within the line length limit.
  ([see below](labels/keep-commented-expressions-together))
- `avoid_parens_for_unbreakable_rhs_in_assignments`: Avoid adding unnecessary
  parentheses around unbreakable right-hand side expressions in assignments (such as
  annotated assignments or subscript targets) when the expression cannot fit within the
  line length even with parentheses.
  ([see below](labels/avoid-parens-for-unbreakable-rhs-in-assignments))
- `parenthesize_expressions_with_comments`: Parenthesize expressions (such as function
  calls) that exceed the line length when their parameters contain comments.
  ([see below](labels/parenthesize-expressions-with-comments))
- `keep_trailers_on_bracket_comment_overflow`: Avoid splitting trailers (such as
  indexing or subscripts) onto multiple lines when an earlier bracket split exceeds the
  line length limit only due to a trailing comment.
  ([see below](labels/keep-trailers-on-bracket-comment-overflow))
- `remove_redundant_subscript_parentheses`: Remove redundant parentheses in subscripts
  and indexing operators.
- `remove_redundant_top_level_parentheses`: Remove redundant parentheses around simple
  top-level expressions. ([see below](labels/remove-redundant-top-level-parentheses))
- `remove_redundant_list_parentheses`: Remove redundant parentheses around list literals
  and list comprehensions. ([see below](labels/remove-redundant-list-parentheses))
- `remove_redundant_comparison_parentheses`: Remove redundant parentheses around
  operands in comparison expressions.
  ([see below](labels/remove-redundant-comparison-parentheses))
- `end_fmt_off_at_closing_bracket`: Correctly indent `# fmt: off` comments inside
  brackets, such as function calls, and fix a crash when one comes right before a lone
  name, number or string.
- `parenthesize_one_item_sequence_patterns`: Add parentheses around one-item sequence
  patterns in `case` statements, such as `case x,:`.
- `split_async_function_arguments_before_type_parameters`: Split long async function
  argument lists before parentheses in type parameter bounds.
- `split_standalone_boolean_expressions`: Split long standalone `and` and `or`
  expressions across multiple lines.
- `wrap_long_string_return_type`: Wrap long string return types in parentheses. Restores
  behavior that was regressed in 26.10.0.
- `cython_support`: Format Cython files (`.pyx`, `.pxd` and `.pxi`).
  ([see below](labels/cython-support))

(labels/cython-support)=

### Cython files

With this feature enabled, Black formats the files with a `.pyx`, `.pxd` or `.pxi`
suffix that you pass to it as Cython rather than Python. They are not formatted when
Black looks for files in a directory, unless the `--include` option matches them, for
example `--include '\.(pyi?|pyx|pxd|pxi)$'`.

Black parses them with a Cython grammar, which is the Python grammar with some extra
rules. The following is supported:

- `cimport`, `from ... cimport ...` and `include "file.pxi"`
- `cdef`, `cpdef` and `ctypedef` declarations of variables, functions, structs, unions,
  enums, classes and `extern from` blocks, and `cdef:` blocks of declarations
- forward declarations of classes, `cdef class C(Base)`
- C names for declared names, as in `ctypedef int vint "volatile int"`
- C types in declarations and in the arguments of `def` functions, including pointers,
  `unsigned long`, `np.ndarray[double, ndim=2]` and `double[:, ::1]`
- function pointers, such as `ctypedef void (*callback)(void *data) noexcept nogil`, in
  declarations and in arguments
- the `except` (including `except? -1`) and `nogil` clauses after the arguments of a
  function, and `...` at the end of the arguments of a C function, as in
  `int printf(const char *fmt, ...)`
- fused types, `ctypedef fused number_t:`
- the `<type>value` cast, `&value` and `sizeof(type)`

String prefixes are normalised as in Python, except that `u` is kept, because with
`language_level=2` a string without it is bytes.

The `*` of a pointer goes with the name (`cdef char *name`) in declarations and with the
type in casts (`<char*>value`):

```python
# Before
from libc.stdlib cimport malloc,free
cdef char* buf = <char *> malloc(10)
cdef int add(int a,int b):
    return a+b

# After (with --preview)
from libc.stdlib cimport malloc, free

cdef char *buf = <char*>malloc(10)


cdef int add(int a, int b):
    return a + b
```

Other Cython syntax, such as complex declarators like arrays of function pointers, C++
templates, `property` blocks and `for ... from` loops, is not supported yet and makes
Black fail on the file. Neither are the `DEF`, `IF` and `ELIF` compile-time statements,
which Cython has deprecated
([cython/cython#4310](https://github.com/cython/cython/issues/4310)): replace `DEF` with
a `cdef enum` or a constant from a `.pxd` file. Black cannot check that its output is
equivalent to its input, as it does for Python code, because Python's `ast` module
cannot parse Cython. It does check that formatting the output again changes nothing.

(labels/remove-redundant-top-level-parentheses)=

### Remove parentheses around simple top-level expressions

Redundant outer parentheses are removed from simple top-level expression statements
(such as `(x)`, `(1)`, `(yield 42)`, `([])`, `({})`, `(a + b)`):

```python
# Before
(x)
(1)
(yield 42)
([])
({})
(a + b)

# After (with --preview)
x
1
yield 42
[]
{}
a + b
```

(labels/remove-redundant-list-parentheses)=

### Redundant list parentheses

Black removes extra parentheses around list literals and list comprehensions:

```python
# Before
([])
([1, 2])
foo(([1, 2]))

# After (with --preview)
[]
[1, 2]
foo([1, 2])
```

(labels/remove-redundant-comparison-parentheses)=

### Redundant comparison parentheses

Black removes redundant parentheses around operands in comparison expressions:

```python
# Before
assert name == ("CommonName")
x = (1) < (2) <= (3)
if (foo()) == (bar()):
    pass

# After (with --preview)
assert name == "CommonName"
x = 1 < 2 <= 3
if foo() == bar():
    pass
```

(labels/keep-trailers-on-bracket-comment-overflow)=

### Keep trailers when earlier bracket split exceeds length due to comments

When an expression containing trailers (such as indexing or subscripts like `[0]`) is
split at an opening bracket, but the line ending with that opening bracket exceeds the
maximum line length solely because of a trailing comment (such as `# type: ignore`),
Black previously rejected omitting the trailers and pointlessly exploded them across
multiple lines even though the earlier line could not be shortened. With this feature
enabled, Black keeps those trailers intact:

```python
# Before
_zzzzzzz(
    zzz.get_data("key")[0].get_nested(  # type: ignore
        "nested_key"
    )[
        0
    ]
)

# After (with --preview)
_zzzzzzz(
    zzz.get_data("key")[0].get_nested(  # type: ignore
        "nested_key"
    )[0]
)
```

(labels/parenthesize-expressions-with-comments)=

### Parenthesizing expressions with parameter comments

When an expression in an assignment (such as a function call) exceeds the line length
and contains parameter comments, Black previously failed to wrap the expression in
parentheses. With this feature enabled, Black wraps the expression so that the line fits
within the line length limit:

```python
# Before (with -l 30)
long_variable_name = long_function_name(
    first_parameter,
    # comment
    second_parameter,
)

# After (with --preview -l 30)
long_variable_name = (
    long_function_name(
        first_parameter,
        # comment
        second_parameter,
    )
)
```

(labels/avoid-parens-for-unbreakable-rhs-in-assignments)=

### Avoid unnecessary parentheses for unbreakable right-hand side in assignments

When an assignment's target contains type annotations or brackets (e.g.
`x: str = "long..."` or `x[0] = "long..."`) and the right-hand side is an unbreakable
expression that exceeds the line length limit regardless, Black previously added outer
parentheses around the right-hand side expression, creating an inconsistency with
standard assignments (`x = "long..."`). With this feature enabled, Black avoids adding
unnecessary parentheses in these cases.

For example:

```python
# Before
class A:
    # Standard assignment was left unparenthesized:
    raw = "this_is_very_very_long_this_is_very_very_long_this_is_very_very_long_this_is_very_very_long"

    # But annotated assignment was unnecessarily wrapped:
    attr: str = (
        "this_is_very_very_long_this_is_very_very_long_this_is_very_very_long_this_is_very_very_long"
    )
```

will be formatted consistently:

```python
# After (with --preview)
class A:
    raw = "this_is_very_very_long_this_is_very_very_long_this_is_very_very_long_this_is_very_very_long"

    attr: str = "this_is_very_very_long_this_is_very_very_long_this_is_very_very_long_this_is_very_very_long"
```

(labels/keep-dict-keys-with-operators)=

### Keep dictionary keys with operators together

When a dictionary key contains operators (such as `+`, `-`, or `%`) and the key-value
pair exceeds the line length, Black previously broke the line inside the key at the
operator. With this feature enabled, Black keeps the key intact on the line and wraps
the value onto the next line instead:

```python
# Before
tests = {
    Timestamp("2014-07-04 15:00")
    + Nano(5): this_is_a_very_long_function("2014-07-04 16:00"),
}

# After (with --preview)
tests = {
    Timestamp("2014-07-04 15:00") + Nano(5): this_is_a_very_long_function(
        "2014-07-04 16:00"
    ),
}
```

This also affects operations involving dictionaries (such as string formatting with
`%`), keeping the operator and dictionary together on the line when the dictionary
contents can be wrapped onto new lines:

```python
# Before
self.message_user(
    request,
    gettext("Add another %(verbose_name)s")
    % {
        "verbose_name": capfirst(verbose_name),
    },
)

# After (with --preview)
self.message_user(
    request,
    gettext("Add another %(verbose_name)s") % {
        "verbose_name": capfirst(verbose_name),
    },
)
```

(labels/keep-commented-expressions-together)=

### Keep commented expressions together

Black previously split expressions containing delimiters (such as binary operators,
comparisons, or comprehensions) across multiple lines when a standalone comment sat
inside the brackets around them (such as lists or function calls), even if the
expression was well within the line length limit:

```python
# Before
foobar = [
    # comment
    pathlib.Path("foo")
    / "bar"
    / "baz",
]

# After (with --preview)
foobar = [
    # comment
    pathlib.Path("foo") / "bar" / "baz",
]
```

(labels/remove-redundant-unpacking-parentheses)=

### Redundant unpacking parentheses

Black removes extra parentheses around individual variables in unpacking targets, such
as in assignments, `for` loops, `with` statements, and `del` statements:

```python
# Before
for (x), (y) in points:
    pass

(x), (y) = point

# After (with --preview)
for x, y in points:
    pass

x, y = point
```

(labels/remove-redundant-generator-parentheses)=

### Redundant generator parentheses

Black removes extra parentheses around generator expressions. When a generator
expression is the sole argument to a call, the call's parentheses are sufficient:

```python
# Before
any((item.is_valid() for item in items))

# After (with --preview)
any(item.is_valid() for item in items)
```

In other contexts, Black keeps the parentheses required by Python syntax while removing
any additional pair:

```python
# Before
[((item for item in items)), fallback]

# After (with --preview)
[(item for item in items), fallback]
```

(labels/symmetric-collection-operations)=

### Symmetric display operations

When a binary operation between two collection displays is too long for one line and
both operands fit on their own delimiter-split line, Black keeps optional parentheses
around the expression so that the operands can be split symmetrically. This applies to
every arithmetic, bitwise, and symbolic comparison operator between collection displays.
If either display needs an internal split, including when an active magic trailing comma
forces it onto multiple lines, Black retains the existing formatting.

```python
# Before
names = ["Alice", "Bob", "Charlie", "Diana", "Edward"] + [
    "Fiona",
    "George",
    "Harriet",
    "Isabelle",
]

# After (with --preview)
names = (
    ["Alice", "Bob", "Charlie", "Diana", "Edward"]
    + ["Fiona", "George", "Harriet", "Isabelle"]
)
```

(labels/wrap-comprehension-in)=

### Wrapping long comprehension `in` clauses

When a list or dictionary comprehension has a long `in` clause that would exceed the
maximum line length, Black will wrap it across multiple lines for better readability.
This helps keep comprehensions readable when the iterable expression is complex or
lengthy.

For example:

```python
# Before
result = [
    very_very_very_very_very_long_item
    for very_very_very_very_very_long_item in some_very_very_very_very_very_very_long_function_name
]
```

will be formatted to:

```python
# After
result = [
    very_very_very_very_very_long_item
    for very_very_very_very_very_long_item in (
        some_very_very_very_very_very_very_long_function_name
    )
]
```

This also applies to dictionary comprehensions:

```python
# Before
mapping = {
    very_long_key: very_very_very_long_item
    for very_long_key, very_very_very_long_item in very_very_very_very_long_function_name
}
```

will be formatted to:

```python
# After
mapping = {
    very_long_key: very_very_very_long_item
    for very_long_key, very_very_very_long_item in (
        very_very_very_very_long_function_name
    )
}
```

(labels/simplify-power-operator)=

### Simplified power operator whitespace handling

Black's power operator "hugging" logic removes whitespace around `**` in simple
expressions (e.g., `x**2` instead of `x ** 2`). This feature uses a simpler, more
consistent implementation that also applies when exponentiation is split across lines.

For example:

```python
# Simple expressions - whitespace is removed
result = x**2 + y**3
value = base**exponent
```

When the exponentiation is split across lines (rare), the simplified logic ensures
consistent formatting:

```python
# Complex expression split across lines
result = (
    some_very_long_base_expression
    **some_very_long_exponent_expression
    **some_very_long_third_expression
)
```

This feature primarily improves the internal consistency of Black's formatting logic
rather than making dramatic visual changes to most code.

(labels/wrap-long-dict-values)=

### Improved parentheses management in dicts

For dict literals with long values, they are now wrapped in parentheses. Unnecessary
parentheses are now removed. For example:

```python
my_dict = {
    "a key in my dict": a_very_long_variable
    * and_a_very_long_function_call()
    / 100000.0,
    "another key": (short_value),
}
```

will be changed to:

```python
my_dict = {
    "a key in my dict": (
        a_very_long_variable * and_a_very_long_function_call() / 100000.0
    ),
    "another key": short_value,
}
```

(labels/pyi-overload-group)=

### Improved overload groups in stub files

In `.pyi` stub files, Black now has improved heuristics regarding when blank lines
should appear before, after or within groups of decorated functions that share the same
name (such as `@overload` groups). Two rules are applied when a decorated function is
determined to be part of a series of >=2 decorated functions with the same name:

1. **Before the decorated function**: a blank line is always inserted, unless the
   preceding statement is a same-name decorated function (i.e. part of an `@overload`
   group) or the function is the first statement in its block.
2. **After the decorated function**: a blank line is always inserted, unless the
   following statement is a same-name decorated function.

These rules apply regardless of what the adjacent statement is — whether it's another
function definition, a variable annotation, or any other statement.

Previously, Black could insert unwanted blank lines _within_ an overload group when one
of the overloads had a docstring, and did not consistently enforce blank lines at the
boundaries of overload groups:

```python
# Before

@overload
def foo(x: int) -> int:
    """Docs."""

@overload                    # unwanted blank line within group
def foo(x: str) -> str: ...
def bar(x): ...              # no blank line after group
```

With this feature enabled, the group is kept together and clearly separated from
surrounding code:

```python
# After (with --preview)

@overload
def foo(x: int) -> int:
    """Docs."""
@overload
def foo(x: str) -> str: ...

def bar(x): ...
```

(labels/pyi-blank-line-before-decorated-class)=

### Blank line before decorated classes in stub files

In `.pyi` stub files, Black already enforces blank lines around class definitions in
many situations. However, when a class has a decorator, Black previously failed to
enforce this, instead _removing_ the blank line between a function and the decorator:

```diff
  # Before

  def foo(): ...
-
  @decorator
  class Bar: ...

  def baz(): ...
  @decorator
  class Spam: ...
```

With this feature enabled, a blank line is enforced, consistent with how undecorated
classes are handled:

```diff
  # After (with --preview)

  def foo(): ...

  @decorator
  class Bar: ...

  def baz(): ...
+
  @decorator
  class Spam: ...
```

(labels/fix-unnecessary-parens-indexed-assignment)=

### Unnecessary parentheses in indexed assignments

When an assignment target ends with a subscript (e.g. `x[key] = expr`) and is too long
to fit on one line, Black has to split at the subscript's brackets. Previously it would
additionally wrap the right-hand side expression in parentheses, even when the
expression fits on the closing line. With this feature enabled, Black omits those
unnecessary parentheses.

For example:

```python
# Before
dictionary_of_arrays["long_key_name_for_the_example"][
    very_long_index_name, index_zero
] = (10 - 5)
```

will be formatted to:

```python
# After (with --preview)
dictionary_of_arrays["long_key_name_for_the_example"][
    very_long_index_name, index_zero
] = 10 - 5
```

Assignments whose target fits on one line are not affected: wrapping the right-hand side
in parentheses remains the preferred style there.

(labels/pyi-blank-line-after-function-docstring)=

### Blank line after function docstrings in stub files

In `.pyi` stub files, functions and methods sometimes use a docstring as their whole
body. Black already separated these definitions from a following function definition,
but did not consistently do the same before a following comment, conditional block,
variable annotation, or other statement:

```python
# Before

class Example:
    def method(self) -> None:
        """Documentation."""
    # comment for the next member
    attr: int
```

With this feature enabled, the docstring-only function body is consistently separated
from the next comment or statement:

```python
# After (with --preview)

class Example:
    def method(self) -> None:
        """Documentation."""

    # comment for the next member
    attr: int
```

Black still keeps same-name decorated functions, such as `@overload` groups and property
setters, together without inserting blank lines between them.

(labels/hug-comparator)=

### Keep comparators next to their left operand

When a comparator (`not in`, `==`, `is`, ...) sits inside another bracketed construct
and its right operand is a bracketed expression that has to break (either via a magic
trailing comma or because the line is too long), Black used to split the line right
before the comparator. The left operand ended up alone on its own line, visually
disconnected from the operator and the operand that explains it:

```python
# Before

x = [
    t
    for t in y
    if t
    not in {
        LongNameOne,
        LongNameTwo,
        LongNameThree,
    }
]
```

With this feature enabled, Black skips that comparator split and lets the right-hand
bracket explode instead, which it would have done anyway:

```python
# After (with --preview)

x = [
    t
    for t in y
    if t not in {
        LongNameOne,
        LongNameTwo,
        LongNameThree,
    }
]
```

The fix is not limited to comprehensions. The same shape appears inside `if`/`elif`
chains, `assert` statements, and parenthesized expressions, and gets the same treatment:

```python
# Before

if (
    is_scalar(value)
    and self.dtype
    in (np.dtype("float64"), np.dtype("float32"), np.dtype("object"))
    and (limit is not None or inplace)
):
    ...

assert (
    bool
    is _AnnotationExtractor(attr.fields(C).x.converter.__call__).get_return_type()
)
```

```python
# After (with --preview)

if (
    is_scalar(value)
    and self.dtype in (
        np.dtype("float64"),
        np.dtype("float32"),
        np.dtype("object"),
    )
    and (limit is not None or inplace)
):
    ...

assert (
    bool is _AnnotationExtractor(
        attr.fields(C).x.converter.__call__
    ).get_return_type()
)
```

(labels/parenthesize-tuple-in-yield)=

### Parentheses around tuples in `yield`

Tuples in `yield` statements get parentheses the same way as in `return` statements:
always for a one-element tuple, and when a longer tuple has to be split, so a split
tuple no longer looks as if only its first element is yielded. Redundant parentheses
around the `yield` itself are removed as well:

```python
# Before
def f():
    yield x,
    x = (yield a, b)
    (
        yield long_variable_name_one,
        long_variable_name_two,
        long_variable_name_three,
        long_variable_name_four,
    )

# After (with --preview)
def f():
    yield (x,)
    x = yield a, b
    yield (
        long_variable_name_one,
        long_variable_name_two,
        long_variable_name_three,
        long_variable_name_four,
    )
```

(labels/hug-parens)=

### Improved multiline dictionary and list indentation for sole function parameter

For better readability and less verticality, _Black_ now pairs parentheses ("(", ")")
with braces ("{", "}") and square brackets ("[", "]") on the same line. For example:

```python
foo(
    [
        1,
        2,
        3,
    ]
)

nested_array = [
    [
        1,
        2,
        3,
    ]
]
```

will be changed to:

```python
foo([
    1,
    2,
    3,
])

nested_array = [[
    1,
    2,
    3,
]]
```

This also applies to list and dictionary unpacking:

```python
foo(
    *[
        a_long_function_name(a_long_variable_name)
        for a_long_variable_name in some_generator
    ]
)
```

will become:

```python
foo(*[
    a_long_function_name(a_long_variable_name)
    for a_long_variable_name in some_generator
])
```

You can use a magic trailing comma to avoid this compacting behavior; by default,
_Black_ will not reformat the following code:

```python
foo(
    [
        1,
        2,
        3,
    ],
)
```

## Unstable style

(labels/unstable-style)=

In the past, the preview style included some features with known bugs, so that we were
unable to move these features to the stable style. Therefore, such features are now
moved to the `--unstable` style. All features in the `--preview` style are expected to
make it to next year's stable style; features in the `--unstable` style will be
stabilized only if issues with them are fixed. If bugs are discovered in a `--preview`
feature, it is demoted to the `--unstable` style. To avoid thrash when a feature is
demoted from the `--preview` to the `--unstable` style, users can use the
`--enable-unstable-feature` flag to enable specific unstable features.

(labels/unstable-features)=

The unstable style additionally includes the following features:

- `string_processing`: Split long string literals and related changes.
  ([see below](labels/string-processing))

(labels/string-processing)=

### Improved string processing

_Black_ will split long string literals and merge short ones. Parentheses are used where
appropriate. When split, parts of f-strings that don't need formatting are converted to
plain strings. Short raw strings are merged only when their prefixes and quotation marks
match and the resulting line fits within the line length limit. Their backslashes are
preserved; raw f-strings are not merged, and raw groups whose estimated merged line
exceeds the line length limit remain separate. f-strings will not be merged if they
contain internal quotes and it would change their quotation mark style. Line
continuation backslashes are converted into parenthesized strings. Unnecessary
parentheses are stripped. The stability and status of this feature is tracked in
[this issue](https://github.com/psf/black/issues/2188).

Long strings on the right-hand side of binary and augmented assignment operators are
also split, including operators overloaded by objects such as `pathlib.Path`. Middle
operands of operator chains can also be wrapped and split.
