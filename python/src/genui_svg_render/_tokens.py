"""Cuts an expression into tokens, the first of three steps.

``_tokens`` cuts the source into tokens, ``_parser`` builds a syntax tree from them, and
``_evaluator`` turns the tree into instructions and runs them.
"""

import re
import sys
from dataclasses import dataclass

from genui_svg_render._errors import ExprError, RefusalCode
from genui_svg_render._numbers import text_to_number
from genui_svg_render._text import LINE_BREAK_CLASS, WHITESPACE_CLASS, to_units


@dataclass(frozen=True, slots=True)
class Number:
    """A number.

    Attributes:
        value: Its value.

    """

    value: float


@dataclass(frozen=True, slots=True)
class Text:
    """A text in quotes.

    Attributes:
        value: What it stands for, its escapes already read.

    """

    value: str


@dataclass(frozen=True, slots=True)
class Name:
    """An identifier.

    Attributes:
        value: The name.

    """

    value: str


@dataclass(frozen=True, slots=True)
class Template:
    """A template literal, the text between backticks.

    Attributes:
        texts: Its fixed pieces, one more than there are sources.
        sources: The source of each ``${…}``, parsed later.

    """

    texts: list[str]
    sources: list[str]


@dataclass(frozen=True, slots=True)
class Mark:
    """An operator, a bracket or a comma.

    Attributes:
        value: It, as written.

    """

    value: str


@dataclass(frozen=True, slots=True)
class End:
    """The end of the source."""


type Token = Number | Text | Name | Template | Mark | End


@dataclass(frozen=True, slots=True)
class Tokens:
    """The tokens of a source.

    Attributes:
        items: Them, ending with ``End``.
        line_starts: The places in ``items`` of those a line ended before. A statement
            may end there without a ``;``.

    """

    items: list[Token]
    line_starts: frozenset[int]


# Brackets, operators and template literals nested deeper than this are refused.
MAX_NESTING = 200

# Matched where the last token ended. A dot starts a number only when a digit follows
# it, and none starts with a zero and another digit: `010` is 8 in old JavaScript and an
# error in the modules a drawing is written for, so reading it as 10 would be a guess.
# A text in quotes goes on to the next line only with a backslash; without one its last
# quote is missing. Among the operators longer ones come first, because the first
# one that fits is taken; "?." before a digit is a ternary and a number (`a ? .5 : 1`).
_TOKEN = re.compile(
    rf"""
    (?P<space>
        [{WHITESPACE_CLASS}]++
        |//[^{LINE_BREAK_CLASS}]*+
        |/\*(?:[^*]++|\*(?!/))*+\*/
    )
    |(?P<number>
        0[xX][0-9a-fA-F]+
        |(?!0[0-9])(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?
    )
    |(?P<name>[A-Za-z_$][A-Za-z0-9_$]*+)
    |(?P<text>"(?:[^"\\\n\r]|\\(?:\r\n|[\s\S]))*+"|'(?:[^'\\\n\r]|\\(?:\r\n|[\s\S]))*+')
    |(?P<mark>
        ===|!==|\.\.\.|\*\*=|\+\+|--|\*\*|==|!=|<=|>=|&&|\|\||\?\?|\?\.(?![0-9])|=>
        |\+=|-=|\*=|/=|%=
        |/(?!\*)|[-+*%<>!?:.,()\[\]{{}}=;&|^]
    )
    """,
    re.VERBOSE,
)

# A backslash and what it escapes: a Unicode escape (\u03c0, \u{1F600}), a hexadecimal
# one (\x41), a zero with a digit after it (\01, which _read_escape refuses), or any one
# character.
_ESCAPE = re.compile(
    r"\\(?:u\{([0-9a-fA-F]+)\}|u([0-9a-fA-F]{4})|x([0-9a-fA-F]{2})|(0[0-9]|\r\n|[\s\S]))"
)
# What one character after the backslash stands for, when that is not itself.
_SINGLE_ESCAPES = {
    "n": "\n",
    "t": "\t",
    "r": "\r",
    "b": "\b",
    "f": "\f",
    "v": "\v",
    "0": "\0",
    # A backslash at the end of a line, in each way a line can end.
    "\n": "",
    "\r": "",
    "\r\n": "",
    "\u2028": "",
    "\u2029": "",
}
_LAST_CODE_POINT = 0x10FFFF
_LINE_BREAK = re.compile(f"[{LINE_BREAK_CLASS}]")

# The words JavaScript keeps for itself, so that none of them can name a value. They are
# fine as the name of a property ({ class: 1 }). The parser reads true, false, null and
# typeof before it asks for this list.
_RESERVED = frozenset(
    (
        "break case catch class const continue debugger default delete do else enum "
        "export extends false finally for function if import in instanceof let new "
        "null return super switch this throw true try typeof var void while with"
    ).split()
)

# Inside a template literal, everything up to something that is not plain text.
_TEMPLATE_TEXT = re.compile(r"(?:[^\\`$]|\$(?!\{))++")

# What can change where a brace belongs, in code and inside a template literal.
_CODE_STOP = re.compile(r"[\"'`{}]|/[/*]")
_TEMPLATE_STOP = re.compile(r"\\[\s\S]?|`|\$\{")
# A comment of either kind; one with /* must have its end.
_COMMENT = re.compile(rf"//[^{LINE_BREAK_CLASS}]*+|/\*(?:[^*]++|\*(?!/))*+\*/")
# What can hide the "as" of an {#each}, or be it.
_LOOP_STOP = re.compile(
    rf"[{WHITESPACE_CLASS}](?=as[{WHITESPACE_CLASS}])|[\"'`()\[\]{{}}]|/[/*]"
)
# What can open or close a bracket, or hide one.
_BRACKET_STOP = re.compile(r"[\"'`()\[\]{}]|/[/*]")
_QUOTED = re.compile(r""""(?:[^"\\]|\\[\s\S])*+"|'(?:[^'\\]|\\[\s\S])*+'""")


def _syntax_error(message: str) -> ExprError:
    """Make the error for a source that is not in the supported language.

    Args:
        message: What is wrong.

    Returns:
        The error, to be raised.

    """
    return ExprError(message, RefusalCode.SYNTAX)


def can_name_value(name: str) -> bool:
    """Say whether a drawing may give a value this name.

    The parser asks it for names and parameters, and the template reader for the
    variables of an ``{#each}``.

    Args:
        name: An identifier.

    Returns:
        Whether it is not one of JavaScript's reserved words.

    """
    return name not in _RESERVED


def tokenize(source: str) -> Tokens:
    """Cut a source into tokens.

    One pattern reads any token but a template literal, which can hold expressions with
    texts and braces of their own and is read by a function for it. Where a line ended
    is noted, because JavaScript lets a statement end there without a ``;``.

    Args:
        source: An expression, as UTF-16 units.

    Returns:
        Its tokens without the space and comments between them.

    Raises:
        ExprError: If a text, comment or template literal does not end, an escape is
            malformed, or a character starts no token.

    """
    tokens: list[Token] = []
    line_starts: set[int] = set()
    position = 0
    while position < len(source):
        match = _TOKEN.match(source, position)
        if match is None:
            character = source[position]
            if character == "`":
                template, position = _read_template(source, position)
                tokens.append(template)
                continue
            if character in "\"'":
                raise _syntax_error("Unterminated string")
            if character == "/":
                raise _syntax_error("Unterminated comment")
            if character == "0":
                raise _syntax_error("A number starts with a zero")
            raise _syntax_error(f"Unexpected character {character}")
        position = match.end()
        written = match.group()
        match match.lastgroup:
            case "space":
                if _LINE_BREAK.search(written):
                    line_starts.add(len(tokens))
            case "number":
                tokens.append(Number(text_to_number(written)))
            case "name":
                # Equal names become one string, which Python compares at once, and so
                # do equal texts, which can be names of an object's properties.
                # Otherwise each use of a very long name would read all of it,
                # uncharged.
                tokens.append(Name(sys.intern(written)))
            case "text":
                tokens.append(
                    Text(sys.intern(_ESCAPE.sub(_read_escape, written[1:-1])))
                )
            case "mark":
                tokens.append(Mark(written))
    tokens.append(End())
    return Tokens(tokens, frozenset(line_starts))


def _read_template(source: str, start: int) -> tuple[Template, int]:
    """Read a template literal.

    Args:
        source: The source.
        start: Where its first backtick is.

    Returns:
        The token, and the position after its last backtick.

    Raises:
        ExprError: If it does not end or an escape in it is malformed.

    """
    texts: list[str] = []
    sources: list[str] = []
    pieces: list[str] = []
    position = start + 1
    while position < len(source):
        if plain := _TEMPLATE_TEXT.match(source, position):
            # JavaScript reads every line ending here as one line feed, whichever way
            # the file was saved. An escaped `\r` stays.
            pieces.append(plain.group().replace("\r\n", "\n").replace("\r", "\n"))
            position = plain.end()
        elif escape := _ESCAPE.match(source, position):
            pieces.append(_read_escape(escape))
            position = escape.end()
        elif source[position] == "`":
            texts.append("".join(pieces))
            return Template(texts, sources), position + 1
        elif source[position] == "$":
            end = match_brace(source, position + 1)
            texts.append("".join(pieces))
            pieces = []
            sources.append(source[position + 2 : end])
            position = end + 1
        else:  # a backslash with nothing after it
            break
    raise _syntax_error("Unterminated template literal")


def _read_escape(match: re.Match[str]) -> str:
    r"""Give the text an escape stands for.

    Args:
        match: The match of ``_ESCAPE``.

    Returns:
        A character by its code for ``\u`` and ``\x``, what JavaScript has for ``\n``,
        ``\t`` and the other single letters, nothing for the end of a line, so a long
        text can go on in the next, and any other character itself.

    Raises:
        ExprError: If ``\u`` or ``\x`` has no hexadecimal digits, there is no such
            character, or it is a code in octal (``\101``), which JavaScript no longer
            allows. A label that cannot be read is refused, not drawn wrong.

    """
    in_braces, four_digits, two_digits, character = match.groups()
    digits = in_braces or four_digits or two_digits
    if digits:
        code = int(digits, 16)
        if code > _LAST_CODE_POINT:
            raise ExprError("Bad Unicode escape", RefusalCode.BAD_ESCAPE)
        return to_units(chr(code))
    # A digit here starts a code in octal; only a zero on its own stands for something.
    if character in ("u", "x") or (character[0] in "0123456789" and character != "0"):
        raise ExprError(f"Bad \\{character} escape", RefusalCode.BAD_ESCAPE)
    return _SINGLE_ESCAPES.get(character, character)


def match_brace(source: str, opening: int) -> int:
    """Find the ``}`` that closes a ``{``.

    A brace inside a text, a comment or a template literal does not count, except those
    of a template's ``${…}``, which hold code again.

    Args:
        source: An expression or a whole template.
        opening: Where the ``{`` is.

    Returns:
        Where its ``}`` is.

    Raises:
        ExprError: If the source ends first, or template literals are nested too deeply.

    """
    return _find_end(source, opening, [0])


def find_closing_bracket(source: str, opening: int) -> int:
    """Find the bracket that closes another, of any kind.

    One inside a text, a comment or a template literal does not count.

    It only counts: every opening bracket adds one and every closing one takes one off,
    whatever their kind. Whether the kinds fit each other is found when the text is
    parsed.

    Args:
        source: The source.
        opening: Where the opening bracket is.

    Returns:
        Where the closing one is, or -1 without one.

    Raises:
        ExprError: If a text, comment or template literal before it does not end.

    """
    depth = 0
    position = opening
    while (stop := _BRACKET_STOP.search(source, position)) is not None:
        found = stop.group()
        position = stop.end()
        if found in ("//", "/*"):
            position = _end_of_comment(source, stop.start())
        elif found in "\"'":
            position = _end_of_text(source, stop.start())
        elif found == "`":
            position = _find_end(source, position, [None]) + 1
        elif found in "([{":
            depth += 1
        else:
            depth -= 1
            if depth == 0:
                return stop.start()
    return -1


def find_loop_as(head: str) -> int:
    """Find the ``as`` that ends the list of an ``{#each}``.

    One inside a text, a comment or brackets belongs to the list itself.

    Args:
        head: What follows ``#each``.

    Returns:
        Where the space before it is, or -1 without one.

    Raises:
        ExprError: If a text, comment or template literal before it does not end.

    """
    depth = position = 0
    while (stop := _LOOP_STOP.search(head, position)) is not None:
        found = stop.group()
        position = stop.end()
        if found in ("//", "/*"):
            position = _end_of_comment(head, stop.start())
        elif found in "\"'":
            position = _end_of_text(head, stop.start())
        elif found == "`":
            position = _find_end(head, position, [None]) + 1
        elif found in "([{":
            depth += 1
        elif found in ")]}":
            depth -= 1
        elif depth == 0:
            return stop.start()
    return -1


def _end_of_comment(source: str, start: int) -> int:
    """Find the position after a comment.

    Args:
        source: The source.
        start: Where the comment starts.

    Returns:
        The position.

    Raises:
        ExprError: If it does not end.

    """
    comment = _COMMENT.match(source, start)
    if comment is None:
        raise _syntax_error("Unterminated comment")
    return comment.end()


def _end_of_text(source: str, start: int) -> int:
    """Find the position after a text in quotes.

    Args:
        source: The source.
        start: Where its first quote is.

    Returns:
        The position.

    Raises:
        ExprError: If it does not end.

    """
    quoted = _QUOTED.match(source, start)
    if quoted is None:
        raise _syntax_error("Unterminated string")
    return quoted.end()


def _find_end(source: str, position: int, levels: list[int | None]) -> int:
    """Find the mark that closes the first of some levels.

    Args:
        source: An expression or a whole template.
        position: Where to start reading.
        levels: How many braces are open in each piece of code being read, a template
            literal's ``${…}`` inside the code around it. None stands for the template
            literal itself. This changes it.

    Returns:
        Where the closing ``}`` or backtick is.

    Raises:
        ExprError: If the source ends first, or template literals are nested too deeply.

    """
    while True:
        level = levels[-1]
        stop = (_TEMPLATE_STOP if level is None else _CODE_STOP).search(
            source, position
        )
        if stop is None:
            if level is None:
                raise _syntax_error("Unterminated template literal")
            raise _syntax_error("Unbalanced braces")
        position = stop.end()
        found = stop.group()
        if level is None:
            if found == "`":
                levels.pop()
                if not levels:
                    return stop.start()
            elif found == "${":
                levels.append(1)
                # Two levels for each literal: the text of it and the code in it.
                if len(levels) // 2 > MAX_NESTING:
                    raise ExprError(
                        "The expression is nested too deeply", RefusalCode.TOO_DEEP
                    )
        elif found == "{":
            levels[-1] = level + 1
        elif found == "`":
            levels.append(None)
        elif found == "}":
            levels[-1] = level - 1
            if level == 1:
                levels.pop()
                if not levels:
                    return stop.start()
        elif found in ("//", "/*"):
            position = _end_of_comment(source, stop.start())
        else:
            position = _end_of_text(source, stop.start())
