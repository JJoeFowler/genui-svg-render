"""Finds the parts of markup whose text is not markup.

These are comments, CDATA, processing instructions and the document type. A quote, a
brace or an ``&`` in one of them means nothing, so whoever reads markup must step over
them whole.
"""

# How the simple sections open and close. A document type has its own rule.
_SECTIONS = (("<!--", "-->"), ("<![CDATA[", "]]>"), ("<?", "?>"))


class RawSections:
    """Steps over the raw sections of one text.

    A section that never closes is not one, so its text is read as ordinary markup. That
    a closing mark is missing is remembered: looking for it again from each of a hundred
    thousand ``<!--`` would take the square of the length.
    """

    def __init__(self, source: str) -> None:
        """Prepare for one text.

        Args:
            source: The markup.

        """
        self._source = source
        self._missing: set[str] = set()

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
                return self._after(closer, start + len(opener)) or start
        if not source.startswith("<!DOCTYPE", start):
            return start
        end = self._after(">", start)
        if end is None:
            return start

        # Declarations in brackets have a ">" of their own: the type ends after them.
        bracket = source.find("[", start, end)
        if bracket < 0:
            return end
        declared = self._after("]", bracket)
        return (None if declared is None else self._after(">", declared)) or end

    def _after(self, closer: str, start: int) -> int | None:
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
