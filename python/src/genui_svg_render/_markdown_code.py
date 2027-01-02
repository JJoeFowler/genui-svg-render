"""Finds where the code in an answer's Markdown ends.

A drawing in a code block or in inline code is an example, so the reader of an answer
(``_answer.py``) passes over both. How far each goes depends on the lists and quotations
around it, which Markdown writes at the start of every line. This module follows those,
as CommonMark says, and nothing else of Markdown.

It is read from front to back with the answer, and each line once or twice: once to see
where code ends, and once more when it turned out to be outside.
"""

from __future__ import annotations

import re
from bisect import bisect_left
from dataclasses import dataclass
from enum import Enum, auto
from typing import Final

# The end of a line. CommonMark has these three, and not the two rarer ones of
# JavaScript.
_LINE_END = re.compile(r"\r\n?|\n")

# The width of a tab: it goes on to the next column that this divides.
_TAB_WIDTH: Final = 4

# From so many columns on, a line is code by its indentation alone.
_CODE_INDENT: Final = 4

# So many marks or more start a block of code.
_FENCE_MARKS: Final = 3

# The marks of a code block, at the start of what a line says.
_FENCE = re.compile(r"`{3,}|~{3,}")

# The same with nothing but space after them, as a block ends.
_CLOSING_FENCE = re.compile(r"(`{3,}|~{3,})[ \t]*(?=[\r\n]|\Z)")

# What decides whether backticks at the start of a line are a fence.
_BACKTICK_OR_LINE_END = re.compile(r"[`\r\n]")

_BACKTICKS = re.compile("`+")

# A heading, which is always one line.
_HEADING = re.compile(r"#{1,6}(?=[ \t\r\n]|\Z)")

# The line of "=" or "-" under a paragraph that makes it a heading.
_UNDERLINE = re.compile(r"(?:=+|-+)[ \t]*(?=[\r\n]|\Z)")

# What starts an item of a list. CommonMark allows nine digits.
_ITEM_MARKER = re.compile(r"(?:[-+*]|([0-9]{1,9})[.)])(?=[ \t\r\n]|\Z)")

# The space that counts for how far a line is indented.
_BLANKS = re.compile(r"[ \t]*")

# What a line across the page is made of, with space between.
_RULE_MARKS: Final = "-*_"

# So many of them make one.
_RULE_LENGTH: Final = 3


@dataclass(slots=True)
class _Cursor:
    """A place in a line, with its column.

    The space up to the next character has been looked at already, so a tab can be taken
    in parts: only ``column`` moves.

    Attributes:
        column: The column up to which the line is taken.
        next: Where the next character that is no space or tab stands.
        next_column: The column of that character.

    """

    column: int
    next: int
    next_column: int

    @property
    def indent(self) -> int:
        """How many columns of space are left before the next character."""
        return self.next_column - self.column


@dataclass(frozen=True, slots=True)
class _Line:
    """A line, as far as it is about code.

    Attributes:
        start: Where it starts.
        rest: Where its text starts, after the marks of its containers and space.
        indent: By how many columns that is indented in its innermost container.
        is_continued: Whether it goes on with the paragraph or markup of the line
            before.

    """

    start: int
    rest: int
    indent: int
    is_continued: bool


class _Leaf(Enum):
    """What the last line was, as far as the next one depends on it.

    Attributes:
        PARAGRAPH: Text, which the next line may go on with even outside its container.
        MARKUP: Markup of the page, which has no such right.
        NONE: Anything that ends with its line.

    """

    PARAGRAPH = auto()
    MARKUP = auto()
    NONE = auto()


class MarkdownCode:
    """Finds where the pieces of code in an answer end, from front to back.

    It keeps the list items and quotations that are open at the line it has reached. A
    line belongs to an item when it is indented as far as the item's text, and to a
    quotation when it has its ``>``. One that doesn't closes them, and a code block
    inside with them. Only a paragraph goes on without these marks, which CommonMark
    calls a lazy line.
    """

    def __init__(self, text: str) -> None:
        """Start at the beginning of an answer.

        Args:
            text: The answer, as UTF-16 units.

        """
        self._text = text
        # The open containers, from the outside in: for a list item how many columns a
        # line must be indented by to belong to it, and None for a quotation.
        self._containers: list[int | None] = []
        # Where in that list the quotations are. An empty line belongs to every item up
        # to the next of these, and is thus done in one step: hundreds of thousands of
        # empty lines can follow as many items inside each other.
        self._quotes: list[int] = []
        # Where the first line starts that was not read yet.
        self._next_line = 0
        # The last line read, or None before the first, and what it was.
        self._line: _Line | None = None
        self._leaf = _Leaf.NONE
        # Whether the innermost container is an item without any text so far.
        self._is_item_empty = False
        # Where the runs of backticks start, in order, by their length.
        self._runs: dict[int, list[int]] | None = None
        # Where the paragraph that was looked at last ends.
        self._paragraph_end = 0
        # What is known about the last line looked at by _is_rule: where it ends, from
        # where on it holds nothing but one mark of a rule and space, and where the
        # third of these marks from its end is. -1 when there is none.
        self._rule_line_end = -1
        self._rule_from = 0
        self._rule_until = -1

    def end_of(self, start: int, marks: str) -> int:
        r"""Find where a piece of code ends.

        A block starts where a line's text starts, with three marks or more. It ends at
        a line that holds only the same mark, at least as many times, or where the list
        item or quotation around it ends, or with the answer. Backticks with another
        backtick later in their line can't start a block, since Markdown allows none in
        a block's first line.

        Indented by four columns or more, the marks are no fence: CommonMark takes all
        of it for code by its indentation. That ends at the first line with less, so the
        search for the closing marks ends there as well. Only the code up to the closing
        marks is passed over, though the indented text may go on: parts of the page are
        often indented that far, and a drawing among them must not be lost. In the
        middle of a paragraph such a line is only more of its text.

        Other backticks are inline code. It ends at the next run of exactly as many in
        the same paragraph. A paragraph ends at an empty line, and at a line that starts
        something new, such as the next item of a list. A backtick after a backslash is
        only a character, and so are marks that start no code. Only the marks themselves
        are passed over then: skipping more would hide a drawing after them.

        Args:
            start: Where its first mark is, never before that of an earlier call.
            marks: Its marks, as many as stand there: backticks, or tildes.

        Returns:
            The place after it, or just after the marks when they start no code.

        """
        after = start + len(marks)
        while self._next_line <= start:
            self._read_line()

        line = self._line
        if (
            line is not None
            and line.rest == start
            and len(marks) >= _FENCE_MARKS
            and self._is_fence(start)
            and not (line.is_continued and line.indent >= _CODE_INDENT)
        ):
            return self._end_of_block(marks, is_indented=line.indent >= _CODE_INDENT)

        if marks.startswith("~"):
            return after
        # Of several, a backslash takes only the first; the rest is asked for next.
        if self._is_escaped(start):
            return start + 1

        close = self._next_run(len(marks), after)
        if close is None or close >= self._end_of_paragraph(start):
            return after
        return close + len(marks)

    def _is_fence(self, position: int) -> bool:
        """Tell whether the marks at the start of a line can start a block of code.

        Args:
            position: Where the line's text starts.

        Returns:
            True for three tildes or more, and for as many backticks without another one
            later in the line.

        """
        marks = _FENCE.match(self._text, position)
        if marks is None:
            return False
        if marks.group().startswith("~"):
            return True
        stop = _BACKTICK_OR_LINE_END.search(self._text, marks.end())
        return stop is None or stop.group() != "`"

    def _is_escaped(self, position: int) -> bool:
        """Tell whether a character has a backslash before it that counts.

        Of two in a row the first only makes the second a character.

        Args:
            position: Where the character is.

        Returns:
            True after an odd number of backslashes.

        """
        first = position
        while first > 0 and self._text[first - 1] == "\\":
            first -= 1
        return (position - first) % 2 == 1

    def _next_run(self, length: int, position: int) -> int | None:
        """Find the next run of exactly as many backticks.

        The runs are listed by their length when the first inline code is met, so the
        answer is gone through once.

        Args:
            length: How many.
            position: Where to start.

        Returns:
            Where it starts, or None when there is none.

        """
        if self._runs is None:
            self._runs = {}
            for run in _BACKTICKS.finditer(self._text):
                self._runs.setdefault(len(run.group()), []).append(run.start())
        places = self._runs.get(length, [])
        index = bisect_left(places, position)
        return places[index] if index < len(places) else None

    def _end_of_paragraph(self, position: int) -> int:
        """Find where the paragraph around a place ends.

        It reads on to the first line that doesn't go on with it. The result is kept
        until the reading has passed it: a paragraph can hold any number of backticks.

        Args:
            position: The place, in a line that was read.

        Returns:
            Where that line starts, or the end of the text.

        """
        if position < self._paragraph_end:
            return self._paragraph_end
        self._paragraph_end = len(self._text)
        while self._next_line < len(self._text):
            line = self._read_line()
            if not line.is_continued:
                self._paragraph_end = line.start
                break
        return self._paragraph_end

    def _end_of_block(self, marks: str, *, is_indented: bool) -> int:
        """Find the end of the block of code whose first line was read last.

        A line outside one of its containers ends it, and is not taken, so that it is
        read again as an ordinary line.

        Args:
            marks: The marks it starts with.
            is_indented: Whether it is code by its indentation.

        Returns:
            The end of its last line, or the start of the line that ended it.

        """
        text = self._text
        self._leaf = _Leaf.NONE
        while self._next_line < len(text):
            start = self._next_line
            matched, cursor, is_blank = self._match_containers(start)
            if matched < len(self._containers):
                return start

            is_code = cursor.indent >= _CODE_INDENT
            if is_indented and not is_code and not is_blank:
                return start
            line_end = self._take_line(cursor.next)
            if is_code != is_indented:
                continue
            closing = _CLOSING_FENCE.match(text, cursor.next)
            if closing is not None and closing[1].startswith(marks):
                return line_end
        return len(text)

    def _take_line(self, position: int) -> int:
        """Note that a line was read.

        Args:
            position: Any place in it.

        Returns:
            Where it ends, before the characters that end it.

        """
        found = _LINE_END.search(self._text, position)
        if found is None:
            self._next_line = len(self._text)
            return self._next_line
        self._next_line = found.end()
        return found.start()

    def _cursor_at(self, position: int, column: int) -> _Cursor:
        """Go over the spaces and tabs at a place.

        Args:
            position: The place.
            column: Its column.

        Returns:
            The cursor, with nothing of the space taken.

        """
        # The pattern matches nothing at all as well, so there is always a match.
        blanks = _BLANKS.match(self._text, position)
        end = position if blanks is None else blanks.end()
        if "\t" not in self._text[position:end]:
            return _Cursor(column, end, column + end - position)
        next_column = column
        for character in self._text[position:end]:
            next_column += (
                1 if character == " " else _TAB_WIDTH - next_column % _TAB_WIDTH
            )
        return _Cursor(column, end, next_column)

    def _is_at_line_end(self, cursor: _Cursor) -> bool:
        """Tell whether nothing but space is left of a line.

        Args:
            cursor: The place in it.

        Returns:
            True at the end of the line or the text.

        """
        return self._text[cursor.next : cursor.next + 1] in ("", "\n", "\r")

    def _after_quote_mark(self, cursor: _Cursor) -> _Cursor:
        """Take the mark of a quotation, with one column of the space after it.

        Args:
            cursor: The place of its ``>``.

        Returns:
            The place after it.

        """
        after = self._cursor_at(cursor.next + 1, cursor.next_column + 1)
        if after.indent > 0:
            after.column += 1
        return after

    def _match_containers(self, start: int) -> tuple[int, _Cursor, bool]:
        """See to which of the open containers a line belongs, from the outside in.

        Args:
            start: Where the line starts.

        Returns:
            How many it belongs to, the place after their marks, and whether nothing
            follows there.

        """
        containers = self._containers
        cursor = self._cursor_at(start, 0)
        is_blank = self._is_at_line_end(cursor)
        matched_quotes = matched = 0
        while matched < len(containers):
            if is_blank:
                has_quote = matched_quotes < len(self._quotes)
                matched = self._quotes[matched_quotes] if has_quote else len(containers)
                break
            width = containers[matched]
            if width is not None:
                if cursor.indent < width:
                    break
                cursor.column += width
            else:
                is_code = cursor.indent >= _CODE_INDENT
                if is_code or self._text[cursor.next] != ">":
                    break
                cursor = self._after_quote_mark(cursor)
                is_blank = self._is_at_line_end(cursor)
                matched_quotes += 1
            matched += 1
        return matched, cursor, is_blank

    def _close_to(self, kept: int) -> None:
        """Close the innermost containers.

        Args:
            kept: How many stay open.

        """
        del self._containers[kept:]
        while self._quotes and self._quotes[-1] >= kept:
            self._quotes.pop()

    def _read_line(self) -> _Line:
        """Read the next line, which changes what is open.

        First come the containers that are open already, then those the line starts
        itself. What is left says whether it goes on with the paragraph before it. It
        does when it has text and that text starts nothing new; then it may even lack
        the marks of the paragraph's containers, and these stay open.

        A list item with another number than 1 can't start in the middle of a paragraph.
        It can where the line lacks the marks of the paragraph's containers, as the
        ``2.`` after ``> text`` does: the paragraph is inside the quotation, and the
        line is not. CommonMark's words could be read the other way. GitHub and the
        usual programs for Markdown all start a list there, and what they show is what
        a reader sees.

        Markup of the page at the start of a line counts as a paragraph without that
        last right, up to an empty line. CommonMark wouldn't see a code block in it. A
        person who writes three backticks there means one, though, so it is taken for
        one.

        Returns:
            The line.

        """
        text = self._text
        start = self._next_line
        before = self._leaf
        matched, first, is_blank = self._match_containers(start)
        is_inside = matched == len(self._containers)
        if is_blank:
            # An item whose first two lines are empty ends with the second.
            is_over = is_inside and self._is_item_empty
            self._close_to(matched - 1 if is_over else matched)
            self._is_item_empty = False
            return self._finish_line(start, first, _Leaf.NONE)

        cursor = self._open_containers(
            first,
            matched,
            is_in_paragraph=is_inside and before is _Leaf.PARAGRAPH,
        )
        is_new = cursor is not first
        self._is_item_empty = is_new and self._is_at_line_end(cursor)
        if self._is_item_empty:
            return self._finish_line(start, cursor, _Leaf.NONE)

        is_code = cursor.indent >= _CODE_INDENT
        is_one_line = not is_code and (
            self._is_fence(cursor.next)
            or _HEADING.match(text, cursor.next) is not None
            or self._is_rule(cursor.next)
        )
        can_continue = before is _Leaf.PARAGRAPH or (
            is_inside and before is not _Leaf.NONE
        )
        if not is_new and not is_one_line and can_continue:
            is_underline = (
                is_inside
                and before is _Leaf.PARAGRAPH
                and not is_code
                and _UNDERLINE.match(text, cursor.next) is not None
            )
            leaf = _Leaf.NONE if is_underline else before
            return self._finish_line(start, cursor, leaf, is_continued=True)

        if not is_new:
            self._close_to(matched)
        if is_one_line or is_code:
            return self._finish_line(start, cursor, _Leaf.NONE)
        is_markup = text[cursor.next] == "<"
        leaf = _Leaf.MARKUP if is_markup else _Leaf.PARAGRAPH
        return self._finish_line(start, cursor, leaf)

    def _finish_line(
        self, start: int, cursor: _Cursor, leaf: _Leaf, *, is_continued: bool = False
    ) -> _Line:
        """Keep what was found out about a line.

        Args:
            start: Where it starts.
            cursor: Where its text starts.
            leaf: What it is.
            is_continued: Whether it goes on with the line before.

        Returns:
            The line.

        """
        self._take_line(cursor.next)
        self._leaf = leaf
        self._line = _Line(start, cursor.next, cursor.indent, is_continued)
        return self._line

    def _open_containers(
        self, first: _Cursor, matched: int, *, is_in_paragraph: bool
    ) -> _Cursor:
        """Open the list items and quotations that a line starts.

        They stand one inside the other, as in ``- > 1. text``. The containers the line
        doesn't belong to are closed when the first is opened.

        Right after a paragraph, a number other than 1 starts no list, and neither does
        a mark with nothing after it: both are far more often a part of the sentence. A
        line across the page, such as ``* * *``, is no list either.

        Args:
            first: The place after the marks of the containers it belongs to.
            matched: How many those are.
            is_in_paragraph: Whether the line could go on with a paragraph.

        Returns:
            The place after all marks; the same object when it starts none.

        """
        text = self._text
        cursor = first
        while cursor.indent < _CODE_INDENT:
            position = cursor.next
            if text.startswith(">", position):
                if cursor is first:
                    self._close_to(matched)
                self._quotes.append(len(self._containers))
                self._containers.append(None)
                cursor = self._after_quote_mark(cursor)
                continue

            marker = _ITEM_MARKER.match(text, position)
            if marker is None or self._is_rule(position):
                break
            length = len(marker.group())
            after = self._cursor_at(position + length, cursor.next_column + length)
            is_empty = self._is_at_line_end(after)
            if cursor is first:
                is_later_number = marker[1] is not None and int(marker[1]) != 1
                if is_in_paragraph and (is_empty or is_later_number):
                    break
                self._close_to(matched)

            # With five columns of space or more, all but the first are a part of the
            # text, which is then code by its indentation.
            taken = 1 if is_empty or after.indent > _CODE_INDENT else after.indent
            self._containers.append(cursor.indent + length + taken)
            if not is_empty:
                after.column += taken
            cursor = after
        return cursor

    def _is_rule(self, position: int) -> bool:
        """Tell whether a line is a rule across the page from a place on.

        That is three marks or more of one kind, with nothing but space between them. A
        line of a million ``-`` has as many places that a list could start at. So it is
        gone through once, from its end, and then each place is only compared with what
        was found.

        Args:
            position: The place, where a mark may stand.

        Returns:
            True for a rule.

        """
        text = self._text
        if text[position] not in _RULE_MARKS:
            return False
        if position >= self._rule_line_end:
            line_end = _LINE_END.search(text, position)
            self._rule_line_end = len(text) if line_end is None else line_end.start()
            self._rule_until = -1
            mark = ""
            count = 0
            place = self._rule_line_end - 1
            while place >= position:
                character = text[place]
                if character not in " \t":
                    mark = mark or character
                    if character != mark:
                        break
                    count += 1
                    if count == _RULE_LENGTH:
                        self._rule_until = place
                place -= 1
            self._rule_from = place + 1
        return self._rule_from <= position <= self._rule_until
