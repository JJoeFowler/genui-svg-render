"""Keeps the one count of what the reader of an answer looks at ahead of its place.

An answer is read from front to back, and that alone grows with its length only. But to
know what stands at a place, the reader has to look ahead: for the ``}`` of a tag, for
the ``</svg>`` of a drawing, for the end of a comment. Often it then goes on right after
the place where it stood, and reads the same characters again. An answer can be made so
that this happens at each of a million places, and no budget counts it.

So everything that looks ahead goes through the ``LookAhead`` of the answer. It charges
each character, whether the look was in vain or not, and a reader doesn't have to prove
that it never comes back to one. The exception is ``_markdown_code.py``, which finds
code: it reads each line forward, once or twice, and keeps what it found out. The search
for the next piece of the answer is charged as well, though it seems to go forward only.
Once ``_MAX_LOOKED_AHEAD`` is reached, the answer is given up at that place, as
``_answer.py`` describes.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Final

# How many characters of an answer may be looked at ahead, added up over all looks. An
# ordinary answer needs each of its characters about twice. One made to be slow needs
# them thousands of times, and a very long one that names ``<svg>`` outside code far
# more than a hundred times can reach the limit as well.
#
# It is checked before each piece of the answer. A piece looks at no character more than
# a few times, so the count ends at most that much above.
_MAX_LOOKED_AHEAD: Final = 16_000_000


class LookAhead:
    """Looks ahead in an answer, and counts how far."""

    def __init__(self, text: str) -> None:
        """Start with nothing looked at.

        Args:
            text: The answer, as UTF-16 units.

        """
        self._text = text
        self._looked = 0
        # From where on a mark is known not to come any more, by the mark.
        self._missing: dict[str, int] = {}

    @property
    def is_used_up(self) -> bool:
        """Whether so much was looked at that nothing more may be."""
        return self._looked >= _MAX_LOOKED_AHEAD

    def charge(self, start: int, end: int) -> None:
        """Count a part of the answer as looked at.

        Args:
            start: Where it starts.
            end: Where it ends.

        """
        self._looked += end - start

    def slice(self, start: int, end: int) -> str:
        """Take a part of the answer out, to be read.

        Args:
            start: Where it starts.
            end: Where it ends.

        Returns:
            The part.

        """
        self.charge(start, end)
        return self._text[start:end]

    def after(self, mark: str, start: int) -> int | None:
        """Find the next place of a mark such as ``-->``.

        That there is none is remembered, so that no later place asks the rest of the
        answer again.

        Args:
            mark: The mark.
            start: Where to start.

        Returns:
            The place after it, or None when it doesn't come.

        """
        missing_from = self._missing.get(mark)
        if missing_from is not None and start >= missing_from:
            return None
        found = self._text.find(mark, start)
        if found < 0:
            self._missing[mark] = start
            self.charge(start, len(self._text))
            return None
        end = found + len(mark)
        self.charge(start, end)
        return end

    def search(self, pattern: re.Pattern[str], start: int) -> re.Match[str] | None:
        """Find the first match of a pattern.

        Args:
            pattern: The pattern.
            start: Where to start.

        Returns:
            The match, or None.

        """
        found = pattern.search(self._text, start)
        self.charge(start, len(self._text) if found is None else found.end())
        return found

    def end_from(self, start: int, find: Callable[[str, int], int]) -> int:
        """Let a reader find the end of something.

        One that raises an error may have read the whole rest of the answer, so that is
        what it costs.

        Args:
            start: Where it starts.
            find: Finds the end in a text from a place on, and reads nothing behind it.

        Returns:
            What ``find`` returned.

        """
        end = len(self._text)
        try:
            end = find(self._text, start)
        finally:
            self.charge(start, end)
        return end
