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

# Brackets, operators and template literals nested deeper than this are refused.
MAX_NESTING = 200

# Matched where the last token ended. A dot starts a number only when a digit follows
# it. Among the operators longer ones come first, because the first one that fits is
# taken; "?." before a digit is a ternary and a number (`a ? .5 : 1`).
_TOKEN = re.compile(
    rf"""
    (?P<space>
        [{WHITESPACE_CLASS}]++
        |//[^{LINE_BREAK_CLASS}]*+
        |/\*(?:[^*]++|\*(?!/))*+\*/
    )
    |(?P<number>
        0[xX][0-9a-fA-F]+
        |(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?
    )
    |(?P<name>[A-Za-z_$][A-Za-z0-9_$]*+)
    |(?P<text>"(?:[^"\\]|\\[\s\S])*+"|'(?:[^'\\]|\\[\s\S])*+')
    |(?P<mark>
        ===|!==|\.\.\.|\*\*|==|!=|<=|>=|&&|\|\||\?\?|\?\.(?![0-9])|=>
        |/(?!\*)|[-+*%<>!?:.,()\[\]{{}}]
    )
    """,
    re.VERBOSE,
)

# A backslash and what it escapes: a Unicode escape (\u03c0, \u{1F600}), a hexadecimal
# one (\x41), or any one character.
_ESCAPE = re.compile(
    r"\\(?:u\{([0-9a-fA-F]+)\}|u([0-9a-fA-F]{4})|x([0-9a-fA-F]{2})|(\r\n|[\s\S]))"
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

# Inside a template literal, everything up to something that is not plain text.
_TEMPLATE_TEXT = re.compile(r"(?:[^\\`$]|\$(?!\{))++")

# What can change where a brace belongs, in code and inside a template literal.
_CODE_STOP = re.compile(r"[\"'`{}]|/[/*]")
_TEMPLATE_STOP = re.compile(r"\\[\s\S]?|`|\$\{")
# A comment of either kind; one with /* must have its end.
_COMMENT = re.compile(rf"//[^{LINE_BREAK_CLASS}]*+|/\*(?:[^*]++|\*(?!/))*+\*/")
_QUOTED = re.compile(r""""(?:[^"\\]|\\[\s\S])*+"|'(?:[^'\\]|\\[\s\S])*+'""")


def _syntax_error(message: str) -> ExprError:
    """Make the error for a source that is not in the supported language.

    Args:
        message: What is wrong.

    Returns:
        The error, to be raised.

    """
    return ExprError(message, RefusalCode.SYNTAX)


def tokenize(source: str) -> list[Token]:
    """Cut a source into tokens.

    Args:
        source: An expression, as UTF-16 units.

    Returns:
        Its tokens without the space and comments between them, ending with ``End``.

    Raises:
        ExprError: If a text, comment or template literal does not end, an escape is
            malformed, or a character starts no token.

    """
    tokens: list[Token] = []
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
            raise _syntax_error(f"Unexpected character {character}")
        position = match.end()
        written = match.group()
        match match.lastgroup:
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
    return tokens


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
            pieces.append(plain.group())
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
        ExprError: If ``\u`` or ``\x`` has no hexadecimal digits, or there is no such
            character. A label that cannot be read is refused, not drawn wrong.

    """
    in_braces, four_digits, two_digits, character = match.groups()
    digits = in_braces or four_digits or two_digits
    if digits:
        code = int(digits, 16)
        if code > _LAST_CODE_POINT:
            raise ExprError("Bad Unicode escape", RefusalCode.BAD_ESCAPE)
        return to_units(chr(code))
    if character in ("u", "x"):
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
    # How many braces are open in each piece of code being read, a template literal's
    # ${…} inside the code around it. None stands for the template literal itself.
    levels: list[int | None] = [0]
    position = opening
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
            comment = _COMMENT.match(source, stop.start())
            if comment is None:
                raise _syntax_error("Unterminated comment")
            position = comment.end()
        else:
            quoted = _QUOTED.match(source, stop.start())
            if quoted is None:
                raise _syntax_error("Unterminated string")
            position = quoted.end()
