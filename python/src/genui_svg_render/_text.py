"""Text as JavaScript holds it: a sequence of UTF-16 code units.

JavaScript counts, cuts and searches text in 16-bit units, so an emoji outside the
basic plane has a length of 2 and can be cut in half. Python counts whole characters.
Inside this package, text is therefore a ``str`` in which such a character is written as
its two surrogates, called *units* here. Python's own ``len``, slicing, ``find`` and
comparison then give JavaScript's answers. Text is turned into units where it enters the
package and back into ordinary text where it leaves.
"""

import re

# What JavaScript calls whitespace: its WhiteSpace and LineTerminator characters.
# str.strip() with no argument would also remove U+0085 and U+001C to U+001F, and would
# leave U+FEFF.
WHITESPACE = (
    "\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008"
    "\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
)

# The same as the inside of a pattern's character class. Patterns here use it and
# re.ASCII, because Python's own \s, \w and \d are wider than JavaScript's.
WHITESPACE_CLASS = (
    r"\t\n\v\f\r \u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
)

# What JavaScript counts as the end of a line, for a pattern's character class.
LINE_BREAK_CLASS = r"\n\r\u2028\u2029"

# What can start a name in XML, and what it can go on with, for a pattern's character
# class. The ranges are those of XML 1.0, without the ":" that sets a prefix apart, and
# without the two characters that WHITESPACE has too, U+1680 and U+FEFF. They hold the
# letters of every script.
XML_NAME_START_CLASS = (
    r"A-Za-z_\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u02ff\u0370-\u037d\u037f-\u167f"
    r"\u1681-\u1fff\u200c-\u200d\u2070-\u218f\u2c00-\u2fef\u3001-\ud7ff\uf900-\ufdcf"
    r"\ufdf0-\ufefe\uff00-\ufffd"
)
XML_NAME_CLASS = rf"\u0300-\u036f{XML_NAME_START_CLASS}0-9.\-\u00b7\u203f\u2040"

# A character past U+FFFF that XML allows in a name, at its start too. It is two units,
# so a character class can't hold it.
XML_NAME_PAIR = r"[\ud800-\udb7f][\udc00-\udfff]"

_ASTRAL = re.compile("[\U00010000-\U0010ffff]")
_SURROGATE_PAIR = re.compile("[\ud800-\udbff][\udc00-\udfff]")
_CODE_POINT = re.compile("[\ud800-\udbff][\udc00-\udfff]|[\\s\\S]")


def to_units(text: str) -> str:
    """Write ordinary text as UTF-16 units.

    Args:
        text: Any text; surrogates already in it are kept.

    Returns:
        The text, with each character past U+FFFF as its two surrogates.

    """
    if text.isascii():
        return text
    return _ASTRAL.sub(_split_character, text)


def _split_character(match: re.Match[str]) -> str:
    """Write one character past U+FFFF as its two surrogates.

    Args:
        match: The match of ``_ASTRAL``.

    Returns:
        The high surrogate, then the low one.

    """
    offset = ord(match.group()) - 0x10000
    return chr(0xD800 + (offset >> 10)) + chr(0xDC00 + (offset & 0x3FF))


def from_units(units: str) -> str:
    """Write UTF-16 units as ordinary text.

    Args:
        units: Text as this package holds it.

    Returns:
        The text with each surrogate pair joined into its character. Half of a pair on
        its own stays as it is, as it would in JavaScript; such text cannot be encoded
        as UTF-8.

    """
    if units.isascii():
        return units
    return _SURROGATE_PAIR.sub(_join_pair, units)


def _join_pair(match: re.Match[str]) -> str:
    """Join a surrogate pair into the character it stands for.

    Args:
        match: The match of ``_SURROGATE_PAIR``.

    Returns:
        One character past U+FFFF.

    """
    pair = match.group()
    return chr(0x10000 + ((ord(pair[0]) - 0xD800) << 10) + (ord(pair[1]) - 0xDC00))


def split_code_points(units: str) -> list[str]:
    """Split text into whole characters, as spreading a string does in JavaScript.

    Args:
        units: The text.

    Returns:
        One piece for each character: two units for a surrogate pair, otherwise one.

    """
    if units.isascii():
        return list(units)
    return _CODE_POINT.findall(units)
