# Copyright 2004-2005 Elemental Security, Inc. All Rights Reserved.
# Licensed to PSF under a Contributor Agreement.

# Modifications:
# Copyright 2006 Google, Inc. All Rights Reserved.
# Licensed to PSF under a Contributor Agreement.

"""Parser driver.

This provides a high-level interface to parse a file into a syntax tree.

"""

__author__ = "Guido van Rossum <guido@python.org>"

__all__ = ["Driver", "load_grammar"]

# Python imports
import logging
import os
import pickle
import sys
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from logging import Logger
from typing import Any, Union, cast

from blib2to3.pgen2.grammar import Grammar
from blib2to3.pgen2.tokenize import TokenInfo
from blib2to3.pytree import NL

# Pgen imports
from . import grammar, parse, pgen, token, tokenize

Path = Union[str, "os.PathLike[str]"]


@dataclass
class ReleaseRange:
    start: int
    end: int | None = None
    tokens: list[Any] = field(default_factory=list)

    def lock(self) -> None:
        total_eaten = len(self.tokens)
        self.end = self.start + total_eaten


class TokenProxy:
    def __init__(self, generator: Any) -> None:
        self._tokens = generator
        self._counter = 0
        self._release_ranges: list[ReleaseRange] = []
        # Where the active lookahead starts in the last release range, and the
        # position it has reached.
        self._lookahead_start = 0
        self._lookahead_position = -1

    @contextmanager
    def release(self) -> Iterator["TokenProxy"]:
        if self._release_ranges and self._release_ranges[-1].end is None:
            # A lookahead inside another one: share its tokens, and start right
            # after the token that the outer lookahead is at.
            start, position = self._lookahead_start, self._lookahead_position
            self._lookahead_start = position + 1
            try:
                yield self
            finally:
                self._lookahead_start = start
                self._lookahead_position = position

            return

        self._lookahead_start = 0
        self._lookahead_position = -1
        release_range = ReleaseRange(self._counter)
        self._release_ranges.append(release_range)
        try:
            yield self
        finally:
            # Lock the last release range to the final position that
            # has been eaten.
            release_range.lock()

    def eat(self, point: int) -> Any:
        eaten_tokens = self._release_ranges[-1].tokens
        point += self._lookahead_start
        self._lookahead_position = point
        if point < len(eaten_tokens):
            return eaten_tokens[point]
        else:
            while point >= len(eaten_tokens):
                token = next(self._tokens)
                eaten_tokens.append(token)

            return token

    def __iter__(self) -> "TokenProxy":
        return self

    def __next__(self) -> Any:
        # If the current position is already compromised (looked up)
        # return the eaten token, if not just go further on the given
        # token producer.
        # Ranges are appended in counter order and the counter only moves
        # forward, so any range we've already advanced past can never match
        # again. Drop that exhausted prefix; otherwise the scan below grows
        # with the number of soft-keyword lookaheads and parsing a file full
        # of them (e.g. many `match`/`case` blocks) becomes quadratic.
        ranges = self._release_ranges
        while ranges and ranges[0].end is not None and ranges[0].end <= self._counter:
            ranges.pop(0)

        for release_range in ranges:
            assert release_range.end is not None

            start, end = release_range.start, release_range.end
            if start <= self._counter < end:
                token = release_range.tokens[self._counter - start]
                break
        else:
            token = next(self._tokens)

        self._counter += 1
        return token

    def can_advance(self, to: int) -> bool:
        # Try to eat, fail if it can't. The eat operation is cached
        # so there won't be any additional cost of eating here
        try:
            self.eat(to)
        except StopIteration:
            return False
        else:
            return True


class Driver:
    def __init__(self, grammar: Grammar, logger: Logger | None = None) -> None:
        self.grammar = grammar
        if logger is None:
            logger = logging.getLogger(__name__)

        self.logger = logger

    def parse_tokens(self, tokens: Iterable[TokenInfo], debug: bool = False) -> NL:
        """Parse a series of tokens and return the syntax tree."""
        # XXX Move the prefix computation into a wrapper around tokenize.
        proxy = TokenProxy(tokens)

        p = parse.Parser(self.grammar)
        p.setup(proxy=proxy)

        lineno = 1
        column = 0
        indent_columns: list[int] = []
        type = value = start = end = line_text = None
        prefix = ""

        for quintuple in proxy:
            type, value, start, end, line_text = quintuple
            if start != (lineno, column):
                assert (lineno, column) <= start, ((lineno, column), start)
                s_lineno, s_column = start
                if lineno < s_lineno:
                    prefix += "\n" * (s_lineno - lineno)
                    lineno = s_lineno
                    column = 0

                if column < s_column:
                    prefix += line_text[column:s_column]
                    column = s_column

            if type in (tokenize.COMMENT, tokenize.NL):
                prefix += value
                lineno, column = end
                if value.endswith("\n"):
                    lineno += 1
                    column = 0

                continue

            if type == token.OP:
                type = grammar.opmap[value]

            if debug:
                assert type is not None
                self.logger.debug(
                    "%s %r (prefix=%r)", token.tok_name[type], value, prefix
                )

            if type == token.INDENT:
                indent_columns.append(len(value))
                _prefix = prefix + value
                prefix = ""
                value = ""
            elif type == token.DEDENT:
                _indent_col = indent_columns.pop()
                prefix, _prefix = self._partially_consume_prefix(prefix, _indent_col)

            if p.addtoken(cast(int, type), value, (prefix, start)):
                if debug:
                    self.logger.debug("Stop.")

                break

            prefix = ""
            if type in {token.INDENT, token.DEDENT}:
                prefix = _prefix

            lineno, column = end
            # FSTRING_MIDDLE and TSTRING_MIDDLE are the only token that can end with a
            # newline, and `end` will point to the next line. For that case, don't
            # increment lineno.
            if value.endswith("\n") and type not in (
                token.FSTRING_MIDDLE,
                token.TSTRING_MIDDLE,
            ):
                lineno += 1
                column = 0
        else:
            # We never broke out -- EOF is too soon (how can this happen???)
            assert start is not None
            raise parse.ParseError("incomplete input", type, value, (prefix, start))

        assert p.rootnode is not None
        return p.rootnode

    def parse_string(self, text: str, debug: bool = False) -> NL:
        """Parse a string and return the syntax tree."""
        tokens = tokenize.tokenize(text, grammar=self.grammar)
        return self.parse_tokens(tokens, debug)

    def _partially_consume_prefix(self, prefix: str, column: int) -> tuple[str, str]:
        lines: list[str] = []
        current_line = ""
        current_column = 0
        wait_for_nl = False
        for char in prefix:
            current_line += char
            if wait_for_nl:
                if char == "\n":
                    if current_line.strip() and current_column < column:
                        res = "".join(lines)
                        return res, prefix[len(res) :]

                    lines.append(current_line)
                    current_line = ""
                    current_column = 0
                    wait_for_nl = False
            elif char in " \t":
                current_column += 1
            elif char == "\n":
                # unexpected empty line
                current_column = 0
            elif char == "\f":
                current_column = 0
            else:
                # indent is finished
                wait_for_nl = True

        return "".join(lines), current_line


def _generate_pickle_name(gt: Path, cache_dir: Path | None = None) -> str:
    head, tail = os.path.splitext(gt)
    if tail == ".txt":
        tail = ""

    name = head + tail + ".".join(map(str, sys.version_info)) + ".pickle"
    if cache_dir:
        return os.path.join(cache_dir, os.path.basename(name))
    else:
        return name


def load_grammar(
    gt: str = "Grammar.txt",
    gp: str | None = None,
    save: bool = True,
    force: bool = False,
    logger: Logger | None = None,
) -> Grammar:
    """Load the grammar (maybe from a pickle)."""
    if logger is None:
        logger = logging.getLogger(__name__)

    gp = _generate_pickle_name(gt) if gp is None else gp

    if not force and _newer(gp, gt):
        try:
            g_unpickled = grammar.Grammar()
            g_unpickled.load(gp)
            return g_unpickled
        except (
            pickle.UnpicklingError,
            EOFError,
            ValueError,
            IndexError,
            PermissionError,
        ):
            # Ignore error and continue on to generate a new grammar
            pass

    g_generated: grammar.Grammar = pgen.generate_grammar(gt)
    if save:
        try:
            g_generated.dump(gp)
        except OSError:
            # Ignore error, caching is not vital.
            pass

    return g_generated


def _newer(a: str, b: str) -> bool:
    """Inquire whether file a was written since file b."""
    if not os.path.exists(a):
        return False

    if not os.path.exists(b):
        return True

    return os.path.getmtime(a) >= os.path.getmtime(b)


def load_packaged_grammar(
    grammar_source: str, cache_dir: Path | None = None, *, save: bool = True
) -> grammar.Grammar:
    """Loads a grammar by doing `load_grammar(grammar_source)`.
    This facilitates using a packaged grammar file when needed but preserves
    load_grammar's automatic regeneration behavior when possible.
    """
    gp = _generate_pickle_name(grammar_source, cache_dir) if cache_dir else None
    return load_grammar(grammar_source, gp=gp, save=save)


def main(*args: str) -> bool:
    """Main program, when run as a script: produce grammar pickle files.

    Calls load_grammar for each argument, a path to a grammar text file.
    """
    if not args:
        args = tuple(sys.argv[1:])

    logging.basicConfig(level=logging.INFO, stream=sys.stdout, format="%(message)s")
    for gt in args:
        load_grammar(gt, save=True, force=True)

    return True


if __name__ == "__main__":
    sys.exit(int(not main()))
