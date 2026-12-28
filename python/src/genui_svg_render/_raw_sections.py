"""Finds the parts of markup whose text is not markup.

These are comments, CDATA, processing instructions and the document type. A quote, a
brace or an ``&`` in one of them means nothing, so whoever reads markup must step over
them whole.
"""

import re
from dataclasses import dataclass

from genui_svg_render._text import WHITESPACE_CLASS

# How the simple sections open and close. A document type has its own rule.
_SECTIONS = (("<!--", "-->"), ("<![CDATA[", "]]>"), ("<?", "?>"))


# What a document type is read by: what can hide a mark, a declared name, and the marks
# themselves.
_DOCTYPE = "<!DOCTYPE"
_DOCTYPE_PART = re.compile(
    rf"<!--|<\?|<!ENTITY[{WHITESPACE_CLASS}]++([^{WHITESPACE_CLASS}%\"']++)|[\"'\[\]>]"
)

# What hides everything in it from a document type, with how each ends.
_HIDES = {"<!--": "-->", "<?": "?>", '"': '"', "'": "'"}


class _Seeker:
    """Finds closing marks for one reading of a text from start to end.

    That a mark is missing is remembered: looking for it again from each of a hundred
    thousand ``<!--`` would take the square of the length.
    """

    def __init__(self, source: str) -> None:
        """Prepare for one text.

        Args:
            source: The markup.

        """
        self._source = source
        self._missing: set[str] = set()

    def after(self, closer: str, start: int) -> int | None:
        """Find the end of the next closing mark.

        Args:
            closer: The mark.
            start: Where to look from.

        Returns:
            The position after it, or None when there is none.

        """
        if closer in self._missing:
            return None
        found = self._source.find(closer, start)
        if found >= 0:
            return found + len(closer)
        self._missing.add(closer)
        return None


@dataclass(frozen=True, slots=True)
class Doctype:
    """A document type.

    Attributes:
        end: The position after it, or None when it never ends.
        entities: The names it gives a meaning of its own with ``<!ENTITY``.

    """

    end: int | None
    entities: list[str]


def read_doctype(source: str, start: int) -> Doctype:
    """Read a document type.

    It ends at the first ``>`` outside the brackets its declarations are in, and outside
    quotes, comments and instructions, which can hold a bracket of their own.

    Args:
        source: The markup.
        start: Where its ``<!DOCTYPE`` is.

    Returns:
        What it holds.

    """
    seeker = _Seeker(source)
    entities: list[str] = []
    is_in_brackets = False
    position = start + len(_DOCTYPE)
    while (part := _DOCTYPE_PART.search(source, position)) is not None:
        mark = part.group()
        position = part.end()
        if mark in _HIDES:
            position = seeker.after(_HIDES[mark], position) or position
        elif part[1] is not None:
            entities.append(part[1])
        elif mark == ">":
            if not is_in_brackets:
                return Doctype(position, entities)
        else:
            is_in_brackets = mark == "["
    return Doctype(None, entities)


class RawSections:
    """Steps over the raw sections of one text.

    A section that never closes is not one, so its text is read as ordinary markup.
    """

    def __init__(self, source: str) -> None:
        """Prepare for one text.

        Args:
            source: The markup.

        """
        self._source = source
        self._seeker = _Seeker(source)
        self._has_open_doctype = False

    def end_of(self, start: int) -> int:
        """Find where the section that opens at a ``<`` ends.

        Args:
            start: Where the ``<`` is.

        Returns:
            The position after the section, or ``start`` when none opens there.

        """
        source = self._source
        for opener, closer in _SECTIONS:
            if source.startswith(opener, start):
                return self._seeker.after(closer, start + len(opener)) or start
        if not source.startswith(_DOCTYPE, start):
            return start

        # One that never ends was read to the last character: once is enough. It is then
        # taken to end at its first ">".
        end = None if self._has_open_doctype else read_doctype(source, start).end
        self._has_open_doctype = end is None
        return end or self._seeker.after(">", start) or start
