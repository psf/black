"""
Generating lines of code.
"""

import keyword
import re
import sys
from collections.abc import Collection, Iterable, Iterator
from dataclasses import replace
from enum import Enum, auto
from functools import partial, wraps
from itertools import pairwise
from typing import Final, Union, cast

from black.brackets import (
    COMMA_PRIORITY,
    COMPARATOR_PRIORITY,
    DOT_PRIORITY,
    LOGIC_PRIORITY,
    STRING_PRIORITY,
    get_leaves_inside_matching_brackets,
    max_delimiter_priority,
    max_delimiter_priority_in_atom,
)
from black.comments import (
    FMT_OFF,
    FMT_ON,
    contains_fmt_directive,
    generate_comments,
    list_comments,
)
from black.lines import (
    Line,
    RHSResult,
    append_leaves,
    can_be_split,
    can_omit_invisible_parens,
    is_line_short_enough,
    is_symmetric_collection_binop,
    line_to_string,
)
from black.mode import Feature, Mode, Preview
from black.nodes import (
    ASSIGNMENTS,
    BRACKETS,
    CLOSING_BRACKETS,
    OPENING_BRACKETS,
    STANDALONE_COMMENT,
    STATEMENT,
    WHITESPACE,
    Visitor,
    ensure_visible,
    first_leaf_of,
    fstring_tstring_to_string,
    get_annotation_type,
    has_sibling_with_type,
    is_arith_like,
    is_async_stmt_or_funcdef,
    is_atom_with_invisible_parens,
    is_docstring,
    is_empty_rpar,
    is_empty_tuple,
    is_generator,
    is_list,
    is_lpar_token,
    is_multiline_string,
    is_name_token,
    is_one_sequence_between,
    is_one_tuple,
    is_parent_function_or_class,
    is_part_of_annotation,
    is_rpar_token,
    is_simple_exponentiation,
    is_stub_body,
    is_stub_suite,
    is_tuple,
    is_tuple_containing_star,
    is_tuple_containing_walrus,
    is_type_ignore_comment,
    is_type_ignore_comment_string,
    is_vararg,
    is_walrus_assignment,
    is_yield,
    last_leaf,
    syms,
    whitespace,
    wrap_in_parentheses,
)
from black.numerics import normalize_numeric_literal
from black.strings import (
    LINE_BREAK_RE,
    STRING_PREFIX_CHARS,
    fix_multiline_docstring,
    get_string_prefix,
    has_triple_quotes,
    normalize_fstring_unicode_escape_sequences,
    normalize_string_prefix,
    normalize_string_quotes,
    normalize_unicode_escape_sequences,
    str_width,
)
from black.trans import (
    CannotTransform,
    StringMerger,
    StringParenStripper,
    StringParenWrapper,
    StringSplitter,
    Transformer,
)
from blib2to3.pgen2 import token
from blib2to3.pytree import Leaf, Node

# types
LeafID = int
LN = Union[Leaf, Node]


class CannotSplit(CannotTransform):
    """A readable split that fits the allotted line length is impossible."""


# This isn't a dataclass because @dataclass + Generic breaks mypyc.
# See also https://github.com/mypyc/mypyc/issues/827.
class LineGenerator(Visitor[Line]):
    """Generates reformatted Line objects.  Empty lines are not emitted.

    Note: destroys the tree it's visiting by mutating prefixes of its leaves
    in ways that will no longer stringify to valid Python code on the tree.
    """

    def __init__(self, mode: Mode, features: Collection[Feature]) -> None:
        self.mode = mode
        self.features = features
        self.current_line: Line
        self.__post_init__()

    def line(self, indent: int = 0) -> Iterator[Line]:
        """Generate a line.

        If the line is empty, only emit if it makes sense.
        If the line is too long, split it first and then generate.

        If any lines were generated, set up a new current_line.
        """
        if not self.current_line:
            self.current_line.depth += indent
            return  # Line is empty, don't emit. Creating a new one unnecessary.

        if len(self.current_line.leaves) == 1 and is_async_stmt_or_funcdef(
            self.current_line.leaves[0]
        ):
            # Special case for async def/for/with statements. `visit_async_stmt`
            # adds an `ASYNC` leaf then visits the child def/for/with statement
            # nodes. Line yields from those nodes shouldn't treat the former
            # `ASYNC` leaf as a complete line.
            return

        complete_line = self.current_line
        self.current_line = Line(mode=self.mode, depth=complete_line.depth + indent)
        yield complete_line

    def visit_default(self, node: LN) -> Iterator[Line]:
        """Default `visit_*()` implementation. Recurses to children of `node`."""
        if isinstance(node, Leaf):
            any_open_brackets = self.current_line.bracket_tracker.any_open_brackets()
            for comment in generate_comments(
                node, mode=self.mode, block_depth=self.current_line.depth
            ):
                if any_open_brackets:
                    # any comment within brackets is subject to splitting
                    self.current_line.append(comment)
                elif comment.type == token.COMMENT:
                    # regular trailing comment
                    self.current_line.append(comment)
                    yield from self.line()

                else:
                    # regular standalone comment
                    yield from self.line()

                    self.current_line.append(comment)
                    yield from self.line()

            if any_open_brackets:
                node.prefix = ""
            if node.type not in WHITESPACE:
                self.current_line.append(node)
        yield from super().visit_default(node)

    def visit_test(self, node: Node) -> Iterator[Line]:
        """Visit an `x if y else z` test"""

        already_parenthesized = (
            node.prev_sibling and node.prev_sibling.type == token.LPAR
        )
        # `# fmt: skip` on an opening bracket can hide the start of the expression,
        # as in `x = (  # fmt: skip` ... `) if c else d`. Outside of brackets, the
        # rest has to stay on the line of the hidden closing bracket, so it can't be
        # wrapped in parentheses.
        # The `if` part can itself be hidden by another `# fmt: skip`. The hidden
        # code is then replaced by a STANDALONE_COMMENT at the index of its first
        # node in the same parent, so a comment in `node.children[0]` hid this
        # node's own `if` or `else`, and `fmt_pass_converted_first_leaf` is that
        # keyword (detached from the tree, only its value is read).
        first = node.children[0]
        if isinstance(first, Leaf) and first.fmt_pass_converted_first_leaf:
            first = first.fmt_pass_converted_first_leaf
        follows_fmt_skip = (
            isinstance(first, Leaf)
            and first.value in {"if", "else"}
            and not self.current_line.bracket_tracker.any_open_brackets()
        )
        last = last_leaf(node)
        ends_with_fmt_skip = (
            last is not None
            and last.type == STANDALONE_COMMENT
            and last.fmt_pass_converted_first_leaf is not None
        )

        if not (already_parenthesized or follows_fmt_skip or ends_with_fmt_skip):
            # Similar to logic in wrap_in_parentheses
            lpar = Leaf(token.LPAR, "")
            rpar = Leaf(token.RPAR, "")
            prefix = node.prefix
            node.prefix = ""
            lpar.prefix = prefix
            node.insert_child(0, lpar)
            node.append_child(rpar)

        yield from self.visit_default(node)

    def visit_comparison(self, node: Node) -> Iterator[Line]:
        if Preview.remove_redundant_comparison_parentheses in self.mode:
            _normalize_comparison_operands(node, mode=self.mode, features=self.features)
        yield from self.visit_default(node)

    def visit_INDENT(self, node: Leaf) -> Iterator[Line]:
        """Increase indentation level, maybe yield a line."""
        # In blib2to3 INDENT never holds comments.
        yield from self.line(+1)
        yield from self.visit_default(node)

    def visit_DEDENT(self, node: Leaf) -> Iterator[Line]:
        """Decrease indentation level, maybe yield a line."""
        # The current line might still wait for trailing comments.  At DEDENT time
        # there won't be any (they would be prefixes on the preceding NEWLINE).
        # Emit the line then.
        yield from self.line()

        # While DEDENT has no value, its prefix may contain standalone comments
        # that belong to the current indentation level.  Get 'em.
        yield from self.visit_default(node)

        # Finally, emit the dedent.
        yield from self.line(-1)

    def visit_stmt(
        self, node: Node, keywords: set[str], parens: set[str]
    ) -> Iterator[Line]:
        """Visit a statement.

        This implementation is shared for `if`, `while`, `for`, `try`, `except`,
        `def`, `with`, `class`, `assert`, and assignments.

        The relevant Python language `keywords` for a given statement
        appear as NAME leaves within it. This method puts those on a
        separate line.

        `parens` holds a set of string leaf values immediately after which
        invisible parens should be put.
        """
        normalize_invisible_parens(
            node, parens_after=parens, mode=self.mode, features=self.features
        )
        for child in node.children:
            if is_name_token(child) and child.value in keywords:
                yield from self.line()

            yield from self.visit(child)

    def visit_dictsetmaker(self, node: Node) -> Iterator[Line]:
        if Preview.wrap_long_dict_values_in_parens in self.mode:
            for i, child in enumerate(node.children):
                if not child.prev_sibling or child.prev_sibling.type != token.COLON:
                    continue

                value_end = last_leaf(child)
                if (
                    value_end is not None
                    and value_end.type == STANDALONE_COMMENT
                    and child.next_sibling is not None
                    and child.next_sibling.type != token.COMMA
                ):
                    # `# fmt: skip` on the last line of the value also hid the comma,
                    # so a closing parenthesis would end up after the comma.
                    continue

                if not is_walrus_assignment(child):
                    maybe_make_parens_invisible_in_atom(
                        child,
                        parent=node,
                        mode=self.mode,
                        features=self.features,
                        remove_brackets_around_comma=False,
                    )

                key = node.children[i - 2]
                if max_delimiter_priority(child.children) > 0 or (
                    # Allow parens around the value if otherwise the key would split
                    key and max_delimiter_priority(key.children) > 0
                ):
                    # Parens made invisible above already wrap the value. Replacing
                    # them with new ones would drop the comments in their prefixes.
                    if not is_atom_with_invisible_parens(child):
                        wrap_in_parentheses(node, child, visible=False, index=i)

        yield from self.visit_default(node)

    def visit_funcdef(self, node: Node) -> Iterator[Line]:
        """Visit function definition."""
        yield from self.line()

        header = (
            ""
            if Preview.wrap_long_string_return_type in self.mode
            else str(self.current_line).removesuffix("\n")
        )

        # Remove redundant brackets around return type annotation.
        is_return_annotation = False
        for child in node.children:
            if child.type == token.RARROW:
                is_return_annotation = True
            elif is_return_annotation:
                if child.type == syms.atom and child.children[0].type == token.LPAR:
                    # The regression only hit values that would've been wrapped anyway
                    keep_single_as_written = False
                    if (
                        Preview.wrap_long_string_return_type not in self.mode
                        and len(child.children) == 3
                        and child.children[1].type == token.STRING
                    ):
                        inner = (
                            child.children[0].prefix + str(child.children[1]).strip()
                        )
                        candidate = (header + inner).split("\n", 1)[0]
                        keep_single_as_written = (
                            str_width(candidate) > self.mode.line_length
                        )
                    if (
                        maybe_make_parens_invisible_in_atom(
                            child,
                            parent=node,
                            mode=self.mode,
                            features=self.features,
                            remove_brackets_around_comma=False,
                        )
                        or keep_single_as_written
                    ):
                        wrap_in_parentheses(node, child, visible=keep_single_as_written)
                else:
                    wrap_in_parentheses(node, child, visible=False)
                is_return_annotation = False

            if Preview.wrap_long_string_return_type not in self.mode:
                lines = str(child).split("\n")
                if len(lines) > 1:
                    header = lines[-1]
                else:
                    header += lines[0]

        for child in node.children:
            yield from self.visit(child)

    def visit_match_case(self, node: Node) -> Iterator[Line]:
        """Visit either a match or case statement."""
        normalize_invisible_parens(
            node, parens_after=set(), mode=self.mode, features=self.features
        )

        yield from self.line()
        for child in node.children:
            yield from self.visit(child)

    def visit_suite(self, node: Node) -> Iterator[Line]:
        """Visit a suite."""
        if is_stub_suite(node):
            yield from self.visit(node.children[2])
        else:
            yield from self.visit_default(node)

    def visit_simple_stmt(self, node: Node) -> Iterator[Line]:
        """Visit a statement without nested statements."""
        prev_type: int | None = None
        for i, child in enumerate(node.children):
            if prev_type is None or prev_type == token.SEMI:
                if is_arith_like(child) or (
                    Preview.split_standalone_boolean_expressions in self.mode
                    and child.type in {syms.and_test, syms.or_test}
                ):
                    wrap_in_parentheses(node, child, visible=False, index=i)
                elif (
                    Preview.remove_redundant_top_level_parentheses in self.mode
                    and child.type == syms.atom
                    and not is_walrus_assignment(child)
                    and not _is_implicitly_concatenated_string(child)
                ):
                    maybe_make_parens_invisible_in_atom(
                        child,
                        parent=node,
                        mode=self.mode,
                        features=self.features,
                    )

                    if self.mode.is_ipynb and is_atom_with_invisible_parens(child):
                        # Keep one level if it could trigger an autocall with level 2 on
                        # Aka, name/dot chain followed by a RPAR or space
                        grandchild = child
                        while (
                            grandchild.children
                            and grandchild.children[0].type == token.LPAR
                        ):
                            grandchild = grandchild.children[1]
                        leaves = grandchild.leaves()
                        next_leaf = next(
                            (
                                leaf
                                for leaf in leaves
                                if leaf.type not in {token.NAME, token.DOT}
                            ),
                            None,
                        )
                        if not next_leaf or whitespace(
                            next_leaf, complex_subscript=False, mode=self.mode
                        ):
                            wrap_in_parentheses(node, child, visible=True, index=i)

            prev_type = child.type

        if node.parent and node.parent.type in STATEMENT:
            if is_parent_function_or_class(node) and is_stub_body(node):
                yield from self.visit_default(node)
            else:
                yield from self.line(+1)
                yield from self.visit_default(node)
                yield from self.line(-1)

        else:
            if node.parent and is_stub_suite(node.parent):
                node.prefix = ""
                yield from self.visit_default(node)
                return
            yield from self.line()
            yield from self.visit_default(node)

    def visit_async_stmt(self, node: Node) -> Iterator[Line]:
        """Visit `async def`, `async for`, `async with`."""
        yield from self.line()

        # Usually `ASYNC` and the statement. Visit every child: `# fmt: skip` on the
        # header turns `async` into a STANDALONE_COMMENT, and a comment-only
        # `# fmt: off` / `# fmt: on` block right before the statement adds a
        # STANDALONE_COMMENT in front of `async`.
        for child in node.children:
            yield from self.visit(child)

    def visit_decorators(self, node: Node) -> Iterator[Line]:
        """Visit decorators."""
        for child in node.children:
            yield from self.line()
            yield from self.visit(child)

    def visit_power(self, node: Node) -> Iterator[Line]:
        for idx, leaf in enumerate(node.children[:-1]):
            next_leaf = node.children[idx + 1]

            if not isinstance(leaf, Leaf):
                continue

            value = leaf.value.lower()
            if (
                leaf.type == token.NUMBER
                and next_leaf.type == syms.trailer
                # Ensure that we are in an attribute trailer
                and next_leaf.children[0].type == token.DOT
                # It shouldn't wrap hexadecimal, binary and octal literals
                and not value.startswith(("0x", "0b", "0o"))
                # It shouldn't wrap complex literals
                and "j" not in value
            ):
                wrap_in_parentheses(node, leaf)

        remove_generator_parens = (
            Preview.remove_redundant_generator_parentheses in self.mode
        )
        remove_subscript_parens = (
            Preview.remove_redundant_subscript_parentheses in self.mode
        )
        if remove_generator_parens or remove_subscript_parens:
            for child in node.children:
                if child.type == syms.trailer and len(child.children) == 3:
                    if (
                        remove_generator_parens
                        and is_lpar_token(child.children[0])
                        and child.children[1].type == syms.arglist
                        and is_generator(child.children[1].children[0])
                    ):
                        _remove_comma_after_only_item(child, self.mode)
                    if (
                        remove_generator_parens
                        and is_lpar_token(child.children[0])
                        and (
                            is_generator(child.children[1])
                            or _has_redundant_generator_parentheses(child.children[1])
                        )
                        and is_rpar_token(child.children[2])
                    ):
                        maybe_make_parens_invisible_in_atom(
                            child.children[1],
                            parent=child,
                            mode=self.mode,
                            features=self.features,
                            remove_generator_parens=True,
                        )
                        atom = child.children[1]
                        if is_atom_with_invisible_parens(atom) and not any(
                            "#" in leaf.prefix for leaf in atom.leaves()
                        ):
                            # Drop the now invisible parens so the generator splits
                            # the same way as one passed without parentheses.
                            atom.replace(atom.children[1])
                    elif (
                        remove_subscript_parens
                        and child.children[0].type == token.LSQB
                        and child.children[2].type == token.RSQB
                    ):
                        middle = child.children[1]
                        if middle.type == syms.subscriptlist:
                            for atom in middle.children:
                                unwrap_subscript_parens(
                                    atom, middle, self.mode, self.features
                                )
                        else:
                            unwrap_subscript_parens(
                                middle, child, self.mode, self.features
                            )

        remove_await_parens(node, mode=self.mode, features=self.features)

        yield from self.visit_default(node)

    def visit_SEMI(self, leaf: Leaf) -> Iterator[Line]:
        """Remove a semicolon and put the other statement on a separate line."""
        yield from self.line()

    def visit_ENDMARKER(self, leaf: Leaf) -> Iterator[Line]:
        """End of file. Process outstanding comments and end with a newline."""
        yield from self.visit_default(leaf)
        yield from self.line()

    def visit_STANDALONE_COMMENT(self, leaf: Leaf) -> Iterator[Line]:
        any_open_brackets = self.current_line.bracket_tracker.any_open_brackets()
        # Code hidden by a second `# fmt: skip` in the same statement stays on the
        # line where the previous hidden code ends, with its original spacing.
        continues_fmt_skip_line = False
        original_prefix = leaf.prefix
        if not any_open_brackets:
            continues_fmt_skip_line = _continues_fmt_skip_line(self.current_line, leaf)
            if not continues_fmt_skip_line:
                yield from self.line()
        # STANDALONE_COMMENT nodes created by our special handling in
        # normalize_fmt_off for comment-only blocks have fmt:off as the first
        # line and fmt:on as the last line (each directive on its own line,
        # not embedded in other text). These should be appended directly
        # without calling visit_default, which would process their prefix and
        # lose indentation. Normal STANDALONE_COMMENT nodes go through
        # visit_default.
        value = leaf.value
        # Not splitlines(): match list_comments() and treat non-newline separators
        # like form feeds as part of the same line.
        lines = LINE_BREAK_RE.split(value)
        is_fmt_off_block = (
            len(lines) >= 2
            and contains_fmt_directive(lines[0], self.mode, FMT_OFF)
            and contains_fmt_directive(lines[-1], self.mode, FMT_ON)
        )
        if is_fmt_off_block:
            is_after_invisible_lpar = (
                leaf.fmt_pass_converted_first_leaf is None
                and len(self.current_line.leaves) == 1
                and self.current_line.leaves[0].type == token.LPAR
                and not self.current_line.leaves[0].value
            )
            # This is a fmt:off/on block from normalize_fmt_off - we still need
            # to process any prefix comments (like markdown comments) but append
            # the fmt block itself directly to preserve its formatting

            # Only process prefix comments if there actually is a prefix with comments
            if leaf.prefix and any(
                line.strip().startswith("#")
                and not contains_fmt_directive(line.strip(), self.mode)
                for line in leaf.prefix.split("\n")
            ):
                for comment in generate_comments(leaf, mode=self.mode):
                    yield from self.line()
                    self.current_line.append(comment)
                    yield from self.line()
                # Clear the prefix since we've processed it as comments above
                leaf.prefix = ""

            self.current_line.append(leaf)
            if not any_open_brackets or is_after_invisible_lpar:
                yield from self.line()
        else:
            # Normal standalone comment - process through visit_default
            yield from self.visit_default(leaf)
            if continues_fmt_skip_line:
                leaf.prefix = original_prefix

    def visit_factor(self, node: Node) -> Iterator[Line]:
        """Force parentheses between a unary op and a binary power:

        -2 ** 8 -> -(2 ** 8)
        """
        # The operator is gone when a `# fmt: skip` on the operand's opening bracket
        # hides it and the operand goes on after the closing bracket, as in
        # `x = -(  # fmt: skip` ... `).y`.
        operand = node.children[-1]
        if (
            len(node.children) == 2
            and operand.type == syms.power
            and len(operand.children) == 3
            and operand.children[1].type == token.DOUBLESTAR
        ):
            lpar = Leaf(token.LPAR, "(")
            rpar = Leaf(token.RPAR, ")")
            index = operand.remove() or 0
            node.insert_child(index, Node(syms.atom, [lpar, operand, rpar]))
        yield from self.visit_default(node)

    def visit_tname(self, node: Node) -> Iterator[Line]:
        """
        Add potential parentheses around types in function parameter lists to be made
        into real parentheses in case the type hint is too long to fit on a line
        Examples:
        def foo(a: int, b: float = 7): ...

        ->

        def foo(a: (int), b: (float) = 7): ...
        """
        if len(node.children) == 3 and maybe_make_parens_invisible_in_atom(
            node.children[2], parent=node, mode=self.mode, features=self.features
        ):
            wrap_in_parentheses(node, node.children[2], visible=False)

        yield from self.visit_default(node)

    def visit_STRING(self, leaf: Leaf) -> Iterator[Line]:
        normalize_unicode_escape_sequences(leaf)

        if is_docstring(leaf) and not re.search(r"\\\s*\n", leaf.value):
            # We're ignoring docstrings with backslash newline escapes because changing
            # indentation of those changes the AST representation of the code.
            if self.mode.string_normalization:
                docstring = normalize_string_prefix(leaf.value, self.mode)
                # We handle string normalization at the end of this method, but since
                # what we do right now acts differently depending on quote style (ex.
                # see padding logic below), there's a possibility for unstable
                # formatting. To avoid a situation where this function formats a
                # docstring differently on the second pass, normalize it early.
                docstring = normalize_string_quotes(docstring)
            else:
                docstring = leaf.value
            prefix = get_string_prefix(docstring)
            docstring = docstring[len(prefix) :]  # Remove the prefix
            quote_char = docstring[0]
            # A natural way to remove the outer quotes is to do:
            #   docstring = docstring.strip(quote_char)
            # but that breaks on """""x""" (which is '""x').
            # So we actually need to remove the first character and the next two
            # characters but only if they are the same as the first.
            quote_len = 1 if docstring[1] != quote_char else 3
            docstring = docstring[quote_len:-quote_len]
            docstring_started_empty = not docstring
            indent = " " * 4 * self.current_line.depth

            if is_multiline_string(leaf):
                docstring = fix_multiline_docstring(docstring, indent)
            else:
                docstring = docstring.strip()

            has_trailing_backslash = False
            if docstring:
                # Add some padding if the docstring starts / ends with a quote mark.
                if docstring[0] == quote_char:
                    docstring = " " + docstring
                if docstring[-1] == quote_char:
                    docstring += " "
                if docstring[-1] == "\\":
                    backslash_count = len(docstring) - len(docstring.rstrip("\\"))
                    if backslash_count % 2:
                        # Odd number of tailing backslashes, add some padding to
                        # avoid escaping the closing string quote.
                        docstring += " "
                        has_trailing_backslash = True
            elif not docstring_started_empty:
                docstring = " "

            # We could enforce triple quotes at this point.
            quote = quote_char * quote_len

            # It's invalid to put closing single-character quotes on a new line.
            if quote_len == 3:
                # We need to find the length of the last line of the docstring
                # to find if we can add the closing quotes to the line without
                # exceeding the maximum line length.
                # If docstring is one line, we don't put the closing quotes on a
                # separate line because it looks ugly (#3320).
                # Match lines_with_leading_tabs_expanded(): str.splitlines() also breaks
                # on form feeds and other separators that aren't line breaks here.
                lines = LINE_BREAK_RE.split(docstring)
                last_line_length = (
                    len(lines[-1]) if docstring and not docstring.endswith("\n") else 0
                )

                # If adding closing quotes would cause the last line to exceed
                # the maximum line length, and the closing quote is not
                # prefixed by a newline then put a line break before
                # the closing quotes
                if (
                    len(lines) > 1
                    and last_line_length + quote_len > self.mode.line_length
                    and len(indent) + quote_len <= self.mode.line_length
                    and not has_trailing_backslash
                ):
                    if leaf.value[-1 - quote_len] == "\n":
                        leaf.value = prefix + quote + docstring + quote
                    else:
                        leaf.value = prefix + quote + docstring + "\n" + indent + quote
                else:
                    leaf.value = prefix + quote + docstring + quote
            else:
                leaf.value = prefix + quote + docstring + quote

        if self.mode.string_normalization and leaf.type == token.STRING:
            leaf.value = normalize_string_prefix(leaf.value, self.mode)
            leaf.value = normalize_string_quotes(leaf.value)
        yield from self.visit_default(leaf)

    def visit_NUMBER(self, leaf: Leaf) -> Iterator[Line]:
        normalize_numeric_literal(leaf)
        yield from self.visit_default(leaf)

    def visit_atom(self, node: Node) -> Iterator[Line]:
        """Visit any atom"""
        if (
            Preview.remove_redundant_generator_parentheses in self.mode
            and _has_redundant_generator_parentheses(node)
        ):
            maybe_make_parens_invisible_in_atom(
                node,
                parent=node.parent or node,
                mode=self.mode,
                features=self.features,
            )

        if (
            Preview.remove_redundant_list_parentheses in self.mode
            and _has_redundant_list_parentheses(node)
        ):
            maybe_make_parens_invisible_in_atom(
                node,
                parent=node.parent or node,
                mode=self.mode,
                features=self.features,
            )

        if len(node.children) == 3:
            first = node.children[0]
            last = node.children[-1]
            if (first.type == token.LSQB and last.type == token.RSQB) or (
                first.type == token.LBRACE and last.type == token.RBRACE
            ):
                # Lists or sets of one item
                _remove_comma_after_only_item(node, self.mode)
                maybe_make_parens_invisible_in_atom(
                    node.children[1],
                    parent=node,
                    mode=self.mode,
                    features=self.features,
                )

        yield from self.visit_default(node)

    def visit_fstring(self, node: Node) -> Iterator[Line]:
        # If the fstring was converted to a STANDALONE_COMMENT by
        # normalize_fmt_off (e.g. it was inside a # fmt: off block),
        # skip the fstring-to-string conversion and just visit normally.
        if any(child.type == STANDALONE_COMMENT for child in node.children):
            yield from self.visit_default(node)
            return
        normalize_fstring_unicode_escape_sequences(node)
        # currently we don't want to format and split f-strings at all.
        string_leaf = fstring_tstring_to_string(node)
        node.replace(string_leaf)
        if "\\" in string_leaf.value and any(
            "\\" in str(child)
            for child in node.children
            if child.type == syms.fstring_replacement_field
        ):
            # string normalization doesn't account for nested quotes,
            # causing breakages. skip normalization when nested quotes exist
            yield from self.visit_default(string_leaf)
            return
        yield from self.visit_STRING(string_leaf)

    def visit_tstring(self, node: Node) -> Iterator[Line]:
        # If the tstring was converted to a STANDALONE_COMMENT by
        # normalize_fmt_off, skip the conversion and just visit normally.
        if any(child.type == STANDALONE_COMMENT for child in node.children):
            yield from self.visit_default(node)
            return
        normalize_fstring_unicode_escape_sequences(node)
        # currently we don't want to format and split t-strings at all.
        string_leaf = fstring_tstring_to_string(node)
        node.replace(string_leaf)
        if "\\" in string_leaf.value and any(
            "\\" in str(child)
            for child in node.children
            if child.type == syms.tstring_replacement_field
        ):
            # string normalization doesn't account for nested quotes,
            # causing breakages. skip normalization when nested quotes exist
            yield from self.visit_default(string_leaf)
            return
        yield from self.visit_STRING(string_leaf)

        # TODO: Uncomment Implementation to format f-string children
        # fstring_start = node.children[0]
        # fstring_end = node.children[-1]
        # assert isinstance(fstring_start, Leaf)
        # assert isinstance(fstring_end, Leaf)

        # quote_char = fstring_end.value[0]
        # quote_idx = fstring_start.value.index(quote_char)
        # prefix, quote = (
        #     fstring_start.value[:quote_idx],
        #     fstring_start.value[quote_idx:]
        # )

        # if not is_docstring(node, self.mode):
        #     prefix = normalize_string_prefix(prefix, self.mode)

        # assert quote == fstring_end.value

        # is_raw_fstring = "r" in prefix or "R" in prefix
        # middles = [
        #     leaf
        #     for leaf in node.leaves()
        #     if leaf.type == token.FSTRING_MIDDLE
        # ]

        # if self.mode.string_normalization:
        #     middles, quote = normalize_fstring_quotes(quote, middles, is_raw_fstring)

        # fstring_start.value = prefix + quote
        # fstring_end.value = quote

        # yield from self.visit_default(node)

    def visit_comp_for(self, node: Node) -> Iterator[Line]:
        if (
            Preview.remove_redundant_unpacking_parentheses in self.mode
            and len(node.children) > 1
        ):
            _normalize_unpacking_targets(
                node.children[1], mode=self.mode, features=self.features
            )
        if Preview.wrap_comprehension_in in self.mode:
            for index, child in enumerate(node.children):
                if (
                    not isinstance(child.prev_sibling, Leaf)
                    or not child.prev_sibling.value == "in"
                ):
                    continue

                # Don't touch parentheses that are required if there are comments
                if _comprehension_iterable_needs_parens(child) and any(
                    "#" in leaf.prefix for leaf in child.leaves()
                ):
                    continue

                # Always try to remove all levels of parens
                maybe_make_parens_invisible_in_atom(
                    child, parent=node, mode=self.mode, features=self.features
                )

                # Don't force anything if comments are present
                if any("#" in leaf.prefix for leaf in child.leaves()):
                    continue

                unwrapped = False
                while (
                    len(child.children) == 3
                    and is_lpar_token(child.children[0])
                    and is_rpar_token(child.children[-1])
                ):
                    unwrapped = True
                    child = child.children[1]

                max_delimiter = max_delimiter_priority(child.children)

                # Keep 1 level of invisible parens so it can be wrapped if too long
                wrap_in_parentheses(
                    node,
                    child,
                    visible=(
                        # Keep one level to avoid syntax errors
                        _is_required_comprehension_iterable(child)
                        # Keep as-written if it's a non-simple name (has delimiters)
                        or (unwrapped and max_delimiter > DOT_PRIORITY)
                    ),
                    index=index,
                )

        yield from self.visit_default(node)

    def visit_old_comp_for(self, node: Node) -> Iterator[Line]:
        yield from self.visit_comp_for(node)

    def __post_init__(self) -> None:
        """You are in a twisty little maze of passages."""
        self.current_line = Line(mode=self.mode)

        v = self.visit_stmt
        Ø: set[str] = set()
        self.visit_assert_stmt = partial(v, keywords={"assert"}, parens={"assert", ","})
        self.visit_if_stmt = partial(
            v, keywords={"if", "else", "elif"}, parens={"if", "elif"}
        )
        self.visit_while_stmt = partial(v, keywords={"while", "else"}, parens={"while"})
        self.visit_for_stmt = partial(v, keywords={"for", "else"}, parens={"for", "in"})
        self.visit_try_stmt = partial(
            v, keywords={"try", "except", "else", "finally"}, parens=Ø
        )
        self.visit_except_clause = partial(v, keywords={"except"}, parens={"except"})
        self.visit_with_stmt = partial(v, keywords={"with"}, parens={"with"})
        self.visit_classdef = partial(v, keywords={"class"}, parens=Ø)

        self.visit_expr_stmt = partial(v, keywords=Ø, parens=ASSIGNMENTS)
        self.visit_return_stmt = partial(v, keywords={"return"}, parens={"return"})
        self.visit_yield_expr = partial(
            v,
            keywords=Ø,
            parens=(
                {"yield"} if Preview.parenthesize_tuple_in_yield in self.mode else Ø
            ),
        )
        self.visit_import_from = partial(v, keywords=Ø, parens={"import"})
        self.visit_del_stmt = partial(v, keywords=Ø, parens={"del"})
        self.visit_async_funcdef = self.visit_async_stmt
        self.visit_decorated = self.visit_decorators

        # PEP 634
        self.visit_match_stmt = self.visit_match_case
        self.visit_case_block = self.visit_match_case
        self.visit_guard = partial(v, keywords=Ø, parens={"if"})


def transform_line(
    line: Line,
    mode: Mode,
    features: Collection[Feature] = (),
    *,
    line_str: str = "",
) -> Iterator[Line]:
    """Transform a `line`, potentially splitting it into many lines.

    They should fit in the allotted `line_length` but might not be able to.

    `features` are syntactical features that may be used in the output.

    `line_str` is `line_to_string(line)` if the caller already computed it.
    """
    if line.is_comment:
        yield line
        return

    if (
        Preview.keep_long_single_imports in mode
        and line.is_import
        and is_empty_rpar(line.leaves[-1])
        and not any(line.comments.values())
        and not line.contains_standalone_comments()
        and not any(leaf.type == token.COMMA for leaf in line.leaves)
    ):
        yield line
        return

    if not line_str:
        line_str = line_to_string(line)

    ll = mode.line_length
    sn = mode.string_normalization
    string_merge = StringMerger(ll, sn)
    string_paren_strip = StringParenStripper(ll, sn)
    string_split = StringSplitter(ll, sn)
    string_paren_wrap = StringParenWrapper(ll, sn)

    transformers: list[Transformer]
    if (
        not line.contains_uncollapsable_type_comments()
        and not line.should_split_rhs
        and not line.magic_trailing_comma
        and (
            is_line_short_enough(line, mode=mode, line_str=line_str)
            or line.contains_unsplittable_type_ignore()
        )
        and not (line.inside_brackets and line.contains_standalone_comments())
        and not line.contains_implicit_multiline_string_with_comments()
        and not (
            Preview.split_implicit_string_concatenations_at_newlines in mode
            and any(_implicit_concat_split_points(line))
        )
    ):
        # Only apply basic string preprocessing, since lines shouldn't be split here.
        if Preview.string_processing in mode:
            transformers = [string_merge, string_paren_strip]
        else:
            transformers = []
    elif line.is_def and not should_split_funcdef_with_rhs(line, mode):
        transformers = [left_hand_split]
    else:

        if Preview.string_processing in mode:
            if line.inside_brackets:
                transformers = [
                    string_merge,
                    string_paren_strip,
                    string_split,
                    delimiter_split,
                    type_ignore_comment_split,
                    standalone_comment_split,
                    string_paren_wrap,
                    right_hand_split_with_omits,
                ]
                if _is_implicit_concatenation_value(line):
                    # Wrap the whole concatenation in parens instead of
                    # splitting it apart first (#3855).
                    transformers.remove(string_paren_wrap)
                    transformers.insert(3, string_paren_wrap)
            else:
                transformers = [
                    string_merge,
                    string_paren_strip,
                    string_split,
                    string_paren_wrap,
                    right_hand_split_with_omits,
                ]
        else:
            if line.inside_brackets:
                transformers = [
                    delimiter_split,
                    type_ignore_comment_split,
                    standalone_comment_split,
                    right_hand_split_with_omits,
                ]
                if Preview.split_implicit_string_concatenations_at_newlines in mode:
                    transformers.insert(0, string_concat_split)
            else:
                transformers = [right_hand_split_with_omits]

    for transform in transformers:
        # We are accumulating lines in `result` because we might want to abort
        # mission and return the original line in the end, or attempt a different
        # split altogether.
        try:
            result = run_transformer(line, transform, mode, features, line_str=line_str)
        except CannotTransform:
            continue
        else:
            yield from result
            break

    else:
        # A leftover standalone comment would render inline and break the
        # second pass with a parse error (#4296). Force a split so the
        # output is at least valid Python.
        if line.contains_standalone_comments():
            yield from _force_standalone_comment_split(line)
        # Python only recognizes the first `# type: ignore` on a physical line, so
        # rendering the line as is would drop the others.
        elif _hugging_merges_type_ignores(line, line.leaves):
            yield from _split_after_comments(line)
        else:
            yield line


def _is_implicit_concatenation_value(line: Line) -> bool:
    """Is `line` something like `a=STRING STRING`, where the only delimiters are
    between the implicitly concatenated strings?"""
    if line.leaves[0].type == token.STRING:
        return False

    exclude = set()
    if line.leaves[-1].type == token.COMMA:
        exclude.add(id(line.leaves[-1]))
    try:
        max_priority = line.bracket_tracker.max_delimiter_priority(exclude=exclude)
    except ValueError:
        return False

    return max_priority == STRING_PRIORITY


def should_split_funcdef_with_rhs(line: Line, mode: Mode) -> bool:
    """If a funcdef has a magic trailing comma in the return type, then we should first
    split the line with rhs to respect the comma.
    """
    return_type_leaves: list[Leaf] = []
    in_return_type = False

    for leaf in line.leaves:
        if leaf.type == token.COLON:
            in_return_type = False
        if in_return_type:
            return_type_leaves.append(leaf)
        if leaf.type == token.RARROW:
            in_return_type = True

    # using `bracket_split_build_line` will mess with whitespace, so we duplicate a
    # couple lines from it.
    result = Line(mode=line.mode, depth=line.depth)
    leaves_to_track = get_leaves_inside_matching_brackets(return_type_leaves)
    for leaf in return_type_leaves:
        result.append(
            leaf,
            preformatted=True,
            track_bracket=id(leaf) in leaves_to_track,
        )

    if result.magic_trailing_comma is not None:
        return True

    first_visible_return_leaf = next(
        (leaf for leaf in return_type_leaves if leaf.value), None
    )

    return (
        Preview.string_processing in mode
        or Preview.wrap_long_string_return_type not in mode
    ) and (
        first_visible_return_leaf is not None
        and first_visible_return_leaf.type == token.STRING
        and not is_line_short_enough(result, mode=mode)
    )


class _BracketSplitComponent(Enum):
    head = auto()
    body = auto()
    tail = auto()


def left_hand_split(
    line: Line, _features: Collection[Feature], mode: Mode
) -> Iterator[Line]:
    """Split line into many lines, starting with the first matching bracket pair.

    Note: this usually looks weird, only use this for function definitions.
    Prefer RHS otherwise.  This is why this function is not symmetrical with
    :func:`right_hand_split` which also handles optional parentheses.
    """
    type_params_index = 2
    if (
        Preview.split_async_function_arguments_before_type_parameters in mode
        and line.leaves[0].type == token.ASYNC
    ):
        type_params_index += 1
    for leaf_type in [token.LPAR, token.LSQB]:
        tail_leaves: list[Leaf] = []
        body_leaves: list[Leaf] = []
        head_leaves: list[Leaf] = []
        current_leaves = head_leaves
        matching_bracket: Leaf | None = None
        depth = 0
        for index, leaf in enumerate(line.leaves):
            if index == type_params_index and leaf.type == token.LSQB:
                # Skip parentheses inside the type parameters when looking for
                # the function's argument list.
                depth += 1
            elif depth > 0:
                if leaf.type == token.LSQB:
                    depth += 1
                elif leaf.type == token.RSQB:
                    depth -= 1
            if (
                current_leaves is body_leaves
                and leaf.type in CLOSING_BRACKETS
                and leaf.opening_bracket is matching_bracket
                and isinstance(matching_bracket, Leaf)
                # If the code is still on LPAR and we are inside a type
                # param, ignore the match since this is searching
                # for the function arguments
                and not (leaf_type == token.LPAR and depth > 0)
            ):
                ensure_visible(leaf)
                ensure_visible(matching_bracket)
                current_leaves = tail_leaves if body_leaves else head_leaves
            current_leaves.append(leaf)
            if current_leaves is head_leaves:
                if leaf.type == leaf_type and (
                    not (leaf_type == token.LPAR and depth > 0)
                ):
                    matching_bracket = leaf
                    current_leaves = body_leaves
        if matching_bracket and tail_leaves:
            break
    if not matching_bracket or not tail_leaves:
        raise CannotSplit("No brackets found")

    head = bracket_split_build_line(
        head_leaves, line, matching_bracket, component=_BracketSplitComponent.head
    )
    body = bracket_split_build_line(
        body_leaves, line, matching_bracket, component=_BracketSplitComponent.body
    )
    tail = bracket_split_build_line(
        tail_leaves, line, matching_bracket, component=_BracketSplitComponent.tail
    )
    bracket_split_succeeded_or_raise(head, body, tail)
    for result in (head, body, tail):
        if result:
            yield result


def right_hand_split(
    line: Line,
    mode: Mode,
    features: Collection[Feature] = (),
    omit: Collection[LeafID] = (),
) -> Iterator[Line]:
    """Split line into many lines, starting with the last matching bracket pair.

    If the split was by optional parentheses, attempt splitting without them, too.
    `omit` is a collection of closing bracket IDs that shouldn't be considered for
    this split.

    Note: running this function modifies `bracket_depth` on the leaves of `line`.
    """
    rhs_result = _first_right_hand_split(line, omit=omit)
    yield from _maybe_split_omitting_optional_parens(
        rhs_result, line, mode, features=features, omit=omit
    )


def right_hand_split_with_omits(
    line: Line, features: Collection[Feature], mode: Mode
) -> Iterator[Line]:
    """Wraps calls to `right_hand_split`.

    The calls increasingly `omit` right-hand trailers (bracket pairs with
    content), meaning the trailers get glued together to split on another
    bracket pair instead.
    """
    fallback_omit: set[LeafID] | None = None
    first_lines: list[Line] | None = None

    prefix_lengths: dict[LeafID, int] = {}
    curr_len = 4 * line.depth
    for leaf in line.leaves:
        prefix_lengths[id(leaf)] = curr_len
        curr_len += len(leaf.prefix) + len(leaf.value)

    for omit in generate_trailers_to_omit(line, mode.line_length):
        if omit:
            target_opening: Leaf | None = None
            for leaf in reversed(line.leaves):
                if leaf.type in CLOSING_BRACKETS and id(leaf) not in omit:
                    target_opening = leaf.opening_bracket
                    break
            # If the candidate split point is a concrete bracket whose prefix length
            # from the start of the line already exceeds line_length, the head line
            # is mathematically guaranteed to exceed line_length as well.
            if (
                target_opening is not None
                and target_opening.value
                and prefix_lengths.get(id(target_opening), 0) > mode.line_length
            ):
                continue

        lines = list(right_hand_split(line, mode, features, omit=omit))
        if first_lines is None and not omit:
            first_lines = lines
        # Note: this check is only able to figure out if the first line of the
        # *current* transformation fits in the line length.  This is true only
        # for simple cases.  All others require running more transforms via
        # `transform_line()`.  This check doesn't know if those would succeed.
        if is_line_short_enough(lines[0], mode=mode) or (
            omit
            and (
                _over_length_only_due_to_bracket_comment(lines[0], mode)
                if Preview.keep_trailers_on_bracket_comment_overflow in mode
                else _over_length_only_due_to_subscript_comment(lines[0], mode)
            )
        ):
            if (
                Preview.fix_magic_trailing_comma_trailer_split in mode
                and line.magic_trailing_comma
                and lines[0].magic_trailing_comma
            ):
                # The head still has to explode on its magic trailing comma, so
                # splitting this trailer too is wasted. Prefer a later omit that
                # splits on the magic trailing comma's own brackets.
                if fallback_omit is None:
                    fallback_omit = set(omit)
                continue
            yield from lines
            return

    if fallback_omit is not None:
        yield from right_hand_split(line, mode, features=features, omit=fallback_omit)
        return

    # All splits failed, best effort split with no omits.
    # This mostly happens to multiline strings that are by definition
    # reported as not fitting a single line, as well as lines that contain
    # trailing commas (those have to be exploded).
    if first_lines is not None:
        yield from first_lines
    else:
        yield from right_hand_split(line, mode, features=features)


def _first_right_hand_split(
    line: Line,
    omit: Collection[LeafID] = (),
) -> RHSResult:
    """Split the line into head, body, tail starting with the last bracket pair.

    Note: this function should not have side effects. It's relied upon by
    _maybe_split_omitting_optional_parens to get an opinion whether to prefer
    splitting on the right side of an assignment statement.
    """
    tail_leaves: list[Leaf] = []
    body_leaves: list[Leaf] = []
    head_leaves: list[Leaf] = []
    current_leaves = tail_leaves
    opening_bracket: Leaf | None = None
    closing_bracket: Leaf | None = None
    for leaf in reversed(line.leaves):
        if current_leaves is body_leaves:
            if leaf is opening_bracket:
                current_leaves = head_leaves if body_leaves else tail_leaves
        current_leaves.append(leaf)
        if current_leaves is tail_leaves:
            if leaf.type in CLOSING_BRACKETS and id(leaf) not in omit:
                opening_bracket = leaf.opening_bracket
                closing_bracket = leaf
                current_leaves = body_leaves
    if not (opening_bracket and closing_bracket and head_leaves):
        # If there is no opening or closing_bracket that means the split failed and
        # all content is in the tail.  Otherwise, if `head_leaves` are empty, it means
        # the matching `opening_bracket` wasn't available on `line` anymore.
        raise CannotSplit("No brackets found")

    tail_leaves.reverse()
    body_leaves.reverse()
    head_leaves.reverse()

    body: Line | None = None
    if (
        Preview.hug_parens_with_braces_and_square_brackets in line.mode
        and tail_leaves[0].value
        and tail_leaves[0].opening_bracket is head_leaves[-1]
    ):
        inner_body_leaves = list(body_leaves)
        hugged_opening_leaves: list[Leaf] = []
        hugged_closing_leaves: list[Leaf] = []
        is_unpacking = body_leaves[0].type in [token.STAR, token.DOUBLESTAR]
        unpacking_offset: int = 1 if is_unpacking else 0
        while (
            len(inner_body_leaves) >= 2 + unpacking_offset
            and inner_body_leaves[-1].type in CLOSING_BRACKETS
            and inner_body_leaves[-1].opening_bracket
            is inner_body_leaves[unpacking_offset]
            # Hugging invisible parentheses drops them. Keep them around
            # implicitly concatenated strings, which would otherwise look like
            # a missing comma.
            and not (
                not inner_body_leaves[unpacking_offset].value
                and _is_implicitly_concatenated_string(
                    inner_body_leaves[unpacking_offset].parent
                )
            )
        ):
            if unpacking_offset:
                hugged_opening_leaves.append(inner_body_leaves.pop(0))
                unpacking_offset = 0
            hugged_opening_leaves.append(inner_body_leaves.pop(0))
            hugged_closing_leaves.insert(0, inner_body_leaves.pop())

        if hugged_opening_leaves and inner_body_leaves:
            inner_body = bracket_split_build_line(
                inner_body_leaves,
                line,
                hugged_opening_leaves[-1],
                component=_BracketSplitComponent.body,
            )
            if (
                line.mode.magic_trailing_comma
                and inner_body_leaves[-1].type == token.COMMA
            ):
                should_hug = True
            else:
                line_length = line.mode.line_length - sum(
                    len(str(leaf))
                    for leaf in hugged_opening_leaves + hugged_closing_leaves
                )
                if (
                    is_line_short_enough(
                        inner_body, mode=replace(line.mode, line_length=line_length)
                    )
                    and not inner_body.contains_magic_trailing_comma()
                ):
                    # Do not hug if it fits on a single line.
                    should_hug = False
                else:
                    should_hug = True
            if should_hug and (
                _hugging_merges_type_ignores(line, head_leaves, hugged_opening_leaves)
                or _hugging_merges_type_ignores(
                    line, hugged_closing_leaves, tail_leaves
                )
            ):
                # Hugging joins these leaves onto one physical line, and their
                # trailing comments come along. `type: ignore` is recorded per
                # line by the AST, so two of them landing on the same line would
                # drop one and make the output non-equivalent.
                should_hug = False
            if should_hug:
                body_leaves = inner_body_leaves
                head_leaves.extend(hugged_opening_leaves)
                tail_leaves = hugged_closing_leaves + tail_leaves
                body = inner_body  # No need to re-calculate the body again later.

    head = bracket_split_build_line(
        head_leaves, line, opening_bracket, component=_BracketSplitComponent.head
    )
    if body is None:
        body = bracket_split_build_line(
            body_leaves, line, opening_bracket, component=_BracketSplitComponent.body
        )
    tail = bracket_split_build_line(
        tail_leaves, line, opening_bracket, component=_BracketSplitComponent.tail
    )
    bracket_split_succeeded_or_raise(head, body, tail)
    return RHSResult(head, body, tail, opening_bracket, closing_bracket)


def _maybe_split_omitting_optional_parens(
    rhs: RHSResult,
    line: Line,
    mode: Mode,
    features: Collection[Feature] = (),
    omit: Collection[LeafID] = (),
) -> Iterator[Line]:
    split_symmetric_collection_binops = (
        Preview.symmetric_collection_operations in mode
        and rhs.opening_bracket.type == token.LPAR
        and not rhs.opening_bracket.value
        and rhs.closing_bracket.type == token.RPAR
        and not rhs.closing_bracket.value
        and is_symmetric_collection_binop(rhs.body, mode.line_length)
    )
    if (
        Feature.FORCE_OPTIONAL_PARENTHESES not in features
        # the opening bracket is an optional paren
        and rhs.opening_bracket.type == token.LPAR
        and not rhs.opening_bracket.value
        # the closing bracket is an optional paren
        and rhs.closing_bracket.type == token.RPAR
        and not rhs.closing_bracket.value
        # it's not an import (optional parens are the only thing we can split on
        # in this case; attempting a split without them is a waste of time)
        and not line.is_import
        # and we can actually remove the parens
        and can_omit_invisible_parens(rhs, mode.line_length, mode)
    ):
        omit = {id(rhs.closing_bracket), *omit}
        try:
            # The RHSResult Omitting Optional Parens.
            rhs_oop = _first_right_hand_split(line, omit=omit)
            if _prefer_split_rhs_oop_over_rhs(rhs_oop, rhs, mode):
                yield from _maybe_split_omitting_optional_parens(
                    rhs_oop, line, mode, features=features, omit=omit
                )
                return
            elif Preview.avoid_parens_for_unbreakable_rhs_in_assignments in mode:
                raise CannotSplit(
                    "Alternative split not preferred, falling back to original RHS"
                )

        except CannotSplit as e:
            # For chained assignments we want to use the previous successful split
            if line.is_chained_assignment:
                pass

            elif (
                not can_be_split(rhs.body)
                and not is_line_short_enough(rhs.body, mode=mode)
                and not (
                    Preview.wrap_long_dict_values_in_parens in mode
                    and rhs.opening_bracket.parent
                    and rhs.opening_bracket.parent.parent
                    and rhs.opening_bracket.parent.parent.type == syms.dictsetmaker
                )
                and not (
                    rhs.opening_bracket.parent
                    and rhs.opening_bracket.parent.parent
                    and rhs.opening_bracket.parent.parent.type == syms.case_block
                )
            ):
                raise CannotSplit(
                    "Splitting failed, body is still too long and can't be split."
                ) from e

            elif (
                rhs.head.contains_multiline_strings()
                or rhs.tail.contains_multiline_strings()
            ):
                raise CannotSplit(
                    "The current optional pair of parentheses is bound to fail to"
                    " satisfy the splitting algorithm because the head or the tail"
                    " contains multiline strings which by definition never fit one"
                    " line."
                ) from e

    ensure_visible(rhs.opening_bracket)
    ensure_visible(rhs.closing_bracket)
    if split_symmetric_collection_binops:
        rhs.body.should_split_rhs = True
    for result in (rhs.head, rhs.body, rhs.tail):
        if result:
            yield result


def _is_awaited_value_of_tuple_target(rhs: RHSResult) -> bool:
    """
    Returns whether the split is at the invisible parens in `a, b = await (c)`.

    Targets that start or end with a nested one, like `(a, b), c`, don't count: Black
    can split those inside the nested target, which can leave no magic trailing comma,
    so code that is already formatted would change.
    """
    head = rhs.head.leaves
    if rhs.opening_bracket.value or len(head) < 2 or head[-2].type != token.AWAIT:
        return False
    equals = [index for index, leaf in enumerate(head) if leaf.type == token.EQUAL]
    if len(equals) != 1:
        return False
    # only the parens around the whole value come before `await`
    value = head[equals[0] + 1 :]
    if any(leaf.type not in {token.LPAR, token.AWAIT} for leaf in value):
        return False
    target = head[0].parent
    if target is None or not is_atom_with_invisible_parens(target):
        return False
    elements = target.children[1]
    if not elements.children:
        return False
    first_leaf = first_leaf_of(elements)
    starts_with_bracket = first_leaf is not None and first_leaf.type in OPENING_BRACKETS
    ends_with_nested_target = elements.children[-1].type == syms.atom
    return not starts_with_bracket and not ends_with_nested_target


def _prefer_split_rhs_oop_over_rhs(
    rhs_oop: RHSResult, rhs: RHSResult, mode: Mode
) -> bool:
    """
    Returns whether we should prefer the result from a split omitting optional parens
    (rhs_oop) over the original (rhs).
    """
    # Omitting the optional parens would merge several `type: ignore`s onto one line.
    # Contents of the head's brackets don't count, they can still be split. Neither does
    # the tail after its first line, or all of it if these parens are in it.
    if all(leaf is not rhs.opening_bracket for leaf in rhs_oop.tail.leaves):
        # What's between the head's brackets stays on one line, even if all are split
        head_lines: list[list[Leaf]] = [[]]
        skip_until: Leaf | None = None
        for leaf in reversed(rhs_oop.head.leaves):
            if skip_until is not None:
                if leaf is not skip_until:
                    continue
                skip_until = None
                head_lines.append([])
            head_lines[-1].append(leaf)
            # Empty brackets can't be split, unless there's a comment in them. That
            # isn't checked for the last brackets, to keep already formatted code as is.
            if leaf.type in CLOSING_BRACKETS and (
                leaf.prev_sibling is not leaf.opening_bracket
                or (
                    len(head_lines) > 1
                    and leaf.opening_bracket is not None
                    and rhs_oop.head.comments_after(leaf.opening_bracket)
                )
            ):
                skip_until = leaf.opening_bracket
        first_tail_line: list[Leaf] = []
        for leaf in rhs_oop.tail.leaves:
            first_tail_line.append(leaf)
            if (
                leaf.type in OPENING_BRACKETS
                and leaf.next_sibling is not None
                and leaf.next_sibling.type not in CLOSING_BRACKETS
            ):
                break
        if any(
            _hugging_merges_type_ignores(rhs_oop.head, head_line)
            for head_line in head_lines
        ) or _hugging_merges_type_ignores(rhs_oop.tail, first_tail_line):
            return False

    # contains unsplittable type ignore
    if (
        rhs_oop.head.contains_unsplittable_type_ignore()
        or rhs_oop.body.contains_unsplittable_type_ignore()
        or rhs_oop.tail.contains_unsplittable_type_ignore()
    ):
        return True

    # Retain optional parens around dictionary values
    if (
        Preview.wrap_long_dict_values_in_parens in mode
        and rhs.opening_bracket.parent
        and rhs.opening_bracket.parent.parent
        and rhs.opening_bracket.parent.parent.type == syms.dictsetmaker
        and rhs.body.bracket_tracker.delimiters
    ):
        return (
            # Unless the split is inside the key
            any(leaf.type == token.COLON for leaf in rhs_oop.tail.leaves)
            # Or if it would need splitting with parens and not without
            or (
                is_line_short_enough(rhs_oop.body, mode=mode)
                and not is_line_short_enough(rhs.body, mode=mode)
            )
        )

    # the split is right after `=`
    before_opening_bracket = rhs.head.leaves[:-1]
    if _is_awaited_value_of_tuple_target(rhs):
        # Treat the invisible parens left from `a, b = await (c)` like the ones around
        # the whole right-hand side, so that the invisible parens around the target
        # aren't used for the split instead.
        while before_opening_bracket[-1].type != token.EQUAL:
            before_opening_bracket = before_opening_bracket[:-1]
    if (
        Preview.remove_redundant_list_parentheses in mode
        and rhs.opening_bracket.parent is not None
        and _has_redundant_list_parentheses(rhs.opening_bracket.parent)
    ):
        # Skip optional parens that were already omitted, like the ones around the
        # right-hand side of `x = ([...]).method()` once the redundant parens around
        # the list are invisible too, so that the split is treated the same as when
        # the list had no parens.
        while (
            before_opening_bracket
            and before_opening_bracket[-1].type == token.LPAR
            and not before_opening_bracket[-1].value
        ):
            before_opening_bracket = before_opening_bracket[:-1]
    if not (before_opening_bracket and before_opening_bracket[-1].type == token.EQUAL):
        # Unless omitting them would make the assignment head overlong
        if (
            Preview.parenthesize_expressions_with_comments in mode
            and is_line_short_enough(rhs.head, mode=mode)
            and not is_line_short_enough(rhs_oop.head, mode=mode)
            # Comments force-split the body, so the head cannot be shortened
            and rhs_oop.body.contains_standalone_comments()
            and not rhs_oop.head.comments
            # The split machinery can still try an earlier split point
            and not any(leaf.type in CLOSING_BRACKETS for leaf in rhs_oop.head.leaves)
        ):
            return False
        return True

    # the left side of assignment contains brackets
    if not any(leaf.type in BRACKETS for leaf in rhs.head.leaves[:-1]):
        return True

    # the left side of assignment is short enough (the -1 is for the ending optional
    # paren)
    if not is_line_short_enough(
        rhs.head, mode=replace(mode, line_length=mode.line_length - 1)
    ):
        return True

    # the left side of assignment won't explode further because of magic trailing comma
    if rhs.head.magic_trailing_comma is not None:
        return True

    # If we have multiple targets, we prefer more `=`s on the head vs pushing them to
    # the body
    rhs_head_equal_count = [leaf.type for leaf in rhs.head.leaves].count(token.EQUAL)
    rhs_oop_head_equal_count = [leaf.type for leaf in rhs_oop.head.leaves].count(
        token.EQUAL
    )
    if rhs_head_equal_count > 1 and rhs_head_equal_count > rhs_oop_head_equal_count:
        return False

    oop_head_mode = mode
    if _is_awaited_value_of_tuple_target(rhs_oop):
        # leave room for the paren after `await`, which is still invisible
        oop_head_mode = replace(mode, line_length=mode.line_length - 1)

    has_closing_bracket_after_assign = False
    for leaf in reversed(rhs_oop.head.leaves):
        if leaf.type == token.EQUAL:
            break
        if leaf.type in CLOSING_BRACKETS:
            has_closing_bracket_after_assign = True
            break
    return (
        # contains matching brackets after the `=` (done by checking there is a
        # closing bracket)
        has_closing_bracket_after_assign
        or (
            # the split is actually from inside the optional parens (done by checking
            # the first line still contains the `=`)
            any(leaf.type == token.EQUAL for leaf in rhs_oop.head.leaves)
            # the first line is short enough
            and is_line_short_enough(rhs_oop.head, mode=oop_head_mode)
        )
    )


def bracket_split_succeeded_or_raise(head: Line, body: Line, tail: Line) -> None:
    """Raise :exc:`CannotSplit` if the last left- or right-hand split failed.

    Do nothing otherwise.

    A left- or right-hand split is based on a pair of brackets. Content before
    (and including) the opening bracket is left on one line, content inside the
    brackets is put on a separate line, and finally content starting with and
    following the closing bracket is put on a separate line.

    Those are called `head`, `body`, and `tail`, respectively. If the split
    produced the same line (all content in `head`) or ended up with an empty `body`
    and the `tail` is just the closing bracket, then it's considered failed.
    """
    tail_len = len(str(tail).strip())
    if not body:
        if tail_len == 0:
            raise CannotSplit("Splitting brackets produced the same line")

        elif tail_len < 3:
            raise CannotSplit(
                f"Splitting brackets on an empty body to save {tail_len} characters is"
                " not worth it"
            )


def _ensure_trailing_comma(
    leaves: list[Leaf], original: Line, opening_bracket: Leaf
) -> bool:
    if not leaves:
        return False
    # Ensure a trailing comma for imports
    if original.is_import:
        return True
    # ...and standalone function arguments
    if not original.is_def:
        return False
    if opening_bracket.value != "(":
        return False
    # Don't add commas if we already have any commas
    if any(
        leaf.type == token.COMMA and not is_part_of_annotation(leaf) for leaf in leaves
    ):
        return False

    # Find a leaf with a parent (comments don't have parents)
    leaf_with_parent = next((leaf for leaf in leaves if leaf.parent), None)
    if leaf_with_parent is None:
        return True
    # Don't add commas inside parenthesized return annotations
    if get_annotation_type(leaf_with_parent) == "return":
        return False
    # Don't add commas inside PEP 604 unions
    if (
        leaf_with_parent.parent
        and leaf_with_parent.parent.next_sibling
        and leaf_with_parent.parent.next_sibling.type == token.VBAR
    ):
        return False
    return True


def _hugging_merges_type_ignores(line: Line, *leaf_groups: Iterable[Leaf]) -> bool:
    """Return True if joining these groups would put two `type: ignore`s on a line."""
    seen = 0
    for leaves in leaf_groups:
        for leaf in leaves:
            for comment in line.comments_after(leaf):
                if is_type_ignore_comment(comment, mode=line.mode):
                    seen += 1
                    if seen > 1:
                        return True
    return False


def bracket_split_build_line(
    leaves: list[Leaf],
    original: Line,
    opening_bracket: Leaf,
    *,
    component: _BracketSplitComponent,
) -> Line:
    """Return a new line with given `leaves` and respective comments from `original`.

    If it's the head component, brackets will be tracked so trailing commas are
    respected.

    If it's the body component, the result line is one-indented inside brackets and as
    such has its first leaf's prefix normalized and a trailing comma added when
    expected.
    """
    result = Line(mode=original.mode, depth=original.depth)
    if component is _BracketSplitComponent.body:
        result.inside_brackets = True
        result.depth += 1
        if _ensure_trailing_comma(leaves, original, opening_bracket):
            for i in range(len(leaves) - 1, -1, -1):
                if _is_comment(leaves[i]):
                    continue

                # Hidden code may already end in a comma, so none is added after it
                if leaves[i].type not in {token.COMMA, STANDALONE_COMMENT}:
                    new_comma = Leaf(token.COMMA, ",")
                    leaves.insert(i + 1, new_comma)
                break

    leaves_to_track: set[LeafID] = set()
    if component is _BracketSplitComponent.head:
        leaves_to_track = get_leaves_inside_matching_brackets(leaves)
    # Populate the line
    comments = original.comments
    for leaf in leaves:
        result.append(
            leaf,
            preformatted=True,
            track_bracket=id(leaf) in leaves_to_track,
        )
        if comments:
            for comment_after in original.comments_after(leaf):
                result.append(comment_after, preformatted=True)
    if component is _BracketSplitComponent.body and should_split_line(
        result, opening_bracket
    ):
        result.should_split_rhs = True
    return result


def dont_increase_indentation(split_func: Transformer) -> Transformer:
    """Normalize prefix of the first leaf in every line returned by `split_func`.

    This is a decorator over relevant split functions.
    """

    @wraps(split_func)
    def split_wrapper(
        line: Line, features: Collection[Feature], mode: Mode
    ) -> Iterator[Line]:
        for split_line in split_func(line, features, mode):
            split_line.leaves[0].prefix = ""
            yield split_line

    return split_wrapper


def _is_comment(leaf: Leaf) -> bool:
    """Is `leaf` a standalone comment?

    A STANDALONE_COMMENT can also hold code hidden by `# fmt: off`, `# fmt: skip` or
    `--line-ranges`. Right after the last item in brackets, that code is the rest of
    the item or its trailing comma, as in `b` ... `# fmt: off` ... `,`, so a trailing
    comma can't go before it.
    """
    return (
        leaf.type == STANDALONE_COMMENT and leaf.fmt_pass_converted_first_leaf is None
    )


def _get_last_non_comment_leaf(line: Line) -> int | None:
    for leaf_idx in range(len(line.leaves) - 1, 0, -1):
        if not _is_comment(line.leaves[leaf_idx]):
            return leaf_idx
    return None


def _can_add_trailing_comma(leaf: Leaf, features: Collection[Feature]) -> bool:
    if is_vararg(leaf, within={syms.typedargslist}):
        return Feature.TRAILING_COMMA_IN_DEF in features
    if is_vararg(leaf, within={syms.arglist, syms.argument}):
        return Feature.TRAILING_COMMA_IN_CALL in features
    return True


def _has_unmatched_closing_bracket(line: Line) -> bool:
    depth = 0
    for leaf in line.leaves:
        if leaf.type in OPENING_BRACKETS:
            depth += 1
        elif leaf.type in CLOSING_BRACKETS:
            if depth == 0:
                return True
            depth -= 1
    return False


def _is_element_continued(leaf: Leaf, next_leaf: Leaf) -> bool:
    """Is there code between `leaf` and the end of the collection it is in?

    Besides a closing bracket, `in` ends the targets of a comprehension and a colon ends
    the parameters of a lambda. A trailing comma is valid before any of them.
    """
    if next_leaf.type in CLOSING_BRACKETS:
        return False
    parent_type = next_leaf.parent.type if next_leaf.parent else None
    if parent_type in {syms.comp_for, syms.old_comp_for}:
        return next_leaf.value != "in"
    if parent_type in {syms.lambdef, syms.old_lambdef}:
        return next_leaf.type != token.COLON or leaf.value == "lambda"
    return True


def _safe_add_trailing_comma(safe: bool, delimiter_priority: int, line: Line) -> Line:
    if (
        safe
        and delimiter_priority == COMMA_PRIORITY
        and line.leaves[-1].type != token.COMMA
        and line.leaves[-1].type != STANDALONE_COMMENT
    ):
        new_comma = Leaf(token.COMMA, ",")
        line.append(new_comma)
    return line


def _has_comment_between_trailers(line: Line) -> bool:
    """
    Return whether a standalone comment separates a trailer from the rest of the line.
    """
    post_comment: Leaf | None = None

    for leaf in line.leaves[::-1]:
        if leaf.type == STANDALONE_COMMENT:
            if (
                post_comment
                and post_comment.parent is not None
                and post_comment.parent.type == syms.trailer
            ):
                return True
        else:
            post_comment = leaf

    return False


MIGRATE_COMMENT_DELIMITERS = {STRING_PRIORITY, COMMA_PRIORITY}


def _can_defer_lone_comparator_to_rhs(line: Line, rhs: RHSResult, mode: Mode) -> bool:
    """Return True if the lone comparator on `line` can defer to right_hand_split.

    Caller has already established exactly one delimiter at
    `COMPARATOR_PRIORITY`. We defer only when:

    - the LHS up to the comparator has no opening brackets, so the existing
      "break before the comparator" wouldn't produce a balanced two-sided
      split anyway, and
    - `right_hand_split` would produce a head that fits in the line length,
      so we don't strand `if t` on its own line just to push it back onto an
      overflowing single line when the RHS bracket can't be exploded
      usefully (e.g. an empty `decode()` paren).
    """
    past_comparator = False
    for leaf in line.leaves:
        if leaf.type in OPENING_BRACKETS and not past_comparator:
            return False
        if not past_comparator and (
            line.bracket_tracker.delimiters.get(id(leaf)) == COMPARATOR_PRIORITY
        ):
            past_comparator = True
    return is_line_short_enough(rhs.head, mode=mode)


def _can_defer_dict_key_delimiter_to_rhs(
    line: Line, rhs: RHSResult, mode: Mode
) -> bool:
    """Return True if delimiters on a dictionary key can defer to right_hand_split.

    When a dictionary key contains operators (like +, -, %, etc.), delimiter_split
    would split inside the key instead of allowing the dictionary value to be
    wrapped onto a new line. We defer to right_hand_split when the key itself
    (along with the opening paren around the value) fits within the line length.
    """
    colon_idx: int | None = None
    for idx, leaf in enumerate(line.leaves):
        if (
            leaf.type == token.COLON
            and leaf.bracket_depth == 0
            and leaf.parent
            and leaf.parent.type == syms.dictsetmaker
        ):
            colon_idx = idx
            break
    if colon_idx is None:
        return False

    if any(leaf.type == token.RBRACE for leaf in line.leaves[:colon_idx]):
        return False

    bt = line.bracket_tracker
    last_leaf = line.leaves[-1]
    try:
        delimiter_priority = bt.max_delimiter_priority(exclude={id(last_leaf)})
    except ValueError:
        return False

    if delimiter_priority >= LOGIC_PRIORITY:
        return False

    for leaf_id, prio in bt.delimiters.items():
        if prio == delimiter_priority:
            leaf_idx = next(i for i, l in enumerate(line.leaves) if id(l) == leaf_id)
            if leaf_idx >= colon_idx:
                return False

    return is_line_short_enough(rhs.head, mode=mode)


@dont_increase_indentation
def delimiter_split(
    line: Line, features: Collection[Feature], mode: Mode
) -> list[Line]:
    """Split according to delimiters of the highest priority.

    If the appropriate Features are given, the split will add trailing commas
    also in function signatures and calls that contain `*` and `**`.
    """
    if len(line.leaves) == 0:
        raise CannotSplit("Line empty") from None

    bt = line.bracket_tracker
    try:
        delimiter_priority = bt.max_delimiter_priority(exclude={id(line.leaves[-1])})
    except ValueError:
        raise CannotSplit("No delimiters found") from None

    comment_before_trailer = _has_comment_between_trailers(line)
    if (
        delimiter_priority == DOT_PRIORITY
        and bt.delimiter_count_with_priority(delimiter_priority) == 1
        and not (
            Preview.split_commented_method_chains in mode and comment_before_trailer
        )
    ):
        raise CannotSplit("Splitting a single attribute from its owner looks wrong")

    leaves = list(line.leaves)
    comments = dict(line.comments)
    if (
        Preview.keep_commented_expressions_together in mode
        and line.contains_standalone_comments()
        and delimiter_priority != COMMA_PRIORITY
    ):
        comment_indices = [
            i for i, leaf in enumerate(leaves) if leaf.type == STANDALONE_COMMENT
        ]

        # A comment at either end only needs splitting off first if the code
        # could otherwise stay joined, i.e. there's no comment between code.
        code_indices = [i for i in range(len(leaves)) if i not in comment_indices]
        first_code, last_code = code_indices[0], code_indices[-1]
        if not comment_before_trailer and not any(
            first_code < i < last_code for i in comment_indices
        ):
            raise CannotSplit("Standalone comments should be split first")

        # Move top-level comments between code back to a split point
        if delimiter_priority != STRING_PRIORITY:
            delimiter_indices = [
                i
                for i, leaf in enumerate(leaves)
                if bt.delimiters.get(id(leaf)) == delimiter_priority
            ]
            for d in delimiter_indices:
                start = end = d + 1

                # `async for`, `not in`, `is not`
                op = leaves[start]
                two_words = op.type == token.ASYNC or (
                    op.parent and op.parent.type == syms.comp_op
                )
                words = 2 if two_words else 1

                while words or (
                    end in comment_indices
                    and leaves[end].fmt_pass_converted_first_leaf is None
                ):
                    words -= end not in comment_indices
                    end += 1

                # Put any comments following the operator before it
                leaves[start:end] = sorted(
                    leaves[start:end], key=lambda leaf: leaf.type != STANDALONE_COMMENT
                )
                if leaves[start].type == STANDALONE_COMMENT:
                    # Trailing comments of the operator come first, so move them as well
                    for leaf in leaves[start:end]:
                        comments[id(leaves[d])] = [
                            *comments.get(id(leaves[d]), []),
                            *comments.pop(id(leaf), []),
                        ]

    rhs: RHSResult | None = None
    if (
        Preview.hug_comparator in mode
        and delimiter_priority == COMPARATOR_PRIORITY
        and bt.delimiter_count_with_priority(delimiter_priority) == 1
    ) or Preview.keep_dict_keys_with_operators in mode:
        try:
            rhs = _first_right_hand_split(line)
        except CannotSplit:
            pass

    hug_dict_operand = False
    if (
        rhs is not None
        and Preview.keep_dict_keys_with_operators in mode
        and _can_defer_dict_key_delimiter_to_rhs(line, rhs, mode)
    ):
        # In `text % {...}` the dictionary is an operand instead of holding the key.
        # Whether to hug it depends on how the operation splits below.
        hug_dict_operand = (
            rhs.opening_bracket.type == token.LBRACE
            and rhs.head.leaves[-2].type != token.COLON
        )
        if not hug_dict_operand:
            raise CannotSplit("Dict key delimiter will explode via right_hand_split")

    current_line = Line(
        mode=line.mode, depth=line.depth, inside_brackets=line.inside_brackets
    )
    split_lines: list[Line] = []
    lowest_depth = sys.maxsize
    # If the opening bracket was split onto an earlier line, this line isn't a whole
    # collection and a trailing comma at its end would land outside of it. If a closing
    # bracket is on a later line, the comma would land in the middle of an element.
    trailing_comma_safe = not (
        Feature.FORBID_TRAILING_COMMA in features
        or bt.any_open_brackets()
        or _has_unmatched_closing_bracket(line)
    )

    def append_to_line(leaf: Leaf) -> None:
        """Append `leaf` to current line or to new line if appending impossible."""
        nonlocal current_line
        try:
            current_line.append_safe(leaf, preformatted=True)
        except ValueError:
            split_lines.append(current_line)

            current_line = Line(
                mode=line.mode, depth=line.depth, inside_brackets=line.inside_brackets
            )
            current_line.append(leaf)

    last_non_comment_leaf = _get_last_non_comment_leaf(line)
    # The leaf whose comments were already added to the end of the previous line.
    migrated_leaf: Leaf | None = None
    for leaf_idx, leaf in enumerate(leaves):
        if (
            len(current_line.leaves) == 1
            and current_line.leaves[0].type == token.DOUBLESTAR
            and current_line.leaves[0].parent
            and is_simple_exponentiation(current_line.leaves[0].parent)
        ):
            # If we split within a chain of power ops, they shouldn't stay hugged
            leaf.prefix = " "

        append_to_line(leaf)

        if leaf is not migrated_leaf:
            for comment_after in comments.get(id(leaf), []):
                append_to_line(comment_after)

        lowest_depth = min(lowest_depth, leaf.bracket_depth)
        if trailing_comma_safe and leaf.bracket_depth == lowest_depth:
            trailing_comma_safe = _can_add_trailing_comma(leaf, features)

        if leaves[-1].type == STANDALONE_COMMENT and leaf_idx == last_non_comment_leaf:
            current_line = _safe_add_trailing_comma(
                trailing_comma_safe, delimiter_priority, current_line
            )

        leaf_priority = bt.delimiters.get(id(leaf))
        if leaf_priority == delimiter_priority:
            if (
                leaf_idx + 1 < len(leaves)
                and delimiter_priority not in MIGRATE_COMMENT_DELIMITERS
                and id(leaves[leaf_idx + 1]) in comments
                # Two type ignores after the same leaf can't be split apart again.
                and not _hugging_merges_type_ignores(
                    line, leaves[leaf_idx : leaf_idx + 2]
                )
            ):
                migrated_leaf = leaves[leaf_idx + 1]
                for comment_after in comments[id(migrated_leaf)]:
                    append_to_line(comment_after)

            split_lines.append(current_line)
            current_line = Line(
                mode=line.mode, depth=line.depth, inside_brackets=line.inside_brackets
            )

    if current_line:
        current_line = _safe_add_trailing_comma(
            trailing_comma_safe, delimiter_priority, current_line
        )
        split_lines.append(current_line)

    if (
        hug_dict_operand
        or (
            rhs is not None
            and Preview.hug_comparator in mode
            and delimiter_priority == COMPARATOR_PRIORITY
            and bt.delimiter_count_with_priority(delimiter_priority) == 1
            and _can_defer_lone_comparator_to_rhs(line, rhs, mode)
        )
    ) and any(
        split_line.contains_magic_trailing_comma()
        or not is_line_short_enough(split_line, mode=mode)
        for split_line in split_lines
    ):
        raise CannotSplit("Bracketed RHS will explode via right_hand_split")

    return split_lines


def _string_literal_ends_with_newline(leaf: Leaf) -> bool:
    """Does the string literal `leaf` end with a `\\n` escape?

    Raw and triple-quoted strings are exempt.
    """
    value = leaf.value
    if "r" in get_string_prefix(value).lower():
        return False
    body = value.lstrip(STRING_PREFIX_CHARS)
    if has_triple_quotes(body) or body[-2] != "n":
        return False
    head = body[:-2]
    return (len(head) - len(head.rstrip("\\"))) % 2 == 1


def _string_literal_starts_with_newline(leaf: Leaf) -> bool:
    """Does the string literal `leaf` start with a `\\n` escape?

    Raw and triple-quoted strings are exempt.
    """
    value = leaf.value
    if "r" in get_string_prefix(value).lower():
        return False
    body = value.lstrip(STRING_PREFIX_CHARS)
    if has_triple_quotes(body):
        return False
    return body[1:3] == "\\n"


def _implicit_concat_split_points(line: Line) -> tuple[set[int], bool]:
    """Find where `line` can be split between implicitly concatenated strings.

    A boundary qualifies if the literal before it ends with `\\n` or the one after it
    starts with `\\n`.

    Returns the indices of leaves after which the line may be split (no brackets opened
    on the line are still open at that point, so the split happens at the line's own
    depth), and whether any such concatenation sits inside a visible bracket pair (so
    the line should be routed through the bracket-splitting pipeline even when it cannot
    be split at this depth)."""
    split_points: set[int] = set()
    bracketed = False
    openers: list[Leaf] = []
    for idx, leaf in enumerate(line.leaves[:-1]):
        if leaf.type in CLOSING_BRACKETS:
            if openers:
                openers.pop()
        elif leaf.type in OPENING_BRACKETS:
            openers.append(leaf)
        if (
            leaf.type == token.STRING
            and line.leaves[idx + 1].type == token.STRING
            and (
                _string_literal_ends_with_newline(leaf)
                or _string_literal_starts_with_newline(line.leaves[idx + 1])
            )
        ):
            if not openers:
                split_points.add(idx)
            elif openers[-1].value:
                bracketed = True
    return split_points, bracketed


@dont_increase_indentation
def string_concat_split(
    line: Line, features: Collection[Feature], mode: Mode
) -> Iterator[Line]:
    """Split implicit string concatenations at newline boundaries.

    Instead of joining implicitly concatenated strings onto a single line,
    keep each string literal that ends with a newline on its own line.
    A line break is placed between two literals if the first ends in `\\n`
    or the second starts with it, and after each depth-0 comma. Other
    concatenations stay joined."""
    if Preview.split_implicit_string_concatenations_at_newlines not in mode:
        raise CannotSplit("Splitting implicit string concatenations is not enabled")
    if not line.inside_brackets:
        raise CannotSplit("Not inside brackets")
    if line.comments:
        raise CannotSplit("Line contains comments")
    split_points, _ = _implicit_concat_split_points(line)
    if not split_points:
        raise CannotSplit("No implicit string concatenation at this depth")

    current_line = Line(
        mode=line.mode, depth=line.depth, inside_brackets=line.inside_brackets
    )

    # Break after split points, and also after element separators so a
    # concatenation and any sibling elements each get their own line.
    for leaf_idx, leaf in enumerate(line.leaves):
        is_separator = leaf.type == token.COMMA and leaf.bracket_depth == 0
        current_line.append(leaf, preformatted=True)

        if leaf_idx in split_points or is_separator:
            yield current_line
            current_line = Line(
                mode=line.mode, depth=line.depth, inside_brackets=line.inside_brackets
            )

    if current_line:
        yield current_line


@dont_increase_indentation
def standalone_comment_split(
    line: Line, features: Collection[Feature], mode: Mode
) -> Iterator[Line]:
    """Split standalone comments from the rest of the line."""
    if not line.contains_standalone_comments():
        raise CannotSplit("Line does not have any standalone comments")

    current_line = Line(
        mode=line.mode, depth=line.depth, inside_brackets=line.inside_brackets
    )

    def append_to_line(leaf: Leaf) -> Iterator[Line]:
        """Append `leaf` to current line or to new line if appending impossible."""
        nonlocal current_line
        try:
            current_line.append_safe(leaf, preformatted=True)
        except ValueError:
            yield current_line

            current_line = Line(
                line.mode, depth=line.depth, inside_brackets=line.inside_brackets
            )
            current_line.append(leaf)

    for leaf in line.leaves:
        yield from append_to_line(leaf)

        for comment_after in line.comments_after(leaf):
            yield from append_to_line(comment_after)

    if current_line:
        yield current_line


@dont_increase_indentation
def type_ignore_comment_split(
    line: Line, features: Collection[Feature], mode: Mode
) -> Iterator[Line]:
    """Keep multiple type ignores on their original physical lines.

    Any other comment in the chain also ends its line: a type ignore that
    follows another comment on the same line is no longer a type ignore.
    """
    if not line.contains_multiple_type_ignores_at_current_depth():
        raise CannotSplit("Line does not have multiple type ignore comments")

    yield from _split_after_comments(line)


def _split_after_comments(line: Line) -> Iterator[Line]:
    """Split after every comment that is inside brackets."""
    current_line = Line(
        mode=line.mode, depth=line.depth, inside_brackets=line.inside_brackets
    )
    open_brackets = 0
    for leaf in line.leaves:
        current_line.append(leaf, preformatted=True)
        # Invisible parens don't allow a line break.
        if leaf.value and leaf.type in OPENING_BRACKETS:
            open_brackets += 1
        elif leaf.value and leaf.type in CLOSING_BRACKETS and open_brackets:
            open_brackets -= 1
        comments = line.comments_after(leaf)
        for comment in comments:
            current_line.append(comment, preformatted=True)
        if comments and (line.inside_brackets or open_brackets):
            yield current_line
            current_line = Line(
                mode=line.mode, depth=line.depth, inside_brackets=line.inside_brackets
            )

    if current_line:
        yield current_line


def _force_standalone_comment_split(line: Line) -> Iterator[Line]:
    """Last-resort split at every standalone-comment boundary."""
    current_line = Line(
        mode=line.mode, depth=line.depth, inside_brackets=line.inside_brackets
    )
    for leaf in line.leaves:
        if (
            current_line.leaves
            and (leaf.type == STANDALONE_COMMENT or current_line.is_comment)
            # Do not isolate the header colon onto its own line when a
            # standalone comment (e.g. from `# fmt: skip`) ends with `)`.
            and not (current_line.is_comment and leaf.type == token.COLON)
            # Code hidden by `# fmt: skip` / `# fmt: off` that ends in code rather
            # than a comment can be followed by the rest of the line.
            and not (
                leaf.type != STANDALONE_COMMENT
                and _is_fmt_pass_converted_ending_in_code(current_line)
            )
            and not _continues_fmt_skip_line(current_line, leaf)
        ):
            yield current_line
            current_line = Line(
                mode=line.mode, depth=line.depth, inside_brackets=line.inside_brackets
            )
        current_line.append(leaf, preformatted=True)
        for comment_after in line.comments_after(leaf):
            current_line.append(comment_after, preformatted=True)
    if current_line:
        yield current_line


def _is_fmt_pass_converted_ending_in_code(line: Line) -> bool:
    """Is `line` a single STANDALONE_COMMENT holding code hidden by `# fmt: skip`
    or `# fmt: off` whose last line has no comment?

    Any `#` on the last line counts as a comment, even inside a string, so in
    doubt the caller keeps splitting.
    """
    if not line.is_fmt_pass_converted():
        return False
    return "#" not in line.leaves[0].value.rpartition("\n")[2]


def _continues_fmt_skip_line(line: Line, leaf: Leaf) -> bool:
    """Is `leaf` code hidden by `# fmt: skip` that starts on the line where the
    hidden code at the end of `line` ends?

    That happens with two `# fmt: skip` comments in one statement, as in
    `x = a if (  # fmt: skip` ... `) else (  # fmt: skip` ... `)`.
    """
    if not line.leaves:
        return False
    last = line.leaves[-1]
    return (
        _is_hidden_by_fmt_skip(last)
        and "#" not in last.value.rpartition("\n")[2]
        and _is_hidden_by_fmt_skip(leaf)
        and not leaf.value.startswith("#")
        and "\n" not in leaf.prefix
        and not _starts_statement(leaf)
    )


def _starts_statement(leaf: Leaf) -> bool:
    """Is `leaf` the first leaf of a statement?

    The newline before a statement isn't in its prefix. It can even be hidden with
    the statement above, e.g. `foo(a  # fmt: skip` ... `)` followed by another one.
    """
    node: LN = leaf
    while node.parent is not None and node.parent.type not in {
        syms.file_input,
        syms.suite,
    }:
        if node.prev_sibling is not None:
            return False
        node = node.parent
    return node.parent is not None


def _is_hidden_by_fmt_skip(leaf: Leaf) -> bool:
    """Is `leaf` a STANDALONE_COMMENT holding code hidden by `# fmt: skip` or
    `# fmt: off`, rather than code left alone by `--line-ranges`?"""
    return (
        leaf.type == STANDALONE_COMMENT
        and leaf.fmt_pass_converted_first_leaf is not None
        and leaf.line_ranges_selected is None
    )


def _is_parenthesized_lambda_or_ternary(node: LN) -> bool:
    """Whether `node` is an atom wrapping a lambda or conditional expression,
    looking through any redundant nested parentheses.

    As a comprehension's iterable, such an expression must keep at least one pair
    of parentheses: without them the trailing `for`/`if` clauses would be parsed
    as part of the lambda body (or break the ternary), producing invalid code.
    """
    while (
        node.type == syms.atom
        and len(node.children) == 3
        and is_lpar_token(node.children[0])
        and is_rpar_token(node.children[-1])
    ):
        middle = node.children[1]
        if middle.type in {syms.test, syms.lambdef}:
            return True
        node = middle
    return False


def _is_required_comprehension_iterable(node: LN) -> bool:
    """Whether `node` can't be the iterable of a comprehension without parentheses."""
    return node.type in {
        syms.test,
        syms.lambdef,
        syms.yield_expr,
        syms.namedexpr_test,
    } or is_yield(node)


def _comprehension_iterable_needs_parens(node: LN) -> bool:
    """Whether `node` is an atom wrapping an expression that must stay parenthesized
    as the iterable of a comprehension, looking through redundant parentheses."""
    while (
        node.type == syms.atom
        and len(node.children) == 3
        and is_lpar_token(node.children[0])
        and is_rpar_token(node.children[-1])
    ):
        node = node.children[1]
        if _is_required_comprehension_iterable(node):
            return True
    return False


def _remove_comma_after_only_item(brackets: LN, mode: Mode) -> None:
    """Remove the trailing comma after the only item in `brackets`, if in parentheses.

    Without magic trailing commas, the comma goes away in any case. While it is there,
    the parentheses don't look redundant and stay for another pass.
    """
    _, items, closing_bracket = brackets.children
    if mode.magic_trailing_comma or len(items.children) != 2:
        return

    item, comma = items.children
    if (
        comma.type == token.COMMA
        and item.type == syms.atom
        and is_lpar_token(item.children[0])
        # The comma stays if a comment on its own line comes after it
        and "#" not in closing_bracket.prefix.partition("\n")[2]
    ):
        if "#" in comma.prefix:
            closing_bracket.prefix = comma.prefix + closing_bracket.prefix
        item.remove()
        items.replace(item)


def _has_redundant_generator_parentheses(node: LN) -> bool:
    """Whether `node` adds parentheses around a parenthesized generator."""
    if (
        node.type != syms.atom
        or len(node.children) != 3
        or not is_lpar_token(node.children[0])
        or not is_rpar_token(node.children[-1])
    ):
        return False

    middle = node.children[1]
    return is_generator(middle) or _has_redundant_generator_parentheses(middle)


def _is_implicitly_concatenated_string(node: LN | None) -> bool:
    """Return True if node wraps implicitly concatenated strings."""
    if not isinstance(node, Node) or node.type != syms.atom or len(node.children) < 3:
        return False
    if not (is_lpar_token(node.children[0]) and is_rpar_token(node.children[-1])):
        return False
    middle = node.children[1]
    if not (isinstance(middle, Node) and middle.type == syms.atom and middle.children):
        return False
    first_child = middle.children[0]
    return (
        first_child.type == token.STRING
        or getattr(first_child, "type", None) == syms.fstring
        or getattr(first_child, "type", None) == getattr(syms, "tstring", 999)
    )


def _has_redundant_list_parentheses(node: LN) -> bool:
    """Whether `node` adds parentheses around a list."""
    if (
        node.type != syms.atom
        or len(node.children) != 3
        or not is_lpar_token(node.children[0])
        or not is_rpar_token(node.children[-1])
    ):
        return False

    middle = node.children[1]
    return is_list(middle) or _has_redundant_list_parentheses(middle)


def _normalize_unpacking_targets(
    node: LN,
    mode: Mode,
    features: Collection[Feature],
) -> None:
    """Remove redundant parentheses from individual elements in unpacking targets."""
    if not isinstance(node, Node):
        return

    if node.type in (
        syms.exprlist,
        syms.testlist_star_expr,
        syms.testlist_gexp,
        syms.testlist,
        syms.listmaker,
        syms.star_expr,
        syms.gexp_star,
    ):
        for child in node.children:
            if child.type == syms.atom and not _atom_has_inner_comments(child):
                maybe_make_parens_invisible_in_atom(
                    child,
                    parent=node,
                    mode=mode,
                    features=features,
                )
            _normalize_unpacking_targets(child, mode=mode, features=features)
    elif node.type == syms.atom:
        for child in node.children:
            if isinstance(child, Node):
                _normalize_unpacking_targets(child, mode=mode, features=features)


def _is_unpacking_target(node: LN) -> bool:
    """Is `node` an unpacking target (an assignment target with several names)?"""
    if not isinstance(node, Node):
        return False
    if node.type == syms.atom:
        # A parenthesized tuple target, such as `(a, b) = ...`.
        return is_tuple(node)
    # A testlist of several targets, such as `a, b = ...`.
    return any(
        isinstance(child, Leaf) and child.type == token.COMMA for child in node.children
    )


def _is_split_tuple_target(node: LN) -> bool:
    """Is `node` a parenthesized tuple target that is already split?

    Such a target spans several lines in the input, or ends in a trailing
    comma that forces it to split, so the statement it belongs to cannot fit
    on one line.
    """
    if not isinstance(node, Node) or node.type != syms.atom:
        return False
    if _is_atom_multiline(node):
        return True
    if len(node.children) < 3:
        return False
    middle = node.children[1]
    return (
        isinstance(middle, Node)
        and bool(middle.children)
        and middle.children[-1].type == token.COMMA
    )


def _remove_redundant_tuple_parens(
    lhs: list[LN],
    rhs: list[LN],
    parent: LN,
    *,
    mode: Mode,
    features: Collection[Feature],
) -> None:
    """Remove redundant parentheses around a tuple assigned to several targets.

    `a, b = (1, 2)` -> `a, b = 1, 2`: the parentheses around the tuple on
    the right-hand side of an unpacking assignment are redundant when the
    statement fits on one line. They reappear if the line has to split.

    The target must not already be split: such a target is already spread
    across lines, so the statement cannot fit on one line and the
    parentheses have to stay as written, or the split would explode the
    tuple instead of keeping it on the closing line.
    """
    if (
        len(rhs) == 1
        and rhs[0].type == syms.atom
        and is_tuple(rhs[0])
        and not _atom_has_inner_comments(rhs[0])
        and any(_is_unpacking_target(child) for child in lhs)
        and not any(_is_split_tuple_target(child) for child in lhs)
    ):
        maybe_make_parens_invisible_in_atom(
            rhs[0],
            parent=parent,
            mode=mode,
            features=features,
            remove_brackets_around_comma=True,
            allow_star_expr=True,
        )


_DISALLOWED_COMPARISON_INNER_TYPES: Final = {
    syms.comparison,
    syms.not_test,
    syms.and_test,
    syms.or_test,
    syms.test,
    syms.lambdef,
    syms.namedexpr_test,
    syms.testlist_gexp,
    syms.yield_expr,
    syms.old_lambdef,
    syms.old_test,
}

_BINARY_OP_TYPES: Final = {
    syms.arith_expr,
    syms.term,
    syms.expr,
    syms.xor_expr,
    syms.and_expr,
    syms.shift_expr,
}


def _is_binary_power(node: LN) -> bool:
    """Whether node is an exponentiation expression (e.g. `a ** b`)."""
    return (
        isinstance(node, Node)
        and node.type == syms.power
        and any(child.type == token.DOUBLESTAR for child in node.children)
    )


def _is_parenthesized_atom(node: LN) -> bool:
    """Whether node is an atom enclosed in parentheses."""
    return (
        node.type == syms.atom
        and len(node.children) == 3
        and is_lpar_token(node.children[0])
        and is_rpar_token(node.children[-1])
    )


def _is_disallowed_comparison_operand(node: LN) -> bool:
    """Whether atom `node` encloses an expression that must retain parens in
    comparison.
    """
    if not _is_parenthesized_atom(node):
        return False

    middle = node.children[1]
    return (
        middle.type in _DISALLOWED_COMPARISON_INNER_TYPES
        or middle.type in _BINARY_OP_TYPES
        or _is_binary_power(middle)
    )


def _normalize_comparison_operands(
    node: Node, mode: Mode, features: Collection[Feature]
) -> None:
    """Remove redundant parentheses around operands in a comparison expression."""
    for i in range(0, len(node.children), 2):
        operand = node.children[i]
        if operand.type == syms.atom and not _is_atom_multiline(
            operand, ignore_trailing_comments=True
        ):
            maybe_make_parens_invisible_in_atom(
                operand, parent=node, mode=mode, features=features
            )
            if is_atom_with_invisible_parens(operand) and not any(
                "#" in leaf.prefix for leaf in operand.leaves()
            ):
                # Drop the now invisible parens so the operand splits the same way
                # as one written without parentheses. Otherwise the next pass, which
                # no longer sees them, can split it differently: parens kept for
                # being multiline are joined onto one line and only removed then.
                middle = operand.children[1]
                middle.prefix = operand.prefix
                operand.replace(middle)


def normalize_invisible_parens(
    node: Node, parens_after: set[str], *, mode: Mode, features: Collection[Feature]
) -> None:
    """Make existing optional parentheses invisible or create new ones.

    `parens_after` is a set of string leaf values immediately after which parens
    should be put.

    Standardizes on visible parentheses for single-element tuples, and keeps
    existing visible parentheses for other tuples and generator expressions.
    """
    for pc in list_comments(node.prefix, is_endmarker=False, mode=mode):
        if contains_fmt_directive(pc.value, mode, FMT_OFF):
            # This `node` has a prefix with `# fmt: off`, don't mess with parens.
            return

    if Preview.remove_redundant_unpacking_parentheses in mode:
        if node.type in (syms.for_stmt, syms.comp_for, syms.old_comp_for):
            if len(node.children) > 1:
                _normalize_unpacking_targets(
                    node.children[1], mode=mode, features=features
                )
        elif node.type == syms.expr_stmt:
            equal_indices = [
                i for i, child in enumerate(node.children) if child.type == token.EQUAL
            ]
            if equal_indices:
                for child in node.children[: equal_indices[-1]]:
                    if child.type != token.EQUAL:
                        _normalize_unpacking_targets(
                            child, mode=mode, features=features
                        )
        elif node.type == syms.del_stmt:
            if len(node.children) > 1:
                _normalize_unpacking_targets(
                    node.children[1], mode=mode, features=features
                )
        elif node.type == syms.with_stmt:
            for child in node.children:
                if child.type == syms.asexpr_test and len(child.children) > 2:
                    _normalize_unpacking_targets(
                        child.children[2], mode=mode, features=features
                    )

    if Preview.remove_redundant_tuple_parentheses in mode:
        if node.type == syms.expr_stmt:
            equal_indices = [
                i for i, child in enumerate(node.children) if child.type == token.EQUAL
            ]
            if equal_indices:
                lhs = node.children[: equal_indices[-1]]
                rhs = node.children[equal_indices[-1] + 1 :]
                _remove_redundant_tuple_parens(
                    lhs, rhs, node, mode=mode, features=features
                )
        elif node.type == syms.return_stmt:
            if len(node.children) == 2:
                child = node.children[1]
                if (
                    child.type == syms.atom
                    and is_tuple(child)
                    and not _atom_has_inner_comments(child)
                ):
                    # `return (d, e)` -> `return d, e`: the parentheses around
                    # the returned tuple are redundant when the statement fits
                    # on one line. They reappear if the line has to split.
                    maybe_make_parens_invisible_in_atom(
                        child,
                        parent=node,
                        mode=mode,
                        features=features,
                        remove_brackets_around_comma=True,
                        allow_star_expr=True,
                    )

    # The multiple context managers grammar has a different pattern, thus this is
    # separate from the for-loop below. This possibly wraps them in invisible parens,
    # and later will be removed in remove_with_parens when needed.
    if node.type == syms.with_stmt:
        _maybe_wrap_cms_in_parens(node, mode, features)

    check_lpar = False
    for index, child in enumerate(list(node.children)):
        # Fixes a bug where invisible parens are not properly stripped from
        # assignment statements that contain type annotations.
        if isinstance(child, Node) and child.type == syms.annassign:
            normalize_invisible_parens(
                child, parens_after=parens_after, mode=mode, features=features
            )

        # Fixes a bug where invisible parens are not properly wrapped around
        # case blocks.
        if isinstance(child, Node) and child.type == syms.case_block:
            normalize_invisible_parens(
                child, parens_after={"case"}, mode=mode, features=features
            )

        # Add parentheses around if guards in case blocks
        if isinstance(child, Node) and child.type == syms.guard:
            normalize_invisible_parens(
                child, parens_after={"if"}, mode=mode, features=features
            )

        # Add parentheses around long tuple unpacking in assignments.
        if (
            index == 0
            and isinstance(child, Node)
            and child.type == syms.testlist_star_expr
        ):
            check_lpar = True

        if (
            index == 0
            and isinstance(child, Node)
            and child.type == syms.atom
            and node.type == syms.expr_stmt
            and not _atom_has_magic_trailing_comma(child, mode)
            and not _is_atom_multiline(child)
        ):
            if _is_parenthesized_annotation_target(node, child):
                # One pair is what makes the target non-simple, so any nesting
                # inside it is redundant and goes.
                inner = child.children[1]
                if isinstance(inner, Node) and inner.type == syms.atom:
                    maybe_make_parens_invisible_in_atom(
                        inner,
                        parent=child,
                        mode=mode,
                        features=features,
                    )
            elif maybe_make_parens_invisible_in_atom(
                child,
                parent=node,
                mode=mode,
                features=features,
                remove_brackets_around_comma=True,
                allow_star_expr=True,
            ):
                wrap_in_parentheses(node, child, visible=False, index=index)
            elif (
                is_atom_with_invisible_parens(child)
                and not is_tuple(child)
                and not _atom_has_inner_comments(child)
            ):
                # Drop the now invisible parens so the target splits the same
                # way as one written without parentheses. Otherwise the next
                # pass, which no longer sees them, can split it differently.
                # A tuple target keeps them, since one written without
                # parentheses gets invisible parens too. Comments before the
                # opening paren do not block the drop: that prefix is moved
                # onto the middle node below, so they are kept.
                middle = child.children[1]
                middle.prefix = child.prefix
                child.replace(middle)

        if check_lpar:
            if (
                child.type == syms.atom
                and node.type == syms.for_stmt
                and isinstance(child.prev_sibling, Leaf)
                and child.prev_sibling.type == token.NAME
                and child.prev_sibling.value == "for"
            ):
                if maybe_make_parens_invisible_in_atom(
                    child,
                    parent=node,
                    mode=mode,
                    features=features,
                    remove_brackets_around_comma=True,
                ):
                    wrap_in_parentheses(node, child, visible=False, index=index)
            elif isinstance(child, Node) and node.type == syms.with_stmt:
                remove_with_parens(child, node, mode=mode, features=features)
            elif (
                isinstance(child, Node)
                and node.type == syms.yield_expr
                and child.type == syms.yield_arg
                and Preview.parenthesize_tuple_in_yield in mode
            ):
                if (
                    len(child.children) == 1
                    and child.children[0].type != syms.atom
                    and is_one_tuple(child.children[0])
                ):
                    wrap_in_parentheses(node, child, visible=True, index=index)
            elif child.type == syms.atom:
                if "in" in parens_after and _is_parenthesized_lambda_or_ternary(child):
                    # A lambda or conditional expression used as a comprehension's
                    # iterable must keep at least one pair of parentheses, otherwise
                    # the trailing `for`/`if` clauses get absorbed into it and the
                    # code becomes invalid. Any extra nested pairs are redundant, so
                    # collapse them while keeping exactly one visible pair.
                    maybe_make_parens_invisible_in_atom(
                        child, parent=node, mode=mode, features=features
                    )
                    opening = child.children[0]
                    closing = child.children[-1]
                    if is_lpar_token(opening) and is_rpar_token(closing):
                        opening.value = "("
                        closing.value = ")"
                elif maybe_make_parens_invisible_in_atom(
                    child, parent=node, mode=mode, features=features
                ):
                    wrap_in_parentheses(node, child, visible=False, index=index)
            elif is_one_tuple(child) or (
                Preview.parenthesize_one_item_sequence_patterns in mode
                and child.type == syms.patterns
                and len(child.children) == 2
                and child.children[1].type == token.COMMA
            ):
                wrap_in_parentheses(node, child, visible=True, index=index)
            elif node.type == syms.import_from:
                _normalize_import_from(node, child, index)
                break
            elif (
                index == 1
                and child.type == token.STAR
                and node.type == syms.except_clause
            ):
                # In except* (PEP 654), the star is actually part of
                # of the keyword. So we need to skip the insertion of
                # invisible parentheses to work more precisely.
                continue

            elif (
                isinstance(child, Leaf)
                and child.next_sibling is not None
                and child.next_sibling.type == token.COLON
                and child.value == "case"
            ):
                # A special patch for "case case:" scenario, the second occurrence
                # of case will be not parsed as a Python keyword.
                break

            elif isinstance(child, Node) and child.type == syms.guard:
                # Guard nodes handle their own inner wrapping. Wrapping the guard
                # itself can produce invalid output when the case pattern splits.
                pass

            elif not is_multiline_string(child):
                if (
                    Preview.fix_if_guard_explosion_in_case_statement in mode
                    and node.type == syms.guard
                ):
                    mock_line = Line(mode=mode)
                    leaves = list(child.leaves())
                    # `Line.append` clears the prefix of a standalone comment
                    # (e.g. a `# fmt: skip` line), but here that prefix still
                    # holds the comments before it, which haven't been emitted
                    # yet. Restore it so that those comments aren't lost.
                    # It also adds whitespace to the prefixes in the fields of an
                    # f-string, which is later written out as it is in the tree.
                    original_prefixes = [
                        (leaf, leaf.prefix)
                        for leaf in leaves
                        if leaf.type == STANDALONE_COMMENT or _is_in_fstring_field(leaf)
                    ]
                    for leaf in leaves:
                        mock_line.append(leaf)
                    for leaf, prefix in original_prefixes:
                        leaf.prefix = prefix
                    # If it's a guard AND it's short, we DON'T wrap
                    if not is_line_short_enough(mock_line, mode=mode):
                        wrap_in_parentheses(node, child, visible=False, index=index)
                else:
                    wrap_in_parentheses(node, child, visible=False, index=index)

        comma_check = child.type == token.COMMA

        check_lpar = isinstance(child, Leaf) and (
            child.value in parens_after or comma_check
        )


def _is_in_fstring_field(leaf: Leaf) -> bool:
    """Is `leaf` in a replacement field of an f-string or t-string?"""
    node = leaf.parent
    while node is not None:
        if node.type in {
            syms.fstring_replacement_field,
            syms.tstring_replacement_field,
        }:
            return True
        node = node.parent
    return False


def _normalize_import_from(parent: Node, child: LN, index: int) -> None:
    # "import from" nodes store parentheses directly as part of
    # the statement
    if is_lpar_token(child):
        assert is_rpar_token(parent.children[-1])
        # make parentheses invisible
        child.value = ""
        parent.children[-1].value = ""
    elif child.type != token.STAR:
        # insert invisible parentheses
        parent.insert_child(index, Leaf(token.LPAR, ""))
        parent.append_child(Leaf(token.RPAR, ""))


def remove_await_parens(
    node: Node, mode: Mode, features: Collection[Feature], index: int = 1
) -> None:
    """Remove redundant brackets around the child of `node` at `index`.

    That child follows an `await`, or starts an awaited expression if `index` is 0.
    """
    if index == 0 or (node.children[0].type == token.AWAIT and len(node.children) > 1):
        if (
            node.children[index].type == syms.atom
            and node.children[index].children[0].type == token.LPAR
        ):
            if maybe_make_parens_invisible_in_atom(
                node.children[index],
                parent=node,
                mode=mode,
                features=features,
                remove_brackets_around_comma=True,
            ):
                wrap_in_parentheses(node, node.children[index], visible=False)

            # Since await is an expression we shouldn't remove
            # brackets in cases where this would change
            # the AST due to operator precedence.
            # Therefore we only aim to remove brackets around
            # power nodes that aren't also await expressions themselves.
            # https://peps.python.org/pep-0492/#updated-operator-precedence-table
            # N.B. We've still removed any redundant nested brackets though :)
            opening_bracket = cast(Leaf, node.children[index].children[0])
            closing_bracket = cast(Leaf, node.children[index].children[-1])
            bracket_contents = node.children[index].children[1]
            if (
                isinstance(bracket_contents, Node)
                and (
                    bracket_contents.type != syms.power
                    or bracket_contents.children[0].type == token.AWAIT
                    or any(
                        isinstance(child, Leaf) and child.type == token.DOUBLESTAR
                        for child in bracket_contents.children
                    )
                )
            ) or (
                # `await (1).real` can't become `await 1.real`, because `1.`
                # would be read as a float.
                bracket_contents.type == token.NUMBER
                and len(node.children) > index + 1
                and node.children[index + 1].type == syms.trailer
                and node.children[index + 1].children[0].type == token.DOT
            ):
                ensure_visible(opening_bracket)
                ensure_visible(closing_bracket)
            elif isinstance(bracket_contents, Node):
                # What's left can start with redundant brackets too, for example
                # `await (((a).b)())`.
                remove_await_parens(bracket_contents, mode, features, index=0)


def unwrap_subscript_parens(
    atom: LN, child: LN, mode: Mode, features: Collection[Feature]
) -> None:
    maybe_make_parens_invisible_in_atom(
        atom,
        parent=child,
        mode=mode,
        features=features,
        remove_brackets_around_comma=False,
        is_subscript=True,
    )
    if is_atom_with_invisible_parens(atom):
        inner = atom.children[1]
        first_paren = atom.children[0]
        last_paren = atom.children[-1]
        if child.type == syms.subscriptlist and (
            "#" in inner.prefix or "#" in last_paren.prefix
        ):
            # Without the invisible parentheses, these comments would end up next to
            # another item, or between this one and its comma.
            return
        atom.replace(inner)
        if first_paren.prefix.strip():
            first_inner = first_leaf_of(inner)
            if first_inner:
                first_inner.prefix = first_paren.prefix + first_inner.prefix
        if last_paren.prefix.strip():
            after = inner.next_sibling or child.children[-1]
            after.prefix = last_paren.prefix + after.prefix


def _maybe_wrap_cms_in_parens(
    node: Node, mode: Mode, features: Collection[Feature]
) -> None:
    """When enabled and safe, wrap the multiple context managers in invisible parens.

    It is only safe when `features` contain Feature.PARENTHESIZED_CONTEXT_MANAGERS.
    """
    if (
        Feature.PARENTHESIZED_CONTEXT_MANAGERS not in features
        or len(node.children) <= 2
        # If it's an atom, it's already wrapped in parens.
        or node.children[1].type == syms.atom
    ):
        return
    colon_index: int | None = None
    for i in range(2, len(node.children)):
        if node.children[i].type == token.COLON:
            colon_index = i
            break
    if colon_index is not None:
        lpar = Leaf(token.LPAR, "")
        rpar = Leaf(token.RPAR, "")
        context_managers = node.children[1:colon_index]
        for child in context_managers:
            child.remove()
        # After wrapping, the with_stmt will look like this:
        #   with_stmt
        #     NAME 'with'
        #     atom
        #       LPAR ''
        #       testlist_gexp
        #         ... <-- context_managers
        #       /testlist_gexp
        #       RPAR ''
        #     /atom
        #     COLON ':'
        new_child = Node(
            syms.atom, [lpar, Node(syms.testlist_gexp, context_managers), rpar]
        )
        node.insert_child(1, new_child)


def _is_parenthesized_walrus(node: LN) -> bool:
    """Is `node` a walrus, possibly wrapped in any number of parentheses?"""
    while (
        node.type == syms.atom
        and len(node.children) == 3
        and is_lpar_token(node.children[0])
        and is_rpar_token(node.children[-1])
    ):
        node = node.children[1]
    return node.type == syms.namedexpr_test


def _is_parenthesized_tuple(node: LN) -> bool:
    """Is `node` a tuple, possibly wrapped in more parentheses?

    A generator, or a tuple with a starred item or a walrus, is not counted: it
    can't be read as several context managers, so the existing handling is fine.
    """
    while (
        node.type == syms.atom
        and len(node.children) == 3
        and is_lpar_token(node.children[0])
        and is_rpar_token(node.children[-1])
    ):
        if is_tuple(node):
            return not (
                is_generator(node)
                or is_tuple_containing_star(node)
                or is_tuple_containing_walrus(node)
            )
        node = node.children[1]
    return False


def remove_with_parens(
    node: Node, parent: Node, mode: Mode, features: Collection[Feature]
) -> None:
    """Recursively hide optional parens in `with` statements."""
    # Removing all unnecessary parentheses in with statements in one pass is a tad
    # complex as different variations of bracketed statements result in pretty
    # different parse trees:
    #
    # with (open("file")) as f:                       # this is an asexpr_test
    #     ...
    #
    # with (open("file") as f):                       # this is an atom containing an
    #     ...                                         # asexpr_test
    #
    # with (open("file")) as f, (open("file")) as f:  # this is asexpr_test, COMMA,
    #     ...                                         # asexpr_test
    #
    # with (open("file") as f, open("file") as f):    # an atom containing a
    #     ...                                         # testlist_gexp which then
    #                                                 # contains multiple asexpr_test(s)
    if node.type == syms.atom:
        if _is_parenthesized_tuple(node.children[1]):
            # A tuple used as one context manager, like `with ((a, b)):`. Without
            # the outer parentheses it would read as two context managers.
            return
        if maybe_make_parens_invisible_in_atom(
            node,
            parent=parent,
            mode=mode,
            features=features,
            remove_brackets_around_comma=True,
        ):
            wrap_in_parentheses(parent, node, visible=False)
        inner = node.children[1]
        # The parentheses of a walrus nested in the atom are required.
        if isinstance(inner, Node) and not _is_parenthesized_walrus(inner):
            remove_with_parens(inner, node, mode=mode, features=features)
    elif node.type == syms.testlist_gexp:
        for child in node.children:
            # A tuple item keeps its parentheses, like `(a, b)` in `with (c, (a, b)):`
            if isinstance(child, Node) and not _is_parenthesized_tuple(child):
                remove_with_parens(child, node, mode=mode, features=features)
    elif node.type == syms.asexpr_test and not any(
        leaf.type == token.COLONEQUAL for leaf in node.leaves()
    ):
        if maybe_make_parens_invisible_in_atom(
            node.children[0],
            parent=node,
            mode=mode,
            features=features,
            remove_brackets_around_comma=True,
        ):
            wrap_in_parentheses(node, node.children[0], visible=False)


def _atom_has_magic_trailing_comma(node: LN, mode: Mode) -> bool:
    """Check if an atom node has a magic trailing comma.

    Returns True for single-element tuples with trailing commas like (a,),
    which should be preserved to maintain their tuple type.
    """
    if not mode.magic_trailing_comma:
        return False

    return is_one_tuple(node)


def _is_single_target(node: LN) -> bool:
    """Does `node` match CPython's `single_target` grammar rule?

    That rule covers a plain name, an attribute or subscript target, and any of
    those wrapped in parentheses -- everything `'(' single_target ')'` accepts.
    """
    if isinstance(node, Leaf):
        # Keywords such as `yield`, `None` and `True` are NAME leaves here, but
        # CPython's NAME token is an identifier only.
        return node.type == token.NAME and not keyword.iskeyword(node.value)

    if node.type == syms.atom:
        return (
            len(node.children) == 3
            and is_lpar_token(node.children[0])
            and _is_single_target(node.children[1])
        )

    if node.type == syms.power and node.children[0].type != token.AWAIT:
        trailer = node.children[-1]
        return trailer.type == syms.trailer and trailer.children[0].type in (
            token.DOT,
            token.LSQB,
        )

    return False


def _is_parenthesized_annotation_target(node: Node, child: Node) -> bool:
    """Does `child` need its parentheses to stay the target that `node` annotates?

    `(x): int = 5` and `x: int = 5` do not do the same thing: only the second one
    records `x` in `__annotations__`, because the parentheses make the target
    non-simple (`AnnAssign.simple` is 0). Dropping them changes what the module
    does at runtime, so they have to stay.

    An attribute or subscript target is non-simple with or without them, but it
    still needs them when it begins with a parenthesized target of its own.
    CPython's grammar tries `'(' single_target ')'` before
    `single_subscript_attribute_target` and commits to the first match, so
    `((obj).attr): int = 5` parses while `(obj).attr: int = 5` is a syntax error.
    """
    if len(node.children) < 2:
        return False

    annassign = node.children[1]
    if not isinstance(annassign, Node) or annassign.type != syms.annassign:
        return False

    # `((x)): int = 5` is non-simple too, so look through any nesting.
    target: LN = child
    while (
        isinstance(target, Node)
        and target.type == syms.atom
        and len(target.children) == 3
    ):
        target = target.children[1]

    if isinstance(target, Leaf):
        return target.type == token.NAME

    if target.type != syms.power:
        return False

    base = target.children[0]
    return (
        isinstance(base, Node)
        and base.type == syms.atom
        and len(base.children) == 3
        and is_lpar_token(base.children[0])
        and _is_single_target(base.children[1])
    )


def _atom_has_inner_comments(node: LN) -> bool:
    """Check if there are comments inside an atom's brackets."""
    if not isinstance(node, Node) or len(node.children) < 3:
        return False

    # The first child's prefix holds comments before the opening bracket.
    return any(
        "#" in leaf.prefix for child in node.children[1:] for leaf in child.leaves()
    )


def _is_atom_multiline(node: LN, *, ignore_trailing_comments: bool = False) -> bool:
    """Check if an atom node is multiline (indicating intentional formatting).

    With `ignore_trailing_comments`, a newline that only ends a comment trailing
    the previous token does not count: Black may move that comment out of the
    brackets, and the next pass would then see a one-line atom. A comment on its own
    line before the closing bracket does count, since it always stays on its own line.
    """
    if not isinstance(node, Node) or len(node.children) < 3:
        return False

    # Check the middle child (between LPAR and RPAR) for newlines in its subtree
    # The first child's prefix contains blank lines/comments before the opening paren
    middle = node.children[1]
    for child in middle.pre_order():
        if isinstance(child, Leaf) and "\n" in child.prefix:
            if ignore_trailing_comments:
                first_line, rest = child.prefix.split("\n", 1)
                if first_line.lstrip().startswith("#") and "\n" not in rest:
                    continue
            return True

    if ignore_trailing_comments:
        _, *own_lines = node.children[-1].prefix.split("\n")
        return any(line.lstrip().startswith("#") for line in own_lines)

    return False


def maybe_make_parens_invisible_in_atom(
    node: LN,
    parent: LN,
    mode: Mode,
    features: Collection[Feature],
    remove_brackets_around_comma: bool = False,
    allow_star_expr: bool = False,
    remove_generator_parens: bool = False,
    is_subscript: bool = False,
) -> bool:
    """If it's safe, make the parens in the atom `node` invisible, recursively.
    Additionally, remove repeated, adjacent invisible parens from the atom `node`
    as they are redundant.

    Returns whether the node should itself be wrapped in invisible parentheses.
    """
    can_remove_generator_parens = remove_generator_parens and is_generator(node)
    if (
        node.type not in (syms.atom, syms.expr)
        or is_empty_tuple(node)
        or is_one_tuple(node)
        or (is_tuple(node) and parent.type == syms.asexpr_test)
        or (
            is_tuple(node)
            and parent.type == syms.with_stmt
            and has_sibling_with_type(node, token.COMMA)
        )
        or (
            is_yield(node)
            and parent.type != syms.expr_stmt
            and (
                parent.type != syms.simple_stmt
                or Preview.remove_redundant_top_level_parentheses not in mode
            )
            and not (is_subscript and node.children[1].type == syms.atom)
        )
        or (
            # This condition tries to prevent removing non-optional brackets
            # around a tuple, however, can be a bit overzealous so we provide
            # and option to skip this check for `for` and `with` statements.
            not remove_brackets_around_comma
            and max_delimiter_priority_in_atom(node) >= COMMA_PRIORITY
            and not can_remove_generator_parens
            # The comma is in a yielded tuple, which gets its own parentheses
            and not (Preview.parenthesize_tuple_in_yield in mode and is_yield(node))
            # Remove parentheses around multiple exception types in except and
            # except* without as. See PEP 758 for details.
            and not (
                Feature.UNPARENTHESIZED_EXCEPT_TYPES in features
                # is a tuple
                and is_tuple(node)
                # has a parent node
                and node.parent is not None
                # parent is an except clause
                and node.parent.type == syms.except_clause
                # is not immediately followed by as clause
                and not (
                    node.next_sibling is not None
                    and is_name_token(node.next_sibling)
                    and node.next_sibling.value == "as"
                )
            )
        )
        or is_tuple_containing_walrus(node)
        or (not allow_star_expr and is_tuple_containing_star(node))
        or (not can_remove_generator_parens and is_generator(node))
        or (parent.type == syms.comparison and _is_disallowed_comparison_operand(node))
        or (
            parent.type == syms.simple_stmt and _is_implicitly_concatenated_string(node)
        )
    ):
        return False

    if is_walrus_assignment(node):
        if parent.type in [
            syms.comparison,
            syms.annassign,
            syms.expr_stmt,
            syms.assert_stmt,
            syms.return_stmt,
            syms.yield_arg,
            syms.yield_expr,
            syms.except_clause,
            syms.funcdef,
            syms.with_stmt,
            syms.testlist_gexp,
            syms.dictsetmaker,
            syms.tname,
            # these ones aren't useful to end users, but they do please fuzzers
            syms.for_stmt,
            syms.del_stmt,
            syms.simple_stmt,
        ]:
            return False

        if (
            is_subscript
            or (parent.type == syms.atom and parent.children[0].type == token.LBRACE)
        ) and Feature.BARE_SET_SUBSCRIPT_WALRUSES not in features:
            # A walrus in a subscript or set literal needs its parentheses before 3.10
            return False

    first = node.children[0]
    last = node.children[-1]
    if is_lpar_token(first) and is_rpar_token(last):
        middle = node.children[1]
        # make parentheses invisible
        if (
            # If the prefix of `middle` includes a type comment with
            # ignore annotation, then we do not remove the parentheses
            not is_type_ignore_comment_string(middle.prefix.strip(), mode=mode)
        ):
            first.value = ""
            last.value = ""
        maybe_make_parens_invisible_in_atom(
            middle,
            parent=parent,
            mode=mode,
            features=features,
            remove_brackets_around_comma=remove_brackets_around_comma,
            allow_star_expr=allow_star_expr,
            remove_generator_parens=remove_generator_parens,
            is_subscript=is_subscript,
        )

        if is_atom_with_invisible_parens(middle):
            # Strip the invisible parens from `middle` by replacing
            # it with the child in-between the invisible parens
            middle.replace(middle.children[1])

            if middle.children[0].prefix.strip():
                # Preserve comments before first paren
                middle.children[1].prefix = (
                    middle.children[0].prefix + middle.children[1].prefix
                )

            if middle.children[-1].prefix.strip():
                # Preserve comments before last paren
                last.prefix = middle.children[-1].prefix + last.prefix

        return False

    return True


def should_split_line(line: Line, opening_bracket: Leaf) -> bool:
    """Should `line` be immediately split with `delimiter_split()` after RHS?"""

    if not (opening_bracket.parent and opening_bracket.value in "[{("):
        return False

    # We're essentially checking if the body is delimited by commas and there's more
    # than one of them (we're excluding the trailing comma and if the delimiter priority
    # is still commas, that means there's more).
    exclude = set()
    trailing_comma = False
    try:
        last_leaf = line.leaves[-1]
        if last_leaf.type == token.COMMA:
            trailing_comma = True
            exclude.add(id(last_leaf))
        max_priority = line.bracket_tracker.max_delimiter_priority(exclude=exclude)
    except (IndexError, ValueError):
        return False

    return max_priority == COMMA_PRIORITY and (
        (line.mode.magic_trailing_comma and trailing_comma)
        # always explode imports
        or opening_bracket.parent.type in {syms.atom, syms.import_from}
    )


def generate_trailers_to_omit(line: Line, line_length: int) -> Iterator[set[LeafID]]:
    """Generate sets of closing bracket IDs that should be omitted in a RHS.

    Brackets can be omitted if the entire trailer up to and including
    a preceding closing bracket fits in one line.

    Yielded sets are cumulative (contain results of previous yields, too).  First
    set is empty, unless the line should explode, in which case bracket pairs until
    the one that needs to explode are omitted.
    """

    omit: set[LeafID] = set()
    if not line.magic_trailing_comma:
        yield omit

    length = 4 * line.depth
    opening_bracket: Leaf | None = None
    closing_bracket: Leaf | None = None
    inner_brackets: set[LeafID] = set()
    for index, leaf, leaf_length in line.enumerate_with_length(is_reversed=True):
        length += leaf_length
        if length > line_length:
            break

        has_inline_comment = leaf_length > len(leaf.value) + len(leaf.prefix)
        if (
            has_inline_comment
            and leaf.type != STANDALONE_COMMENT
            and closing_bracket is None
            and line.magic_trailing_comma
            and Preview.fix_magic_trailing_comma_trailer_split in line.mode
        ):
            # A comment on or after the last trailer's closing bracket ends up
            # after the tail whichever trailers are omitted, so it shouldn't stop
            # us from keeping them on the closing line of the magic trailing
            # comma's brackets. It isn't always on the last leaf, which can also be
            # an invisible parenthesis or the colon of a compound statement.
            has_inline_comment = False
            # `leaf_length` doesn't include the two spaces before each comment.
            length += 2 * len(line.comments_after(leaf))
        if leaf.type == STANDALONE_COMMENT or has_inline_comment:
            break

        if opening_bracket:
            if leaf is opening_bracket:
                opening_bracket = None
            elif leaf.type in CLOSING_BRACKETS:
                prev = line.leaves[index - 1] if index > 0 else None
                if (
                    prev
                    and prev.type == token.COMMA
                    and leaf.opening_bracket is not None
                    and not is_one_sequence_between(
                        leaf.opening_bracket, leaf, line.leaves
                    )
                ):
                    # Never omit bracket pairs with trailing commas.
                    # We need to explode on those.
                    break

                inner_brackets.add(id(leaf))
        elif leaf.type in CLOSING_BRACKETS:
            prev = line.leaves[index - 1] if index > 0 else None
            if prev and prev.type in OPENING_BRACKETS:
                # Empty brackets would fail a split so treat them as "inner"
                # brackets (e.g. only add them to the `omit` set if another
                # pair of brackets was good enough.
                inner_brackets.add(id(leaf))
                continue

            if closing_bracket:
                omit.add(id(closing_bracket))
                omit.update(inner_brackets)
                inner_brackets.clear()
                yield omit

            if (
                prev
                and prev.type == token.COMMA
                and leaf.opening_bracket is not None
                and not is_one_sequence_between(leaf.opening_bracket, leaf, line.leaves)
            ):
                # Never omit bracket pairs with trailing commas.
                # We need to explode on those.
                break

            if leaf.value:
                opening_bracket = leaf.opening_bracket
                closing_bracket = leaf


def _over_length_only_due_to_bracket_comment(
    line: Line, mode: Mode, allowed_brackets: Collection[int] = OPENING_BRACKETS
) -> bool:
    """Return True if `line` only exceeds `mode.line_length` because of an inline
    comment attached to an opening bracket.

    This is the shape produced by issues #4733 and #3681:
    a comment inside brackets renders at the end of the head line after Black
    splits the statement, pushing it past the limit. If the line without the
    comment fits within `mode.line_length`, rejecting an omit-based split does
    not prevent the line from exceeding the limit and causes unnecessary
    splitting of other trailers (issue #3681).
    """
    if not line.leaves:
        return False
    # The over-length must be caused entirely by a trailing comment.
    indent = "    " * line.depth
    leaves_iter = iter(line.leaves)
    first = next(leaves_iter)
    text_without_comments = f"{first.prefix}{indent}{first.value}"
    text_without_comments += "".join(str(leaf) for leaf in leaves_iter)
    if str_width(text_without_comments) > mode.line_length:
        return False
    # And the comment must be attached to an opening bracket.
    for leaf_id, comments in line.comments.items():
        if not comments:
            continue
        leaf = next((lf for lf in line.leaves if id(lf) == leaf_id), None)
        if leaf is None or leaf.type not in allowed_brackets:
            return False
    return True


def _over_length_only_due_to_subscript_comment(line: Line, mode: Mode) -> bool:
    return _over_length_only_due_to_bracket_comment(
        line, mode, allowed_brackets={token.LSQB}
    )


def run_transformer(
    line: Line,
    transform: Transformer,
    mode: Mode,
    features: Collection[Feature],
    *,
    line_str: str = "",
) -> list[Line]:
    if not line_str:
        line_str = line_to_string(line)
    # A visible optional paren after the transform means the split already used
    # it. Parens nested in the line (around dict values) can turn visible in a
    # sub-line's split instead, so they don't count.
    optional_parens = [
        bracket
        for bracket in line.bracket_tracker.invisible
        if bracket.bracket_depth == 0
    ]
    # A standalone comment can split `line` in the middle of an element. Only `line`
    # knows what comes next: the tree still has trailing commas that were removed.
    features_set = set(features)
    is_continued: dict[LeafID, bool] = {}
    if (
        Feature.FORBID_TRAILING_COMMA in features_set
        or line.contains_standalone_comments()
    ):
        code_leaves = [leaf for leaf in line.leaves if not _is_comment(leaf)]
        is_continued = {
            id(leaf): _is_element_continued(leaf, next_leaf)
            for leaf, next_leaf in pairwise(code_leaves)
        }
    result: list[Line] = []
    for transformed_line in transform(line, features, mode):
        transformed_line_str = line_to_string(transformed_line)
        if transformed_line_str == line_str:
            raise CannotTransform("Line transformer returned an unchanged result")

        line_features = features_set
        if (
            is_continued
            and (last_leaf_idx := _get_last_non_comment_leaf(transformed_line))
            is not None
        ):
            # The last leaf of `line` isn't in here, it's continued if `line` is
            continued = is_continued.get(id(transformed_line.leaves[last_leaf_idx]))
            if continued:
                line_features = features_set | {Feature.FORBID_TRAILING_COMMA}
            elif continued is not None:
                line_features = features_set - {Feature.FORBID_TRAILING_COMMA}

        result.extend(
            transform_line(
                transformed_line,
                mode=mode,
                features=line_features,
                line_str=transformed_line_str,
            )
        )

    if (
        Feature.FORCE_OPTIONAL_PARENTHESES in features_set
        or transform is not right_hand_split_with_omits
        or not line.bracket_tracker.invisible
        or any(bracket.value for bracket in optional_parens)
        or line.contains_multiline_strings()
        or result[0].contains_uncollapsable_type_comments()
        or result[0].contains_unsplittable_type_ignore()
        or is_line_short_enough(result[0], mode=mode)
        # result[0] only exceeds the length because of a comment attached to a
        # subscript opening bracket.  Taking the FORCE_OPTIONAL_PARENTHESES
        # "second opinion" wraps the annotation in extra invisible parens and
        # migrates the comment outside the subscript, which then oscillates with
        # a deeper-bracket split on the next formatter pass (issue #4733).
        or _over_length_only_due_to_subscript_comment(result[0], mode)
    ):
        return result

    # A recursive transform can detach leaves from the original tree. In
    # particular, merging raw strings on a split line replaces the trailing
    # comma, preventing the retry that split the string in the first place
    # (#5905). In that case use the transformed leaves, if still attached.
    retry_lines = [line]
    if any(
        leaf.parent is None
        for leaf in line.leaves
        if (
            Preview.parenthesize_expressions_with_comments not in mode
            or leaf.type != STANDALONE_COMMENT
        )
    ):
        if Preview.string_processing not in mode or any(
            leaf.parent is None and leaf.type != token.COMMA
            for part in result
            for leaf in part.leaves
        ):
            return result
        # Lines produced by the string transformers can carry comments keyed by
        # leaves they no longer contain; append_leaves() would drop those.
        if any(
            leaf_id not in {id(leaf) for leaf in part.leaves}
            for part in result
            for leaf_id, comments in part.comments.items()
            if comments
        ):
            return result
        merger = StringMerger(mode.line_length, mode.string_normalization)
        merged_raw_strings = [
            leaf.value
            for part in result
            for leaf in part.leaves
            if leaf.type == token.STRING
            and "r" in get_string_prefix(leaf.value).lower()
            and merger.has_custom_splits(leaf.value)
        ]
        if not merged_raw_strings:
            return result
        # Retry as if the merged literals were the input. Keeping their old
        # split points could make an otherwise unsplittable string fit.
        for value in merged_raw_strings:
            merger.pop_custom_splits(value)
        retry_lines = result

    line_copy = line.clone()
    for part in retry_lines:
        append_leaves(line_copy, part, part.leaves)
    features_fop = features_set | {Feature.FORCE_OPTIONAL_PARENTHESES}
    second_opinion = run_transformer(
        line_copy, transform, mode, features_fop, line_str=line_str
    )
    if all(
        is_line_short_enough(ln, mode=mode)
        for ln in second_opinion
        if (
            Preview.parenthesize_expressions_with_comments not in mode
            or not ln.is_comment
        )
    ):
        result = second_opinion
    return result
