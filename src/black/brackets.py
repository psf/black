"""Builds on top of nodes.py to track brackets."""

from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from typing import Final, Union

from black.nodes import (
    BRACKET,
    CLOSING_BRACKETS,
    COMPARATORS,
    LOGIC_OPERATORS,
    MATH_OPERATORS,
    OPENING_BRACKETS,
    UNPACKING_PARENTS,
    VARARGS_PARENTS,
    VARARGS_SPECIALS,
    is_vararg,
    syms,
)
from blib2to3.pgen2 import token
from blib2to3.pytree import Leaf, Node

# types
LN = Union[Leaf, Node]
Depth = int
LeafID = int
NodeType = int
Priority = int


COMPREHENSION_PRIORITY: Final = 20
COMMA_PRIORITY: Final = 18
TERNARY_PRIORITY: Final = 16
LOGIC_PRIORITY: Final = 14
STRING_PRIORITY: Final = 12
COMPARATOR_PRIORITY: Final = 10
MATH_PRIORITIES: Final = {
    token.VBAR: 9,
    token.CIRCUMFLEX: 8,
    token.AMPER: 7,
    token.LEFTSHIFT: 6,
    token.RIGHTSHIFT: 6,
    token.PLUS: 5,
    token.MINUS: 5,
    token.STAR: 4,
    token.SLASH: 4,
    token.DOUBLESLASH: 4,
    token.PERCENT: 4,
    token.AT: 4,
    token.TILDE: 3,
    token.DOUBLESTAR: 2,
}
DOT_PRIORITY: Final = 1

_VARARGS_AND_UNPACKING_PARENTS: Final = VARARGS_PARENTS | UNPACKING_PARENTS
_DOT_NON_DELIMITER_PARENTS: Final = frozenset({syms.import_from, syms.dotted_name})
_MATH_NON_DELIMITER_PARENTS: Final = frozenset(
    {syms.factor, syms.star_expr, syms.subscript_star}
)
_STRING_START_TOKENS: Final = frozenset(
    {token.STRING, token.FSTRING_START, token.TSTRING_START}
)
_STRING_END_TOKENS: Final = frozenset(
    {token.STRING, token.FSTRING_END, token.TSTRING_END}
)
_SPLIT_BEFORE_NON_NAME_TYPES: Final = frozenset(
    {token.DOT, token.ASYNC} | _STRING_START_TOKENS | MATH_OPERATORS | COMPARATORS
)
_SPLIT_BEFORE_NAME_VALUES: Final = frozenset(
    {"for", "if", "else", "is", "in", "not"} | LOGIC_OPERATORS
)
_COMP_FOR_PARENTS: Final = frozenset({syms.comp_for, syms.old_comp_for})
_COMP_IF_PARENTS: Final = frozenset({syms.comp_if, syms.old_comp_if})
_IN_PARENTS: Final = frozenset({syms.comp_op, syms.comparison})
_FOR_EXPRLIST_PARENTS: Final = frozenset(
    {syms.comp_for, syms.old_comp_for, syms.for_stmt}
)
_LAMBDA_PARENTS: Final = frozenset({syms.lambdef, syms.old_lambdef})


class BracketMatchError(Exception):
    """Raised when an opening bracket is unable to be matched to a closing bracket."""


@dataclass
class BracketTracker:
    """Keeps track of brackets on a line."""

    depth: int = 0
    bracket_match: dict[tuple[Depth, NodeType], Leaf] = field(default_factory=dict)
    delimiters: dict[LeafID, Priority] = field(default_factory=dict)
    previous: Leaf | None = None
    _for_loop_depths: list[int] = field(default_factory=list)
    _lambda_argument_depths: list[int] = field(default_factory=list)
    invisible: list[Leaf] = field(default_factory=list)

    def mark(self, leaf: Leaf) -> None:
        """Mark `leaf` with bracket-related metadata. Keep track of delimiters.

        All leaves receive an int `bracket_depth` field that stores how deep
        within brackets a given leaf is. 0 means there are no enclosing brackets
        that started on this line.

        If a leaf is itself a closing bracket and there is a matching opening
        bracket earlier, it receives an `opening_bracket` field with which it forms a
        pair. This is a one-directional link to avoid reference cycles. Closing
        bracket without opening happens on lines continued from previous
        breaks, e.g. `) -> "ReturnType":` as part of a funcdef where we place
        the return type annotation on its own line of the previous closing RPAR.

        If a leaf is a delimiter (a token on which Black can split the line if
        needed) and it's on depth 0, its `id()` is stored in the tracker's
        `delimiters` field.
        """
        leaf_type = leaf.type
        if leaf_type == token.COMMENT:
            return

        depth = self.depth
        if leaf_type in CLOSING_BRACKETS:
            if depth == 0 and (0, leaf_type) not in self.bracket_match:
                return
            depth -= 1
            self.depth = depth
            try:
                opening_bracket = self.bracket_match.pop((depth, leaf_type))
            except KeyError as e:
                raise BracketMatchError(
                    "Unable to match a closing bracket to the following opening"
                    f" bracket: {leaf}"
                ) from e
            leaf.opening_bracket = opening_bracket
            if not leaf.value:
                self.invisible.append(leaf)
            leaf.bracket_depth = depth
            self.previous = leaf
            return

        if leaf_type == token.NAME:
            value = leaf.value
            if (
                self._for_loop_depths
                and value == "in"
                and self._for_loop_depths[-1] == depth
            ):
                depth -= 1
                self.depth = depth
                self._for_loop_depths.pop()
            leaf.bracket_depth = depth
            if (
                depth == 0
                and self.previous is not None
                and value in _SPLIT_BEFORE_NAME_VALUES
            ):
                delim = _is_split_before_name_delimiter(leaf, self.previous)
                if delim:
                    self.delimiters[id(self.previous)] = delim
            if value == "lambda":
                self.depth = depth + 1
                self._lambda_argument_depths.append(self.depth)
            elif value == "for":
                self.depth = depth + 1
                self._for_loop_depths.append(self.depth)
            self.previous = leaf
            return

        if (
            leaf_type == token.COLON
            and self._lambda_argument_depths
            and self._lambda_argument_depths[-1] == depth
        ):
            depth -= 1
            self.depth = depth
            self._lambda_argument_depths.pop()

        leaf.bracket_depth = depth
        if depth == 0:
            if leaf_type == token.COMMA:
                delim = is_split_after_delimiter(leaf)
                if delim:
                    self.delimiters[id(leaf)] = delim
            elif (
                self.previous is not None and leaf_type in _SPLIT_BEFORE_NON_NAME_TYPES
            ):
                delim = is_split_before_delimiter(leaf, self.previous)
                if delim:
                    self.delimiters[id(self.previous)] = delim

        if leaf_type in OPENING_BRACKETS:
            self.bracket_match[depth, BRACKET[leaf_type]] = leaf
            self.depth = depth + 1
            if not leaf.value:
                self.invisible.append(leaf)

        self.previous = leaf

    def any_open_for_or_lambda(self) -> bool:
        """Return True if there is an open for or lambda expression on the line.

        See maybe_increment_for_loop_variable and maybe_increment_lambda_arguments
        for details."""
        return bool(self._for_loop_depths or self._lambda_argument_depths)

    def any_open_brackets(self) -> bool:
        """Return True if there is an yet unmatched open bracket on the line."""
        return bool(self.bracket_match)

    def max_delimiter_priority(self, exclude: Iterable[LeafID] = ()) -> Priority:
        """Return the highest priority of a delimiter found on the line.

        Values are consistent with what `is_split_*_delimiter()` return.
        Raises ValueError on no delimiters.
        """
        if not exclude:
            return max(self.delimiters.values())
        return max(v for k, v in self.delimiters.items() if k not in exclude)

    def delimiter_count_with_priority(self, priority: Priority = 0) -> int:
        """Return the number of delimiters with the given `priority`.

        If no `priority` is passed, defaults to max priority on the line.
        """
        if not self.delimiters:
            return 0

        priority = priority or self.max_delimiter_priority()
        return sum(1 for p in self.delimiters.values() if p == priority)

    def maybe_increment_for_loop_variable(self, leaf: Leaf) -> bool:
        """In a for loop, or comprehension, the variables are often unpacks.

        To avoid splitting on the comma in this situation, increase the depth of
        tokens between `for` and `in`.
        """
        if leaf.type == token.NAME and leaf.value == "for":
            self.depth += 1
            self._for_loop_depths.append(self.depth)
            return True

        return False

    def maybe_decrement_after_for_loop_variable(self, leaf: Leaf) -> bool:
        """See `maybe_increment_for_loop_variable` above for explanation."""
        if (
            self._for_loop_depths
            and self._for_loop_depths[-1] == self.depth
            and leaf.type == token.NAME
            and leaf.value == "in"
        ):
            self.depth -= 1
            self._for_loop_depths.pop()
            return True

        return False

    def maybe_increment_lambda_arguments(self, leaf: Leaf) -> bool:
        """In a lambda expression, there might be more than one argument.

        To avoid splitting on the comma in this situation, increase the depth of
        tokens between `lambda` and `:`.
        """
        if leaf.type == token.NAME and leaf.value == "lambda":
            self.depth += 1
            self._lambda_argument_depths.append(self.depth)
            return True

        return False

    def maybe_decrement_after_lambda_arguments(self, leaf: Leaf) -> bool:
        """See `maybe_increment_lambda_arguments` above for explanation."""
        if (
            self._lambda_argument_depths
            and self._lambda_argument_depths[-1] == self.depth
            and leaf.type == token.COLON
        ):
            self.depth -= 1
            self._lambda_argument_depths.pop()
            return True

        return False

    def get_open_lsqb(self) -> Leaf | None:
        """Return the most recent opening square bracket (if any)."""
        return self.bracket_match.get((self.depth - 1, token.RSQB))


def is_split_after_delimiter(leaf: Leaf) -> Priority:
    """Return the priority of the `leaf` delimiter, given a line break after it.

    The delimiter priorities returned here are from those delimiters that would
    cause a line break after themselves.

    Higher numbers are higher priority.
    """
    if leaf.type == token.COMMA:
        # For-target commas are tuple-packing, not list delimiters; splitting
        # on them produces invalid Python if `for` lands on another line (#4296).
        parent = leaf.parent
        if parent is not None:
            parent_type = parent.type
            if parent_type == syms.exprlist:
                grandparent = parent.parent
                if (
                    grandparent is not None
                    and grandparent.type in _FOR_EXPRLIST_PARENTS
                ):
                    return 0
            # Lambda parameter commas aren't delimiters either. They are normally
            # hidden by the lambda depth, but not when a comment splits `lambda`
            # from them.
            elif parent_type == syms.varargslist:
                grandparent = parent.parent
                if grandparent is not None and grandparent.type in _LAMBDA_PARENTS:
                    return 0
        return COMMA_PRIORITY

    return 0


def _is_split_before_name_delimiter(
    leaf: Leaf, previous: Leaf | None = None
) -> Priority:
    value = leaf.value
    if value == "is":
        return COMPARATOR_PRIORITY

    parent = leaf.parent
    if parent is None:
        return 0

    if value in LOGIC_OPERATORS:
        return LOGIC_PRIORITY

    parent_type = parent.type
    if value == "for":
        if parent_type in _COMP_FOR_PARENTS and (
            not isinstance(leaf.prev_sibling, Leaf)
            or leaf.prev_sibling.value != "async"
        ):
            return COMPREHENSION_PRIORITY
        return 0

    if value == "if":
        if parent_type in _COMP_IF_PARENTS:
            return COMPREHENSION_PRIORITY
        if parent_type == syms.test:
            return TERNARY_PRIORITY
        return 0

    if value == "else":
        if parent_type == syms.test:
            return TERNARY_PRIORITY
        return 0

    if value == "in":
        if parent_type in _IN_PARENTS and not (
            previous is not None
            and previous.type == token.NAME
            and previous.value == "not"
        ):
            return COMPARATOR_PRIORITY
        return 0

    if parent_type == syms.comp_op and not (
        previous is not None and previous.type == token.NAME and previous.value == "is"
    ):
        return COMPARATOR_PRIORITY
    return 0


def is_split_before_delimiter(leaf: Leaf, previous: Leaf | None = None) -> Priority:
    """Return the priority of the `leaf` delimiter, given a line break before it.

    The delimiter priorities returned here are from those delimiters that would
    cause a line break before themselves.

    Higher numbers are higher priority.
    """
    leaf_type = leaf.type
    if leaf_type == token.NAME:
        if leaf.value not in _SPLIT_BEFORE_NAME_VALUES:
            return 0
        return _is_split_before_name_delimiter(leaf, previous)

    if leaf_type not in _SPLIT_BEFORE_NON_NAME_TYPES:
        return 0

    if leaf_type == token.DOT:
        if (
            leaf.parent
            and leaf.parent.type not in _DOT_NON_DELIMITER_PARENTS
            and (previous is None or previous.type in CLOSING_BRACKETS)
        ):
            return DOT_PRIORITY
        return 0

    if leaf_type in MATH_OPERATORS:
        # * and ** might also be MATH_OPERATORS but in this case they are not.
        # Don't treat them as a delimiter.
        if leaf_type in VARARGS_SPECIALS and is_vararg(
            leaf, within=_VARARGS_AND_UNPACKING_PARENTS
        ):
            return 0
        if leaf.parent and leaf.parent.type not in _MATH_NON_DELIMITER_PARENTS:
            return MATH_PRIORITIES[leaf_type]
        return 0

    if leaf_type in COMPARATORS:
        return COMPARATOR_PRIORITY

    if leaf_type in _STRING_START_TOKENS:
        if previous is not None and previous.type in _STRING_END_TOKENS:
            return STRING_PRIORITY
        return 0

    if not isinstance(leaf.prev_sibling, Leaf) or leaf.prev_sibling.value != "async":
        return COMPREHENSION_PRIORITY
    return 0


def max_delimiter_priority_in_atom(node: LN) -> Priority:
    """Return maximum delimiter priority inside `node`.

    This is specific to atoms with contents contained in a pair of parentheses.
    If `node` isn't an atom or there are no enclosing parentheses, returns 0.
    """
    if node.type != syms.atom:
        return 0

    first = node.children[0]
    last = node.children[-1]
    if not (first.type == token.LPAR and last.type == token.RPAR):
        return 0

    return max_delimiter_priority(node.children[1:-1])


def max_delimiter_priority(children: list[LN]) -> Priority:
    """Return maximum delimiter priority in a list of leaves and nodes."""
    bt = BracketTracker()
    for leaf in _top_level_leaves(children):
        bt.mark(leaf)
    if not bt.delimiters:
        return 0
    return max(bt.delimiters.values())


def _top_level_leaves(children: Iterable[LN]) -> Iterator[Leaf]:
    """Yield the leaves that can be top-level (depth 0) delimiters of an atom.

    Anything inside a nested bracket pair is at depth >= 1 and therefore cannot
    be a top-level delimiter, so only the pair's brackets are kept (to balance
    the depth tracker) and its interior is skipped. This keeps the scan
    proportional to the atom's own length instead of re-walking every descendant
    on every call, which matters for deeply nested expressions like
    ``((((...))))``.
    """
    for child in children:
        if isinstance(child, Leaf):
            yield child
            continue
        if not child.children:
            continue
        first = child.children[0]
        last = child.children[-1]
        if (
            isinstance(first, Leaf)
            and isinstance(last, Leaf)
            and first.type in OPENING_BRACKETS
            and last.type in CLOSING_BRACKETS
        ):
            yield first
            yield last
        else:
            yield from _top_level_leaves(child.children)


def get_leaves_inside_matching_brackets(leaves: Sequence[Leaf]) -> set[LeafID]:
    """Return leaves that are inside matching brackets.

    The input `leaves` can have non-matching brackets at the head or tail parts.
    Matching brackets are included.
    """
    try:
        # Start with the first opening bracket and ignore closing brackets before.
        start_index = next(
            i for i, l in enumerate(leaves) if l.type in OPENING_BRACKETS
        )
    except StopIteration:
        return set()
    # Each open bracket collects the ids of the leaves at its own nesting level.
    # When the matching closing bracket is reached the pair is confirmed as inside
    # matching brackets, so those ids are kept (the ids of any nested pair are
    # already kept, having been flushed when that inner pair closed). Unmatched
    # opening brackets are dropped along with the ids they collected. Collecting
    # each leaf under a single level keeps this linear instead of re-adding every
    # enclosed leaf once per surrounding bracket.
    ids: set[LeafID] = set()
    bracket_stack: list[tuple[int, list[LeafID]]] = []
    for i in range(start_index, len(leaves)):
        leaf = leaves[i]
        if leaf.type in OPENING_BRACKETS:
            bracket_stack.append((BRACKET[leaf.type], [id(leaf)]))
        elif leaf.type in CLOSING_BRACKETS:
            if bracket_stack and leaf.type == bracket_stack[-1][0]:
                _, level_ids = bracket_stack.pop()
                level_ids.append(id(leaf))
                ids.update(level_ids)
            else:
                break
        elif bracket_stack:
            bracket_stack[-1][1].append(id(leaf))
    return ids
