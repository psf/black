import re
from collections.abc import Collection, Iterator
from dataclasses import dataclass
from functools import lru_cache
from typing import Final, Union

import pytokens
from pytokens import TokenType

from black.mode import Mode, Preview
from black.nodes import (
    CLOSING_BRACKETS,
    OPENING_BRACKETS,
    STANDALONE_COMMENT,
    STATEMENT,
    WHITESPACE,
    container_of,
    first_leaf_of,
    is_type_comment_string,
    is_type_ignore_comment_string,
    last_leaf,
    make_simple_prefix,
    preceding_leaf,
    syms,
)
from blib2to3.pgen2 import token
from blib2to3.pytree import Leaf, Node

# types
LN = Union[Leaf, Node]

FMT_OFF: Final = {"# fmt: off", "# fmt:off", "# yapf: disable"}
FMT_SKIP: Final = {"# fmt: skip", "# fmt:skip"}
FMT_ON: Final = {"# fmt: on", "# fmt:on", "# yapf: enable"}

# Compound statements we care about for fmt: skip handling
# (excludes except_clause and case_block which aren't standalone compound statements)
_COMPOUND_STATEMENTS: Final = STATEMENT - {syms.except_clause, syms.case_block}

COMMENT_EXCEPTIONS = " !:#'"
_COMMENT_PREFIX = "# "
_COMMENT_LIST_SEPARATOR = ";"


@dataclass
class ProtoComment:
    """Describes a piece of syntax that is a comment.

    It's not a :class:`blib2to3.pytree.Leaf` so that:

    * it can be cached (`Leaf` objects should not be reused more than once as
      they store their lineno, column, prefix, and parent information);
    * `newlines` and `consumed` fields are kept separate from the `value`. This
      simplifies handling of special marker comments like ``# fmt: off/on``.
    """

    type: int  # token.COMMENT or STANDALONE_COMMENT
    value: str  # content of the comment
    newlines: int  # how many newlines before the comment
    consumed: int  # how many characters of the original leaf's prefix did we consume
    form_feed: bool  # is there a form feed before the comment
    original_line: str  # Includes source indentation and trailing whitespace
    lines_before_leaf: int  # Physical line distance from this comment to its leaf


def generate_comments(
    leaf: Leaf, mode: Mode, *, block_depth: int | None = None
) -> Iterator[Leaf]:
    """Clean the prefix of the `leaf` and generate comments from it, if any.

    Comments in lib2to3 are shoved into the whitespace prefix.  This happens
    in `pgen2/driver.py:Driver.parse_tokens()`.  This was a brilliant implementation
    move because it does away with modifying the grammar to include all the
    possible places in which comments can be placed.

    The sad consequence for us though is that comments don't "belong" anywhere.
    This is why this function generates simple parentless Leaf objects for
    comments.  We simply don't know what the correct parent should be.

    No matter though, we can live without this.  We really only need to
    differentiate between inline and standalone comments.  The latter don't
    share the line with any code.

    Inline comments are emitted as regular token.COMMENT leaves.  Standalone
    are emitted with a fake STANDALONE_COMMENT token identifier.

    Pass the block depth to keep comments outside the selected lines as written,
    accounting for the indentation the line renderer will add.
    """
    comments = list_comments(
        leaf.prefix, is_endmarker=leaf.type == token.ENDMARKER, mode=mode
    )
    selected = leaf.line_ranges_selected
    for pc in comments:
        prefix = make_simple_prefix(pc.newlines, pc.form_feed)
        if (
            block_depth is not None
            and selected is not None
            and leaf.line_ranges_first_lineno - pc.lines_before_leaf not in selected
        ):
            yield Leaf(
                pc.type,
                pc.original_line.removeprefix("    " * block_depth),
                prefix=prefix,
                line_ranges_selected=selected,
            )
        else:
            yield Leaf(pc.type, pc.value, prefix=prefix)
    normalize_trailing_prefix(leaf, comments[-1].consumed if comments else 0)


@lru_cache(maxsize=4096)
def _list_comments_cached(
    prefix: str, *, is_endmarker: bool, mode: Mode
) -> list[ProtoComment]:
    result: list[ProtoComment] = []
    consumed = 0
    nlines = 0
    ignored_lines = 0
    form_feed = False
    lines = re.split("\r?\n|\r", prefix)
    for index, full_line in enumerate(lines):
        consumed += len(full_line) + 1  # adding the length of the split '\n'
        line = full_line.lstrip()
        if index and line == "\\":
            # A backslash on a line by itself, continuing the escaped newline on
            # the line above. It only stays in the prefix so code written back as
            # is keeps it; for comments it counts as an empty line.
            full_line = line = ""
        if not line:
            nlines += 1
            if "\f" in full_line:
                form_feed = True
        if not line.startswith("#"):
            # Escaped newlines outside of a comment are not really newlines at
            # all. We treat a single-line comment following an escaped newline
            # as a simple trailing comment.
            if line.endswith("\\"):
                ignored_lines += 1
            continue

        if index == ignored_lines and not is_endmarker:
            comment_type = token.COMMENT  # simple trailing comment
        else:
            comment_type = STANDALONE_COMMENT
        comment = make_comment(line, mode=mode)
        result.append(
            ProtoComment(
                type=comment_type,
                value=comment,
                newlines=nlines,
                consumed=consumed,
                form_feed=form_feed,
                original_line=full_line,
                lines_before_leaf=len(lines) - 1 - index,
            )
        )
        form_feed = False
        nlines = 0
    return result


def list_comments(prefix: str, *, is_endmarker: bool, mode: Mode) -> list[ProtoComment]:
    """Return a list of :class:`ProtoComment` objects parsed from the given `prefix`."""
    if not prefix or "#" not in prefix:
        return []
    return _list_comments_cached(prefix, is_endmarker=is_endmarker, mode=mode)


def normalize_trailing_prefix(leaf: LN, total_consumed: int) -> None:
    """Normalize the prefix that's left over after generating comments.

    Note: don't use backslashes for formatting or you'll lose your voting rights.
    """
    remainder = leaf.prefix[total_consumed:]
    if "\\" not in remainder:
        nl_count = remainder.count("\n")
        form_feed = "\f" in remainder and remainder.endswith("\n")
        leaf.prefix = make_simple_prefix(nl_count, form_feed)
        return

    leaf.prefix = ""


def make_comment(content: str, mode: Mode) -> str:
    """Return a consistently formatted comment from the given `content` string.

    All comments (except for "##", "#!", "#:", '#'") should have a single
    space between the hash sign and the content.

    If `content` didn't start with a hash sign, one is provided.

    Comments containing fmt directives are preserved exactly as-is to respect
    user intent (e.g., `#no space # fmt: skip` stays as-is).
    """
    content = content.rstrip()
    if not content:
        return "#"

    # Preserve comments with fmt directives exactly as-is
    if content.startswith("#") and contains_fmt_directive(content):
        return content

    if content[0] == "#":
        content = content[1:]
    if (
        content
        and content[0] == "\N{NO-BREAK SPACE}"
        and not is_type_comment_string("# " + content.lstrip(), mode=mode)
    ):
        content = " " + content[1:]  # Replace NBSP by a simple space
    if (
        content
        and "\N{NO-BREAK SPACE}" not in content
        and is_type_comment_string("#" + content, mode=mode)
    ):
        type_part, value_part = content.split(":", 1)
        content = type_part.strip() + ": " + value_part.strip()

    if content and content[0] not in COMMENT_EXCEPTIONS:
        content = " " + content
    return "#" + content


def normalize_fmt_off(
    node: Node, mode: Mode, lines: Collection[tuple[int, int]]
) -> None:
    """Convert content between `# fmt: off`/`# fmt: on` into standalone comments."""
    # Walk the leaves once and resume scanning from the last converted position
    # instead of restarting from the root for every pair. Converting a pair only
    # mutates the tree at or after the converted leaf, so earlier leaves never
    # need to be revisited.
    leaves = list(node.leaves())
    # Per-parent hint of where the previous conversion removed a child, so the
    # left-to-right removals below don't rescan each parent's children list from
    # index 0 every time (quadratic when a file has many `# fmt: off` blocks
    # sharing one parent).
    search_hints: dict[int, int] = {}
    i = 0
    while i < len(leaves):
        i = convert_one_fmt_off_pair(node, leaves, i, mode, lines, search_hints)


def _should_process_fmt_comment(
    comment: ProtoComment, leaf: Leaf
) -> tuple[bool, bool, bool]:
    """Check if comment should be processed for fmt handling.

    Returns (should_process, is_fmt_off, is_fmt_skip).
    """
    is_fmt_skip = contains_fmt_directive(comment.value, FMT_SKIP)
    # `# fmt: skip` wins over `# fmt: off` / `# yapf: disable` in the same comment,
    # like it does in `generate_ignored_nodes()`.
    is_fmt_off = not is_fmt_skip and contains_fmt_directive(comment.value, FMT_OFF)

    if not is_fmt_off and not is_fmt_skip:
        return False, False, False

    # Invalid use when `# fmt: off` is applied before a closing bracket
    if is_fmt_off and leaf.type in CLOSING_BRACKETS:
        return False, False, False

    return True, is_fmt_off, is_fmt_skip


def _is_valid_standalone_fmt_comment(
    comment: ProtoComment, leaf: Leaf, is_fmt_off: bool, is_fmt_skip: bool
) -> bool:
    """Check if comment is a valid standalone fmt directive.

    We only want standalone comments. If there's no previous leaf or if
    the previous leaf is indentation, it's a standalone comment in disguise.
    """
    prev = preceding_leaf(leaf)
    if comment.type == STANDALONE_COMMENT:
        # `# fmt: skip` applies to the code on its line, so on a line of its own
        # between statements it skips nothing, not the statement above either.
        # Neither does it after a line that is already skipped.
        return not (
            is_fmt_skip
            and prev is not None
            and (
                prev.type in WHITESPACE
                or prev.fmt_pass_converted_first_leaf is not None
            )
        )

    if not prev:
        return True

    # Treat STANDALONE_COMMENT nodes as whitespace for check
    if is_fmt_off and prev.type not in WHITESPACE and prev.type != STANDALONE_COMMENT:
        return False
    if is_fmt_skip and prev.type in WHITESPACE:
        return False

    return True


def _handle_comment_only_fmt_block(
    leaf: Leaf,
    comment: ProtoComment,
    previous_consumed: int,
    mode: Mode,
) -> bool:
    """Handle fmt:off/on blocks that contain only comments.

    Returns True if a block was converted, False otherwise.
    """
    all_comments = list_comments(leaf.prefix, is_endmarker=False, mode=mode)

    # Find the first fmt:off and its matching fmt:on
    fmt_off_idx = None
    fmt_on_idx = None
    for idx, c in enumerate(all_comments):
        if fmt_off_idx is None and contains_fmt_directive(c.value, FMT_OFF):
            fmt_off_idx = idx
        if (
            fmt_off_idx is not None
            and idx > fmt_off_idx
            and contains_fmt_directive(c.value, FMT_ON)
        ):
            fmt_on_idx = idx
            break

    # Only proceed if we found both directives
    if fmt_on_idx is None or fmt_off_idx is None:
        return False

    comment = all_comments[fmt_off_idx]
    fmt_on_comment = all_comments[fmt_on_idx]
    original_prefix = leaf.prefix

    # Build the hidden value
    start_pos = comment.consumed
    end_pos = fmt_on_comment.consumed
    content_between_and_fmt_on = original_prefix[start_pos:end_pos]
    comment_value = comment.value
    if _is_kept_as_text(leaf):
        # Python keeps the comments of a nested f-string in the string, along with
        # their trailing whitespace
        comment_value = comment.original_line.lstrip()
    hidden_value = comment_value + "\n" + content_between_and_fmt_on

    if hidden_value.endswith("\n"):
        hidden_value = hidden_value[:-1]

    # Build the standalone comment prefix - preserve all content before fmt:off
    # including any comments that precede it
    if fmt_off_idx == 0:
        # No comments before fmt:off, use previous_consumed
        pre_fmt_off_consumed = previous_consumed
    else:
        # Use the consumed position of the last comment before fmt:off
        # This preserves all comments and content before the fmt:off directive
        pre_fmt_off_consumed = all_comments[fmt_off_idx - 1].consumed

    preceding_prefix = original_prefix[:pre_fmt_off_consumed]
    if fmt_off_idx > 0:
        preceding_prefix = preceding_prefix.lstrip("\r\n")

    standalone_comment_prefix = preceding_prefix + "\n" * comment.newlines

    fmt_off_prefix = original_prefix.split(comment.value)[0]
    if "\n" in fmt_off_prefix:
        fmt_off_prefix = fmt_off_prefix.split("\n")[-1]
    standalone_comment_prefix += fmt_off_prefix

    # Update leaf prefix
    leaf.prefix = original_prefix[fmt_on_comment.consumed :]

    if _is_in_fstring(leaf):
        # The f-string is written out as it is in the tree, so keep the whitespace
        # around the block as written, including the newline after `# fmt: on`
        comment_start = comment.consumed - len(comment.original_line.lstrip()) - 1
        standalone_comment_prefix = original_prefix[:comment_start]
        leaf.prefix = original_prefix[fmt_on_comment.consumed - 1 :]

    # Insert the STANDALONE_COMMENT. If `leaf` starts the target of an assignment,
    # insert it before the whole target. Inside the target it would end up within
    # the invisible parentheses added around it (e.g. `a, b = c`), and every pass
    # would add blank lines before the comment.
    node: LN = leaf
    while (
        node.parent is not None
        and node.parent.children[0] is node
        and node.parent.type not in {syms.expr_stmt, syms.simple_stmt}
    ):
        node = node.parent
    if node.parent is None or node.parent.type != syms.expr_stmt:
        node = leaf
    parent = node.parent
    assert parent is not None, "INTERNAL ERROR: fmt: on/off handling (prefix only)"

    leaf_idx = None
    for idx, child in enumerate(parent.children):
        if child is node:
            leaf_idx = idx
            break

    assert leaf_idx is not None, "INTERNAL ERROR: fmt: on/off handling (leaf index)"

    parent.insert_child(
        leaf_idx,
        Leaf(
            STANDALONE_COMMENT,
            hidden_value,
            prefix=standalone_comment_prefix,
            fmt_pass_converted_first_leaf=None,
        ),
    )
    return True


def convert_one_fmt_off_pair(
    node: Node,
    leaves: list[Leaf],
    start: int,
    mode: Mode,
    lines: Collection[tuple[int, int]],
    search_hints: dict[int, int] | None = None,
) -> int:
    """Convert content of a single `# fmt: off`/`# fmt: on` into a standalone comment.

    Scans `leaves` starting at `start`. Returns the index to resume scanning from:
    the index of the leaf that was just converted (so further directives on the same
    leaf are reconsidered), or ``len(leaves)`` when no further pair is found.
    """
    for idx in range(start, len(leaves)):
        leaf = leaves[idx]
        # A previous conversion may have detached this leaf from the tree (e.g. it
        # was absorbed into a fmt: off block); such leaves are already handled.
        if not _is_attached(leaf, node):
            continue

        # Skip STANDALONE_COMMENT nodes that were created by fmt:off/on/skip processing
        # to avoid reprocessing them in subsequent iterations
        if leaf.type == STANDALONE_COMMENT and hasattr(
            leaf, "fmt_pass_converted_first_leaf"
        ):
            continue

        previous_consumed = 0
        for comment in list_comments(leaf.prefix, is_endmarker=False, mode=mode):
            should_process, is_fmt_off, is_fmt_skip = _should_process_fmt_comment(
                comment, leaf
            )
            if not should_process:
                previous_consumed = comment.consumed
                continue

            if not _is_valid_standalone_fmt_comment(
                comment, leaf, is_fmt_off, is_fmt_skip
            ):
                previous_consumed = comment.consumed
                continue

            ignored_nodes = list(generate_ignored_nodes(leaf, comment, mode))

            # Handle comment-only blocks
            if not ignored_nodes and is_fmt_off:
                if _handle_comment_only_fmt_block(
                    leaf, comment, previous_consumed, mode
                ):
                    return idx
                continue

            # Need actual nodes to process
            if not ignored_nodes:
                continue

            # Handle regular fmt blocks

            _handle_regular_fmt_block(
                ignored_nodes,
                comment,
                previous_consumed,
                is_fmt_skip,
                lines,
                leaf,
                mode,
                search_hints,
            )
            return idx

    return len(leaves)


def _is_attached(leaf: Leaf, root: Node) -> bool:
    """Return whether `leaf` is still reachable from `root` through its parents."""
    current: LN | None = leaf
    while current is not None:
        if current is root:
            return True
        current = current.parent
    return False


def _remove_preceding_newline_for_comment(result: str) -> str:
    comment_line_start = result.rfind("\n") + 1
    comment_start = result.find("#", comment_line_start)
    if comment_start < 0:
        return result

    newline_before_comment = result.rfind("\n", 0, comment_start)
    if newline_before_comment >= 0 and result[
        newline_before_comment + 1 :
    ].lstrip().startswith("#"):
        return result[:newline_before_comment] + result[newline_before_comment + 1 :]
    return result


def _is_fmt_off_region_before_newline(leaf: Leaf) -> bool:
    """Return whether `leaf` holds code hidden by `# fmt: off` that ends its line.

    Unlike code hidden by `# fmt: skip` or a comment-only `# fmt: off` block, which
    take the newline after their last comment, a `# fmt: off` region leaves the
    newline after it in the prefix of the next leaf, even when it ends with the
    comments that end the region. In an f-string, a comment-only block leaves it
    there too.
    """
    if leaf.fmt_pass_converted_first_leaf is None:
        if not _is_in_fstring(leaf):
            return False
    elif not (
        contains_fmt_directive(leaf.value.partition("\n")[0], FMT_OFF)
        or (
            _is_in_fstring(leaf)
            and contains_fmt_directive(leaf.value.rpartition("\n")[2], FMT_SKIP)
        )
    ):
        return False

    node: LN | None = leaf
    while node is not None and node.next_sibling is None:
        node = node.parent
    if node is None or node.next_sibling is None:
        return False

    next_leaf = first_leaf_of(node.next_sibling)
    return next_leaf is not None and next_leaf.prefix.startswith("\n")


def _needs_newline_after(hidden: Leaf, next_node: LN | None) -> bool:
    """Return whether the code in `hidden` must end its line before `next_node`.

    This is checked when both are hidden again by an outer `# fmt: skip` or
    `# fmt: off`.
    """
    if next_node is None:
        return True
    if hidden.fmt_pass_converted_first_leaf is None:
        # A comment-only fmt:off/on block ends with the `# fmt: on` comment
        return True
    if isinstance(next_node, Leaf) and next_node.type == STANDALONE_COMMENT:
        return True
    if _is_fmt_off_region_before_newline(hidden):
        # The newline is already in the prefix of the next leaf
        return False
    # The newline ends a trailing comment, like `B,  # fmt: skip` in a class header:
    # it was taken along with the comment from the prefix of `)`
    return "\n" in next_node.prefix or "#" in str(hidden).rpartition("\n")[2]


def _is_in_fstring(leaf: Leaf) -> bool:
    """Is `leaf` in an f-string or t-string field?"""
    node: LN | None = leaf.parent
    while node is not None:
        if node.type in {syms.fstring, syms.tstring}:
            return True
        node = node.parent
    return False


def _is_kept_as_text(leaf: Leaf) -> bool:
    """Is the prefix of `leaf` in code that Python also keeps as text?

    Python keeps the source of the expression in a t-string field, and in an f-string
    field with `=` like `f"{a + b = }"`, up to the `!` or `:` of the field. That text
    includes the whitespace around comments.
    """
    node: LN = leaf
    while node.parent is not None:
        field = node.parent
        if field.type in {
            syms.fstring_replacement_field,
            syms.tstring_replacement_field,
        }:
            # Fields in the format spec of a t-string field aren't interpolations
            is_interpolation = (
                field.type == syms.tstring_replacement_field
                and field.parent is not None
                and field.parent.type == syms.tstring
            )
            if is_interpolation or any(
                child.type == token.EQUAL for child in field.children
            ):
                for child in field.children:
                    if child is node:
                        return True
                    if child.type in {token.BANG, token.COLON}:
                        break
        node = field
    return False


def _handle_regular_fmt_block(
    ignored_nodes: list[LN],
    comment: ProtoComment,
    previous_consumed: int,
    is_fmt_skip: bool,
    lines: Collection[tuple[int, int]],
    leaf: Leaf,
    mode: Mode,
    search_hints: dict[int, int] | None = None,
) -> None:
    """Handle fmt blocks with actual AST nodes."""
    first = ignored_nodes[0]  # Can be a container node with the `leaf`.
    parent = first.parent
    prefix = first.prefix
    trailing_comments = (
        "" if is_fmt_skip else _take_comments_ending_fmt_off(ignored_nodes[-1], mode)
    )

    if is_fmt_skip:
        first.prefix = ""
        standalone_comment_prefix = prefix
    else:
        first.prefix = prefix[comment.consumed :]
        standalone_comment_prefix = prefix[:previous_consumed] + "\n" * comment.newlines

    # Ensure STANDALONE_COMMENT nodes have trailing newlines when stringified
    # This prevents multiple fmt: skip comments from being concatenated on one line
    def stringify_standalone_comment(node: Leaf, next_node: LN | None) -> str:
        node_str = str(node)
        if not node_str.endswith("\n") and _needs_newline_after(node, next_node):
            node_str += "\n"
        return node_str

    parts = []
    for node_index, node in enumerate(ignored_nodes):
        if isinstance(node, Leaf) and node.type == STANDALONE_COMMENT:
            next_node = (
                ignored_nodes[node_index + 1]
                if node_index + 1 < len(ignored_nodes)
                else None
            )
            parts.append(stringify_standalone_comment(node, next_node))
        elif isinstance(node, Node):
            # For nodes that might contain STANDALONE_COMMENT leaves,
            # we need custom stringify
            has_standalone = any(
                leaf.type == STANDALONE_COMMENT for leaf in node.leaves()
            )
            if has_standalone:
                # Stringify node with STANDALONE_COMMENT leaves having trailing newlines
                def stringify_node(n: LN, next_node: LN | None = None) -> str:
                    if isinstance(n, Leaf):
                        if n.type == STANDALONE_COMMENT:
                            result = n.prefix + n.value
                            if _is_fmt_off_region_before_newline(n):
                                # The newline is in the prefix of the next leaf
                                return result
                            if (
                                isinstance(next_node, Leaf)
                                and next_node.type in CLOSING_BRACKETS
                                and "\n" in n.value
                            ):
                                result = _remove_preceding_newline_for_comment(result)
                            # The newline ends a trailing comment. A skipped block
                            # that ends in code, like the `)` of an inner
                            # `(  # fmt: skip` block, is followed by its own source.
                            last_line = result.rpartition("\n")[2]
                            if not result.endswith("\n") and "#" in last_line:
                                result += "\n"
                            return result
                        return str(n)
                    else:
                        # For nested nodes, recursively process children
                        children = n.children
                        next_children = [*children[1:], None]
                        return "".join(
                            stringify_node(child, next_child)
                            for child, next_child in zip(
                                children, next_children, strict=True
                            )
                        )

                parts.append(stringify_node(node))
            else:
                parts.append(str(node))
        else:
            parts.append(str(node))

    hidden_value = "".join(parts) + trailing_comments
    if not is_fmt_skip:
        endmarker, dedents = _get_endmarker_and_dedents(ignored_nodes[-1])
        eof_nodes: list[Leaf] = [*dedents, endmarker] if endmarker is not None else []
        has_fmt_on = any(
            contains_fmt_directive(c.value, FMT_ON)
            for eof_node in eof_nodes
            for c in list_comments(
                eof_node.prefix,
                is_endmarker=eof_node.type == token.ENDMARKER,
                mode=mode,
            )
        )
        if eof_nodes and not has_fmt_on:
            hidden_value += "".join(eof_node.prefix for eof_node in eof_nodes)
            for eof_node in eof_nodes:
                eof_node.prefix = ""
    comment_lineno = leaf.lineno - comment.newlines
    leaf_is_ignored = any(
        ignored is leaf
        or (
            isinstance(ignored, Node)
            and any(child is leaf for child in ignored.leaves())
        )
        for ignored in ignored_nodes
    )

    if not is_fmt_skip:
        fmt_off_prefix = ""
        comment_value = comment.value
        if _is_kept_as_text(leaf):
            # Python keeps the whitespace before the comment in the string. It also
            # keeps the comments of a nested f-string, with their trailing whitespace.
            comment_value = comment.original_line.lstrip()
            comment_start = comment.consumed - len(comment_value) - 1
            standalone_comment_prefix = prefix[:comment_start]
        elif len(lines) > 0 and not any(
            line[0] <= comment_lineno <= line[1] for line in lines
        ):
            # keeping indentation of comment by preserving original whitespaces.
            fmt_off_prefix = prefix.split(comment.value)[0]
            if "\n" in fmt_off_prefix:
                fmt_off_prefix = fmt_off_prefix.split("\n")[-1]
        standalone_comment_prefix += fmt_off_prefix
        hidden_value = comment_value + "\n" + hidden_value

    if is_fmt_skip and not leaf_is_ignored:
        whitespace = comment.original_line.partition("#")[0]
        hidden_value += "\n" * comment.newlines + whitespace + comment.value

    if hidden_value.endswith("\n"):
        # That happens when one of the `ignored_nodes` ended with a NEWLINE
        # leaf (possibly followed by a DEDENT).
        hidden_value = hidden_value[:-1]

    first_idx: int | None = None
    for ignored in ignored_nodes:
        ignored_parent = ignored.parent
        hint = (
            search_hints.get(id(ignored_parent), 0)
            if search_hints is not None and ignored_parent is not None
            else 0
        )
        index = ignored.remove(hint)
        if (
            index is not None
            and search_hints is not None
            and ignored_parent is not None
        ):
            search_hints[id(ignored_parent)] = index
        if first_idx is None:
            first_idx = index

    assert parent is not None, "INTERNAL ERROR: fmt: on/off handling (1)"
    assert first_idx is not None, "INTERNAL ERROR: fmt: on/off handling (2)"

    parent.insert_child(
        first_idx,
        Leaf(
            STANDALONE_COMMENT,
            hidden_value,
            prefix=standalone_comment_prefix,
            fmt_pass_converted_first_leaf=first_leaf_of(first),
        ),
    )


def _take_comments_ending_fmt_off(last_ignored: LN, mode: Mode) -> str:
    """Detach the comments that end a `# fmt: off` region inside brackets.

    The comments between the last ignored node and `# fmt: on` live in the prefix of
    the leaf after the region. So do all of its comments when that leaf is a closing
    bracket and the region runs to the end of the bracket without a `# fmt: on`.
    Return that part of the prefix and remove it from the leaf, so it is kept
    verbatim instead of being formatted.
    """
    last = last_leaf(last_ignored)
    if last is None or last.type in {token.NEWLINE, token.DEDENT}:
        # The region ends at statement level, where comments before `# fmt: on`
        # are left to the blank line handling.
        return ""

    node: LN | None = last_ignored
    while node is not None and node.next_sibling is None:
        node = node.parent
    if node is None or node.next_sibling is None:
        return ""

    next_leaf = first_leaf_of(node.next_sibling)
    if next_leaf is None:
        return ""

    consumed = 0
    fmt_on = False
    for comment in list_comments(next_leaf.prefix, is_endmarker=False, mode=mode):
        if contains_fmt_directive(comment.value, FMT_ON):
            fmt_on = True
            break
        consumed = comment.consumed
    if not consumed or not (fmt_on or next_leaf.type in CLOSING_BRACKETS):
        return ""

    # A comment always ends its line before the next leaf. Leave that newline in the
    # prefix, so whatever follows (`# fmt: on` or the leaf) stays on its own line.
    consumed -= 1
    trailing_comments = next_leaf.prefix[:consumed]
    next_leaf.prefix = next_leaf.prefix[consumed:]
    return trailing_comments


def _get_endmarker_and_dedents(node: LN) -> tuple[Leaf | None, list[Leaf]]:
    """Find the ENDMARKER leaf and intervening DEDENT leaves following `node`.

    If `node` is followed by non-dedent statements before reaching ENDMARKER,
    it is not at the end of the file, and `(None, [])` is returned.
    """
    dedents: list[Leaf] = []
    current: LN | None = node
    while current is not None:
        sibling = current.next_sibling
        if sibling is None:
            current = current.parent
            continue
        if sibling.type == token.DEDENT:
            assert isinstance(sibling, Leaf)
            dedents.append(sibling)
            current = sibling
            continue
        if sibling.type == token.ENDMARKER:
            assert isinstance(sibling, Leaf)
            return sibling, dedents
        return None, []
    return None, []


def generate_ignored_nodes(
    leaf: Leaf, comment: ProtoComment, mode: Mode
) -> Iterator[LN]:
    """Starting from the container of `leaf`, generate all leaves until `# fmt: on`.

    If comment is skip, returns leaf only.
    Stops at the end of the block.
    """
    if contains_fmt_directive(comment.value, FMT_SKIP):
        yield from _generate_ignored_nodes_from_fmt_skip(leaf, comment, mode)
        return
    container: LN | None = container_of(leaf)
    open_brackets = 0
    while container is not None and container.type != token.ENDMARKER:
        if is_fmt_on(container, mode=mode):
            return

        # fix for fmt: on in children
        if children_contains_fmt_on(container, mode=mode):
            for index, child in enumerate(container.children):
                if isinstance(child, Leaf) and is_fmt_on(child, mode=mode):
                    if child.type in CLOSING_BRACKETS:
                        # This means `# fmt: on` is placed at a different bracket level
                        # than `# fmt: off`. This is an invalid use, but as a courtesy,
                        # we include this closing bracket in the ignored nodes.
                        # The alternative is to fail the formatting.
                        yield child
                    return
                if (
                    child.type == token.INDENT
                    and index < len(container.children) - 1
                    and children_contains_fmt_on(
                        container.children[index + 1], mode=mode
                    )
                ):
                    # This means `# fmt: on` is placed right after an indentation
                    # level, and we shouldn't swallow the previous INDENT token.
                    return
                if children_contains_fmt_on(child, mode=mode):
                    return
                yield child
        else:
            if container.type == token.DEDENT and container.next_sibling is None:
                # This can happen when there is no matching `# fmt: on` comment at the
                # same level as `# fmt: on`. We need to keep this DEDENT.
                return
            if Preview.end_fmt_off_at_closing_bracket in mode:
                if container.type in CLOSING_BRACKETS:
                    if not open_brackets:
                        # This closes the brackets that `# fmt: off` is in. Without a
                        # `# fmt: on`, the region ends at the end of the brackets.
                        return
                    open_brackets -= 1
                elif container.type in OPENING_BRACKETS:
                    open_brackets += 1
            yield container
            container = container.next_sibling


def _find_compound_statement_context(parent: Node) -> Node | None:
    """Return the body node of a one-line compound statement with `# fmt: skip`.

    This handles one-line compound statements like:
        if condition: body  # fmt: skip

    where the body is a simple_stmt that is a direct child of the compound
    statement. A body on its own line sits in a suite instead:
        if condition:
            body  # fmt: skip

    and only that line is skipped, so the header is formatted as usual.
    """
    if parent.type != syms.simple_stmt:
        return None

    if not isinstance(parent.parent, Node):
        return None

    # Structure: compound_stmt -> simple_stmt
    if parent.parent.type in _COMPOUND_STATEMENTS:
        return parent

    return None


def _should_keep_compound_statement_inline(
    body_node: Node, simple_stmt_parent: Node
) -> bool:
    """Check if a compound statement should be kept on one line.

    Returns True only for compound statements with semicolon-separated bodies,
    like: if True: print("a"); print("b")  # fmt: skip
    """
    if body_node is not simple_stmt_parent:
        return False

    return any(leaf.type == token.SEMI for leaf in body_node.leaves())


def _get_compound_statement_header(
    body_node: Node, simple_stmt_parent: Node, *, ignored: Collection[LN] = ()
) -> list[LN]:
    """Get header nodes for a compound statement that should be preserved inline.

    Leaves of `ignored` are left out, so they aren't added a second time.
    """
    if not _should_keep_compound_statement_inline(body_node, simple_stmt_parent):
        return []

    # Get the compound statement (parent of body)
    compound_stmt = body_node.parent
    if compound_stmt is None or compound_stmt.type not in _COMPOUND_STATEMENTS:
        return []

    covered = {id(leaf) for node in ignored for leaf in node.leaves()}

    # Collect all header leaves before the body
    header_leaves: list[LN] = []
    # `async with`/`async for`/`async def` wrap the compound statement in an
    # async_stmt, so the leading ASYNC token is a sibling of compound_stmt rather
    # than a child. Pick it up first, otherwise it is left out of the ignored
    # nodes and reformatted onto its own line, breaking the statement.
    if (
        compound_stmt.parent is not None
        and compound_stmt.parent.type == syms.async_stmt
        and compound_stmt.prev_sibling is not None
        and compound_stmt.prev_sibling.type == token.ASYNC
        and id(compound_stmt.prev_sibling) not in covered
    ):
        header_leaves.append(compound_stmt.prev_sibling)
    for child in compound_stmt.children:
        if child is body_node:
            break
        if child.type in (STANDALONE_COMMENT, syms.suite, syms.simple_stmt):
            # An earlier clause's body, or an earlier clause/comment block already
            # hidden into a STANDALONE_COMMENT. This clause's header starts after it.
            header_leaves = []
        elif isinstance(child, Leaf):
            if child.type not in (token.NEWLINE, token.INDENT) and (
                id(child) not in covered
            ):
                header_leaves.append(child)
        else:
            header_leaves.extend(
                leaf for leaf in child.leaves() if id(leaf) not in covered
            )
    return header_leaves


def _find_closest_previous_sibling(node: LN) -> LN | None:
    """Find the closest previous sibling by walking up the ancestor chain."""
    current: LN | None = node
    while current is not None:
        prev_sibling = current.prev_sibling
        if prev_sibling is not None:
            return prev_sibling
        current = current.parent
    return None


def _children_lead_ignored_nodes(node: LN, ignored_nodes: list[LN]) -> bool:
    """Return True if `ignored_nodes` starts with every child of `node`."""
    children = node.children
    return (
        bool(children)
        and len(ignored_nodes) >= len(children)
        and all(a is b for a, b in zip(ignored_nodes, children, strict=False))
    )


def _generate_ignored_nodes_from_fmt_skip(
    leaf: Leaf, comment: ProtoComment, mode: Mode
) -> Iterator[LN]:
    """Generate all leaves that should be ignored by the `# fmt: skip` from `leaf`."""
    prev_sibling = leaf.prev_sibling
    parent = leaf.parent
    ignored_nodes: list[LN] = []
    # Need to properly format the leaf prefix to compare it to comment.value,
    # which is also formatted
    comments = list_comments(leaf.prefix, is_endmarker=False, mode=mode)
    if not comments or comment.value != comments[0].value:
        return

    if prev_sibling is None and parent is not None:
        prev_sibling = parent.prev_sibling

    if prev_sibling is None and comment.type == token.COMMENT:
        prev_sibling = _find_closest_previous_sibling(leaf)

    if parent is not None and parent.type == syms.suite and leaf.type == token.NEWLINE:
        # The `# fmt: skip` is on the colon line of the if/while/def/class/...
        # statements. The ignored nodes should be previous siblings of the
        # parent suite node. Do this before the generic "same physical line"
        # logic so multiline headers are preserved as a whole.
        leaf.prefix = ""
        parent_sibling = parent.prev_sibling
        while parent_sibling is not None and parent_sibling.type != syms.suite:
            ignored_nodes.insert(0, parent_sibling)
            parent_sibling = parent_sibling.prev_sibling
        # Special case for `async_stmt` where the ASYNC token is on the
        # grandparent node.
        grandparent = parent.parent
        if (
            grandparent is not None
            and grandparent.prev_sibling is not None
            and grandparent.prev_sibling.type == token.ASYNC
        ):
            ignored_nodes.insert(0, grandparent.prev_sibling)
        yield from iter(ignored_nodes)
    elif prev_sibling is not None:
        # Generates the nodes to be ignored by `fmt: skip`.

        # Nodes to ignore are the ones on the same line as the
        # `# fmt: skip` comment, excluding the `# fmt: skip`
        # node itself.

        # Traversal process (starting at the `# fmt: skip` node):
        # 1. Move to the `prev_sibling` of the current node.
        # 2. If `prev_sibling` has children, go to its rightmost leaf.
        # 3. If there's no `prev_sibling`, move up to the parent
        # node and repeat.
        # 4. Continue until:
        #    a. You encounter an `INDENT` or `NEWLINE` node (indicates
        #       start of the line).
        #    b. You reach the root node.

        # Include all visited LEAVES in the ignored list, except INDENT
        # or NEWLINE leaves.

        current_node = prev_sibling
        if (
            isinstance(current_node, Leaf)
            and current_node.type in OPENING_BRACKETS
            and current_node.parent
            and current_node.parent.type == syms.atom
        ):
            current_node = current_node.parent

        ignored_nodes = [current_node]
        while current_node.prev_sibling is None and current_node.parent is not None:
            current_node = current_node.parent

        # Track seen nodes to detect cycles that can occur after tree modifications
        seen_nodes = {id(current_node)}

        while "\n" not in current_node.prefix and current_node.prev_sibling is not None:
            leaf_nodes = list(current_node.prev_sibling.leaves())
            next_node = leaf_nodes[-1] if leaf_nodes else current_node

            # Detect infinite loop - if we've seen this node before, stop
            # This can happen when STANDALONE_COMMENT nodes are inserted
            # during processing
            if id(next_node) in seen_nodes:
                break

            current_node = next_node
            seen_nodes.add(id(current_node))

            # Stop if we encounter a STANDALONE_COMMENT created by fmt processing
            if (
                isinstance(current_node, Leaf)
                and current_node.type == STANDALONE_COMMENT
                and hasattr(current_node, "fmt_pass_converted_first_leaf")
            ):
                break

            if (
                current_node.type in CLOSING_BRACKETS
                and current_node.parent
                and current_node.parent.type in (
                    syms.atom,
                    syms.trailer,
                    syms.import_from,
                )
            ):
                current_node = current_node.parent

            if current_node.type in (token.NEWLINE, token.INDENT):
                if not list_comments(
                    current_node.prefix, is_endmarker=False, mode=mode
                ):
                    current_node.prefix = ""
                break

            if current_node.type == token.DEDENT:
                break

            # Special case for with expressions
            # Without this, we can stuck inside the asexpr_test's children's children
            if (
                current_node.parent
                and current_node.parent.type == syms.asexpr_test
                and current_node.parent.parent
                and current_node.parent.parent.type == syms.with_stmt
            ):
                current_node = current_node.parent

            ignored_nodes.insert(0, current_node)

            while current_node.prev_sibling is None and current_node.parent is not None:
                current_node = current_node.parent
                # Every child of the node we are climbing out of is now ignored, so
                # take the node itself instead. Converting only its leaves would
                # leave the emptied node in the tree, and visitors that expect
                # children, like the one for PEP 695 type parameters, crash on it.
                # Children collapsed on an earlier climb are already nodes here, so
                # compare against children rather than leaves.
                # The collapsed node can be the first child of a parent that is now
                # fully ignored as well (`a + b` in `a + b if c else d`), so keep
                # climbing and collapse that parent too. Stopping one level short
                # leaves the parent's children in the list next to a sibling from
                # the enclosing node, and the standalone comment then lands inside
                # the parent while that sibling is removed from around it, turning
                # e.g. a tuple into a call. Climbing also has to go on past parents
                # that aren't fully ignored, or the walk stops before reaching the
                # start of the line (`with` in `with not (  # fmt: skip`).
                if _children_lead_ignored_nodes(current_node, ignored_nodes):
                    ignored_nodes[: len(current_node.children)] = [current_node]

        # Special handling for compound statements with semicolon-separated bodies
        if isinstance(parent, Node):
            body_node = _find_compound_statement_context(parent)
            if body_node is not None:
                # The walk above can already reach the header, e.g. when the body
                # starts with a bare name as in `if x: a; b  # fmt: skip`, so pass
                # the nodes it found to avoid adding those header leaves twice.
                header_nodes = _get_compound_statement_header(
                    body_node, parent, ignored=ignored_nodes
                )
                if header_nodes:
                    ignored_nodes = header_nodes + ignored_nodes

        # If the nodes captured for the comment's physical line leave a bracket
        # open, the `# fmt: skip` sits inside a multi-line bracketed statement
        # (e.g. on the `from x import (` line). Skipping only that line would
        # reformat the rest of the statement, so preserve the whole enclosing
        # statement instead. A closing bracket on the line can belong to one
        # opened on an earlier line (the `)` of a multi-line parameter list in
        # `) -> A[B  # fmt: skip`), so it must not cancel an opening one.
        open_brackets = 0
        for node in ignored_nodes:
            for ignored_leaf in node.leaves():
                if ignored_leaf.type in OPENING_BRACKETS:
                    open_brackets += 1
                elif ignored_leaf.type in CLOSING_BRACKETS and open_brackets:
                    open_brackets -= 1
        if open_brackets:
            statement: LN = leaf
            while statement.parent is not None and statement.parent.type not in (
                syms.file_input,
                syms.suite,
            ):
                statement = statement.parent
            ignored_nodes = [statement]

        leaf_is_ignored = any(
            ignored is leaf
            or (
                isinstance(ignored, Node)
                and any(child is leaf for child in ignored.leaves())
            )
            for ignored in ignored_nodes
        )
        if not leaf_is_ignored:
            consumed = comment.consumed
            # Keep the newline that ends the `# fmt: skip` line when a comment
            # follows, so that comment stays on its own line.
            if _is_in_fstring(leaf) or "#" in leaf.prefix[consumed:]:
                if leaf.prefix[:consumed].endswith("\r\n"):
                    consumed -= 2
                elif leaf.prefix[:consumed].endswith(("\n", "\r")):
                    consumed -= 1
            leaf.prefix = leaf.prefix[consumed:]

        yield from ignored_nodes


def is_fmt_on(container: LN, mode: Mode) -> bool:
    """Determine whether formatting is switched on within a container.
    Determined by whether the last `# fmt:` comment is `on` or `off`.
    """
    fmt_on = False
    for comment in list_comments(container.prefix, is_endmarker=False, mode=mode):
        if contains_fmt_directive(comment.value, FMT_ON):
            fmt_on = True
        elif contains_fmt_directive(comment.value, FMT_OFF):
            fmt_on = False
    return fmt_on


def children_contains_fmt_on(container: LN, mode: Mode) -> bool:
    """Determine if children have formatting switched on."""
    for child in container.children:
        leaf = first_leaf_of(child)
        if leaf is not None and is_fmt_on(leaf, mode=mode):
            return True

    return False


def contains_pragma_comment(comment_list: list[Leaf]) -> bool:
    """
    Returns:
        True iff one of the comments in @comment_list is a pragma used by one
        of the more common static analysis tools for python (e.g. mypy, flake8,
        pylint).
    """
    for comment in comment_list:
        if comment.value.startswith(("# type:", "# noqa", "# pylint:")):
            return True

    return False


def contains_fmt_directive(
    comment_line: str, directives: set[str] = FMT_OFF | FMT_ON | FMT_SKIP
) -> bool:
    """
    Checks if the given comment contains format directives, alone or paired with
    other comments.

    Defaults to checking all directives (skip, off, on, yapf), but can be
    narrowed to specific ones.

    Matching styles:
      # foobar                    <-- single comment
      # foobar # foobar # foobar  <-- multiple comments
      # foobar; foobar            <-- list of comments (; separated)
    """
    semantic_comment_blocks = [
        comment_line,
        *[
            _COMMENT_PREFIX + comment.strip()
            for comment in comment_line.split(_COMMENT_PREFIX)[1:]
        ],
        *[
            _COMMENT_PREFIX + comment.strip()
            for comment in comment_line.strip(_COMMENT_PREFIX).split(
                _COMMENT_LIST_SEPARATOR
            )
        ],
    ]

    return any(comment in directives for comment in semantic_comment_blocks)


_DEFAULT_COMMENT_MODE: Final = Mode()
_MERGED_COMMENT_RE: Final = re.compile(r" {2,}(?=#)")


def extract_comment_groups(src: str) -> list[list[str]]:
    """Extract normalized comment groups per comment token in `src`.

    A single Python comment token may contain multiple comments merged onto
    one line (separated by two or more spaces before `#`), so each token is
    split on that separator and normalized via `make_comment`.
    """
    if "#" not in src:
        return []

    groups: list[list[str]] = []
    for tok in pytokens.tokenize(src):
        if tok.type is TokenType.comment:
            raw = src[tok.start_index : tok.end_index]
            groups.append([
                make_comment(part, mode=_DEFAULT_COMMENT_MODE)
                for part in _MERGED_COMMENT_RE.split(raw)
            ])
    return groups


def comments_equivalent(
    src_groups: list[list[str]], dst_groups: list[list[str]]
) -> bool:
    """Return whether `src_groups` and `dst_groups` represent equivalent comments."""
    src_flat = [c for group in src_groups for c in group]
    dst_flat = [c for group in dst_groups for c in group]
    if src_flat == dst_flat:
        return True

    # `Line.__str__()` moves `# type: ignore` comments to the front when multiple
    # comments end up merged onto a single line. Allow that exact per-line
    # reordering when matching `src_groups` to each `dst_group`.
    src_idx = 0
    for dst_group in dst_groups:
        needed = len(dst_group)
        taken: list[list[str]] = []
        collected = 0
        while src_idx < len(src_groups) and collected < needed:
            group = src_groups[src_idx]
            taken.append(group)
            collected += len(group)
            src_idx += 1

        if collected != needed:
            return False

        flattened = [c for group in taken for c in group]
        if flattened == dst_group:
            continue

        if len(taken) > 1 and any(
            is_type_ignore_comment_string(group[0], _DEFAULT_COMMENT_MODE)
            for group in taken
        ):
            taken.sort(
                key=lambda group: not is_type_ignore_comment_string(
                    group[0], _DEFAULT_COMMENT_MODE
                )
            )
            if [c for group in taken for c in group] == dst_group:
                continue

        return False

    return src_idx == len(src_groups)
