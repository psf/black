# Copyright (c) 2001, 2002, 2003, 2004, 2005, 2006 Python Software Foundation.
# All rights reserved.

# mypy: allow-untyped-defs, allow-untyped-calls

"""Tokenization help for Python programs.

generate_tokens(readline) is a generator that breaks a stream of
text into Python tokens.  It accepts a readline-like method which is called
repeatedly to get the next line of input (or "" for EOF).  It generates
5-tuples with these members:

    the token type (see token.py)
    the token (a string)
    the starting (row, column) indices of the token (a 2-tuple of ints)
    the ending (row, column) indices of the token (a 2-tuple of ints)
    the original line (string)

It is designed to match the working of the Python tokenizer exactly, except
that it produces COMMENT tokens for comments and gives type OP for all
operators

Older entry points
    tokenize_loop(readline, tokeneater)
    tokenize(readline, tokeneater=printtoken)
are the same, except instead of generating tokens, tokeneater is a callback
function to which the 5 fields described above are passed as 5 arguments,
each time a new token is found."""

import sys
from collections.abc import Iterator
from typing import Final

from blib2to3.pgen2.grammar import Grammar
from blib2to3.pgen2.token import (
    ASYNC,
    AWAIT,
    COMMENT,
    DEDENT,
    ENDMARKER,
    FSTRING_END,
    FSTRING_MIDDLE,
    FSTRING_START,
    INDENT,
    LAZY,
    NAME,
    NEWLINE,
    NL,
    NUMBER,
    OP,
    QUESTION,
    STRING,
    TSTRING_END,
    TSTRING_MIDDLE,
    TSTRING_START,
    tok_name,
)

__author__ = "Ka-Ping Yee <ping@lfw.org>"
__credits__ = "GvR, ESR, Tim Peters, Thomas Wouters, Fred Drake, Skip Montanaro"

import re

import pytokens
from pytokens import TokenType

from . import token as _token

__all__ = [x for x in dir(_token) if x[0] != "_"] + [
    "tokenize",
    "generate_tokens",
    "untokenize",
]
del _token

Coord = tuple[int, int]
TokenInfo = tuple[int, str, Coord, Coord, str]
LazyStash = tuple[pytokens.Token, str, str]

TOKEN_TYPE_MAP = {
    TokenType.indent: INDENT,
    TokenType.dedent: DEDENT,
    TokenType.newline: NEWLINE,
    TokenType.nl: NL,
    TokenType.comment: COMMENT,
    TokenType.semicolon: OP,
    TokenType.lparen: OP,
    TokenType.rparen: OP,
    TokenType.lbracket: OP,
    TokenType.rbracket: OP,
    TokenType.lbrace: OP,
    TokenType.rbrace: OP,
    TokenType.colon: OP,
    TokenType.op: OP,
    TokenType.identifier: NAME,
    TokenType.number: NUMBER,
    TokenType.string: STRING,
    TokenType.fstring_start: FSTRING_START,
    TokenType.fstring_middle: FSTRING_MIDDLE,
    TokenType.fstring_end: FSTRING_END,
    TokenType.tstring_start: TSTRING_START,
    TokenType.tstring_middle: TSTRING_MIDDLE,
    TokenType.tstring_end: TSTRING_END,
    TokenType.endmarker: ENDMARKER,
}


OPENING_BRACKETS: Final = {TokenType.lparen, TokenType.lbracket, TokenType.lbrace}
CLOSING_BRACKETS: Final = {TokenType.rparen, TokenType.rbracket, TokenType.rbrace}
_STMT_START_TOKENS: Final = {
    TokenType.indent,
    TokenType.dedent,
    TokenType.newline,
    TokenType.semicolon,
    TokenType.colon,
}
_STMT_KEEP_TOKENS: Final = {TokenType.comment, TokenType.nl}


class TokenError(Exception): ...


# The `?` of Cython's `except? -1`
EXCEPT_QUESTION_RE = re.compile(r"(\bexcept[ \t]*)\?")


def transform_whitespace(
    token: pytokens.Token,
    source: str,
    prev_token: pytokens.Token | None,
    in_brackets: bool = False,
) -> pytokens.Token:
    r"""
    Black treats `\\\n` at the end of a line as a 'NL' token, while it
    is ignored as whitespace in the regular Python parser.
    But, only the first one, unless it continues a backslash continuation. A
    `\\\n` by itself on a line right after a NEWLINE or a regular NL is not made
    into NL. One continuing another `\\\n` is, so it stays in the prefix of code
    that is written back as is, like a `# fmt: off` region. So is one after a
    regular NL inside brackets, like a blank or comment line in an f-string field.
    """
    if (
        token.type == TokenType.whitespace
        and prev_token is not None
        and (
            prev_token.type not in (TokenType.nl, TokenType.newline)
            or (
                prev_token.type == TokenType.nl
                and (in_brackets or source[prev_token.start_index] == "\\")
            )
        )
    ):
        token_str = source[token.start_index : token.end_index]
        if token_str.startswith("\\\r\n"):
            return pytokens.Token(
                TokenType.nl,
                token.start_index,
                token.start_index + 3,
                token.start_line,
                token.start_col,
                token.start_line,
                token.start_col + 3,
            )
        elif token_str.startswith("\\\n") or token_str.startswith("\\\r"):
            return pytokens.Token(
                TokenType.nl,
                token.start_index,
                token.start_index + 2,
                token.start_line,
                token.start_col,
                token.start_line,
                token.start_col + 2,
            )

    return token


def tokenize(source: str, grammar: Grammar | None = None) -> Iterator[TokenInfo]:
    lines = source.split("\n")
    lines.append("")  # For newline tokens in files that don't end in a newline
    line, column = 1, 0

    prev_token: pytokens.Token | None = None
    lazy_stashed: LazyStash | None = None
    lazy_stashed_nls: list[TokenInfo] = []
    stmt_start = True
    bracket_depth = 0

    tt_whitespace = TokenType.whitespace
    tt_newline = TokenType.newline
    tt_identifier = TokenType.identifier
    tt_op = TokenType.op
    tt_nl = TokenType.nl

    # pytokens cannot tokenize `?`. In a grammar that has it (Cython's), tokenize a copy
    # of the source with `~` in its place, which splits the line the same way, and take
    # the text of the tokens from the source itself.
    tokenizer_source = source
    if grammar is not None and QUESTION in grammar.tokens and "?" in source:
        tokenizer_source = EXCEPT_QUESTION_RE.sub(r"\1~", source)

    try:
        for token in pytokens.tokenize(tokenizer_source):
            ttype = token.type
            if ttype is tt_whitespace:
                token = transform_whitespace(
                    token, source, prev_token, bracket_depth > 0
                )
                ttype = token.type
                if ttype is tt_whitespace:
                    line, column = token.start_line, token.start_col
                    continue

            line, column = token.start_line, token.start_col
            token_str = source[token.start_index : token.end_index]

            if ttype is tt_identifier:
                source_line = lines[line - 1]
                if lazy_stashed is not None:
                    stashed_token, stashed_str, stashed_line = lazy_stashed
                    yield (
                        LAZY if token_str in ("import", "from") else NAME,
                        stashed_str,
                        (stashed_token.start_line, stashed_token.start_col),
                        (stashed_token.end_line, stashed_token.end_col),
                        stashed_line,
                    )
                    if lazy_stashed_nls:
                        yield from lazy_stashed_nls
                        lazy_stashed_nls.clear()
                    lazy_stashed = None

                if stmt_start and token_str == "lazy":
                    lazy_stashed = (token, token_str, source_line)
                    prev_token = token
                    stmt_start = False
                    continue

                if token_str == "async":
                    yield (
                        ASYNC,
                        token_str,
                        (line, column),
                        (token.end_line, token.end_col),
                        source_line,
                    )
                elif token_str == "await":
                    yield (
                        AWAIT,
                        token_str,
                        (line, column),
                        (token.end_line, token.end_col),
                        source_line,
                    )
                else:
                    yield (
                        NAME,
                        token_str,
                        (line, column),
                        (token.end_line, token.end_col),
                        source_line,
                    )
                prev_token = token
                stmt_start = False
                continue

            if ttype in OPENING_BRACKETS:
                bracket_depth += 1
            elif ttype in CLOSING_BRACKETS:
                bracket_depth -= 1
            elif ttype is tt_newline and token_str == "":
                # Black doesn't yield empty newline tokens at the end of a file
                # if there's no newline at the end of a file.
                prev_token = token
                continue

            source_line = lines[line - 1]

            if lazy_stashed is not None:
                if ttype is tt_nl and token_str.startswith("\\"):
                    lazy_stashed_nls.append((
                        NL,
                        token_str,
                        (line, column),
                        (token.end_line, token.end_col),
                        source_line,
                    ))
                    prev_token = token
                    continue
                stashed_token, stashed_str, stashed_line = lazy_stashed
                yield (
                    NAME,
                    stashed_str,
                    (stashed_token.start_line, stashed_token.start_col),
                    (stashed_token.end_line, stashed_token.end_col),
                    stashed_line,
                )
                if lazy_stashed_nls:
                    yield from lazy_stashed_nls
                    lazy_stashed_nls.clear()
                lazy_stashed = None

            if ttype is tt_op and token_str == "...":
                # Black doesn't have an ellipsis token yet, yield 3 DOTs instead
                assert line == token.end_line
                assert token.end_col == column + 3

                for start_col in range(column, column + 3):
                    yield (
                        OP,
                        ".",
                        (line, start_col),
                        (token.end_line, start_col + 1),
                        source_line,
                    )
            else:
                token_type = TOKEN_TYPE_MAP.get(ttype)
                if token_type is None:
                    raise ValueError(f"Unknown token type: {ttype!r}")
                yield (
                    token_type,
                    token_str,
                    (line, column),
                    (token.end_line, token.end_col),
                    source_line,
                )
            prev_token = token

            if ttype in _STMT_START_TOKENS or (
                ttype is tt_op and token_str in (";", ":")
            ):
                stmt_start = True
            elif ttype not in _STMT_KEEP_TOKENS:
                stmt_start = False

        if lazy_stashed is not None:
            stashed_token, stashed_str, stashed_line = lazy_stashed
            yield (
                NAME,
                stashed_str,
                (stashed_token.start_line, stashed_token.start_col),
                (stashed_token.end_line, stashed_token.end_col),
                stashed_line,
            )
            if lazy_stashed_nls:
                yield from lazy_stashed_nls
                lazy_stashed_nls.clear()

    except pytokens.UnexpectedEOF:
        raise TokenError("Unexpected EOF in multi-line statement", (line, column))
    except pytokens.TokenizeError as exc:
        raise TokenError(f"Failed to parse: {type(exc).__name__}", (line, column))


def printtoken(
    type: int, token: str, srow_col: Coord, erow_col: Coord, line: str
) -> None:  # for testing
    srow, scol = srow_col
    erow, ecol = erow_col
    print(f"{srow},{scol}-{erow},{ecol}:\t{tok_name[type]}\t{token!r}")


if __name__ == "__main__":  # testing
    if len(sys.argv) > 1:
        token_iterator = tokenize(open(sys.argv[1]).read())
    else:
        token_iterator = tokenize(sys.stdin.read())

    for tok in token_iterator:
        printtoken(*tok)
