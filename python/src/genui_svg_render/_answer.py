"""Finds every drawing in a whole ChatGPT answer.

An answer is text with drawings in it, and with much that is neither: cards, sliders and
tables of the chat page. A drawing often depends on what stands around it, though:
``{@body const …}`` lines before it, an ``{#each}`` that repeats it, an ``{#if}`` that
shows one of two. This module finds the drawings and those three things, passes over
everything else unread, and gives each drawing what it needs. A drawing whose condition
can't be read, or is written as in JSX, is refused: shown anyway, it could be the one
that was not meant.

It works in two steps: ``_Reader`` finds the pieces and nests them, and ``_Run`` goes
through them, with one budget for the whole answer. No refusal goes further than the
drawings it is about. For the first step, ``MarkdownCode`` knows where the code in the
text ends, and ``PageLexer`` which parts of a tag or of a ``{…}`` are only text or a
comment.

Reading costs no steps, so the first step keeps a count of its own: whatever it looks at
ahead of its place goes through ``LookAhead``.
"""

from __future__ import annotations

import re
from bisect import bisect_left
from collections.abc import Callable
from dataclasses import dataclass, field

from genui_svg_render._budget import (
    LARGEST_COUNT,
    Budget,
    charge_names,
    drawing_budget,
    spend,
)
from genui_svg_render._containers import Scope, share
from genui_svg_render._definitions import (
    DefinitionList,
    DefinitionPlace,
    RunningDefinitions,
    Surroundings,
    WrittenDefinition,
    enter_definitions,
    without_names,
)
from genui_svg_render._errors import ExprError, RefusalCode, as_refusal
from genui_svg_render._evaluator import (
    bind_item,
    evaluate,
    start_next,
)
from genui_svg_render._look_ahead import LookAhead
from genui_svg_render._markdown_code import MarkdownCode
from genui_svg_render._page_lexer import PageLexer
from genui_svg_render._randomness import next_random
from genui_svg_render._renderer import (
    list_items,
    read_template,
)
from genui_svg_render._standalone import SvgOptions, draw_template
from genui_svg_render._template import (
    EachTag,
    ElseTag,
    IfTag,
    TemplateBody,
    read_block_tag,
)
from genui_svg_render._text import (
    LINE_BREAK_CLASS,
    WHITESPACE,
    WHITESPACE_CLASS,
    from_units,
    to_units,
)
from genui_svg_render._tokens import match_brace
from genui_svg_render._values import is_true


@dataclass(frozen=True)
class AnswerDrawing:
    """One drawing of an answer.

    Attributes:
        start: Where its ``<svg`` starts in the answer.
        end: Where it ends, just after its ``</svg>``.
        svg: The drawing as an SVG file of its own, or None when it was refused.
        error: Why it was refused, or None.

    """

    start: int
    end: int
    svg: str | None = None
    error: ExprError | None = None


@dataclass(eq=False)
class _WrittenDrawing:
    """A drawing as it stands in the answer.

    Attributes:
        start: Where its ``<svg`` starts.
        end: Where it ends.
        template: Its tree, or why it could not be read.

    """

    start: int
    end: int
    template: TemplateBody | ExprError


@dataclass(eq=False)
class _Contents:
    """What stands beside each other in the answer or in one of its blocks.

    Attributes:
        parts: The drawings, and the blocks that hold any, in order.
        definitions: The definitions, each with the place where its tag stands.

    """

    parts: list[_WrittenDrawing | _Block] = field(default_factory=list)
    definitions: DefinitionList = field(default_factory=DefinitionList)

    def add_definition(self, start: int, written: WrittenDefinition) -> None:
        """Add a definition, which stands after those already there.

        Args:
            start: Where its tag stands.
            written: The definition.

        """
        self.definitions.add(start, written)


@dataclass(eq=False)
class _Block:
    """An ``{#each}`` or ``{#if}`` around drawings, with what is in it.

    Attributes:
        start: Where its tag stands, which decides which definitions it sees.
        each: What an ``{#each}`` repeats; None for an ``{#if}``.
        branches: One, or those of an ``{#if}`` with their conditions, None for
            ``{:else}``.
        error: Why nothing in it can be shown, or None.
        is_doubtful: Whether its tag is only text when its end never comes. So it is for
            one in a drawing that never ends, which may be a part of that drawing. And
            so it is, outside all other blocks, for an ``{#await}`` and for a tag
            without its ``}``, which may be a word in a sentence.
        held: The drawings and blocks of all branches together, once it is closed.
            Refusing it goes through these and not through the branches: it can have
            hundreds of thousands without a drawing, and stand in a loop.

    """

    start: int
    each: EachTag | None
    branches: list[tuple[str | None, _Contents]]
    error: ExprError | None = None
    is_doubtful: bool = False
    held: list[_WrittenDrawing | _Block] = field(default_factory=list)


# What stands for the list of an {#each} whose tag can't be read.
_UNREAD_EACH = EachTag("", "_", [], None)

# Blocks nested deeper than this are not nested any further, and nothing in them is
# shown.
_MAX_BLOCKS = 64

# What can start something that matters between drawings: code, a drawing, a brace, a
# comment, or any other tag, whose attributes can hold source that is only text.
_PIECE = re.compile(rf"`+|~{{3,}}|<svg(?=[{WHITESPACE_CLASS}/>])|<[A-Za-z]|\{{|<!--")

# How a definition, a block or its end starts. Together with _BRANCH these are the {…}
# this reads; any other belongs to a part of the page. Any amount of space may stand in
# it. Each "{" has only the space after it to look at, and no other "{" looks at the
# same. That holds for _BRANCH, too.
#
# Space after the "#" or "/" is a mistake, as it is in a drawing. Such a tag counts as
# what it was meant to be, and its block is refused (_read_tag). A definition has no
# block, and only one meaning, so with space after its "@" it is read like a right one.
#
# Only space, a comment or the "}" can follow the word of an end. With another sign
# there, as in "{/if/.test(name)}", it is a regular expression.
_TAG_IN_BRACES = re.compile(
    rf"\{{[{WHITESPACE_CLASS}]*(?:@[{WHITESPACE_CLASS}]*(?:body|module|const)\b"
    rf"|#[{WHITESPACE_CLASS}]*(?:each|if|await)\b"
    rf"|/[{WHITESPACE_CLASS}]*(?:each|if|await)(?=[{WHITESPACE_CLASS}}}]|/\*))",
    re.ASCII,
)

# The space in such a tag that may not be there.
_SPACE_IN_TAG = re.compile(rf"^([#/@])[{WHITESPACE_CLASS}]+")

# What a closing tag holds: its word, and after it what may not be there.
_CLOSING_TAG = re.compile(
    rf"/(each|if|await)\b[{WHITESPACE_CLASS}]*([\s\S]*)", re.ASCII
)

# What ends a comment of one line, as in JavaScript.
_LINE_END = re.compile(f"[{LINE_BREAK_CLASS}]")

# Space between the parts of a tag's start.
_SPACE_AT = re.compile(f"[{WHITESPACE_CLASS}]*")

# More characters than the longest word that _TAG_IN_BRACES and _BRANCH look for,
# together with the one that shows where it ends.
_WORD_LENGTH = 12

# What can only be meant as a branch of a block, right or wrong: a colon with a word, a
# number or nothing after it, such as {:else}, {:otherwise} or {:}, and "else" in any
# other spelling, such as {else if b}, {elsif b}, {@else} or {/else}. Everything outside
# ASCII counts as a letter.
#
# In an open block it must not be taken for a part of the page, since that would put the
# drawings of two branches into one. No expression starts with a colon or with the word
# "else". "elseif", "elsif" and "elif" could be names, but who writes them in an {#if}
# means a branch. A longer word such as {elsewhere} is an expression, and a colon with
# another sign, as in {:)}, is text.
_NO_ASCII = rf"[^\x00-\x7f{WHITESPACE_CLASS}]"
_BRANCH = re.compile(
    rf"\{{[{WHITESPACE_CLASS}]*(?:(?:[:@#/][{WHITESPACE_CLASS}]*)?"
    rf"(?:else(?:if)?|elsif|elif)(?![\w$]|{_NO_ASCII})"
    rf"|:[{WHITESPACE_CLASS}]*(?:[\w$}}]|{_NO_ASCII}))",
    re.ASCII,
)

# What a block's tag can't hold when its end was found by its braces alone: the next
# tag, or a drawing. An end found behind these belongs to something else.
_PAST_TAG = re.compile(
    rf"{_TAG_IN_BRACES.pattern}|{_BRANCH.pattern}|<svg(?=[{WHITESPACE_CLASS}/>])",
    re.ASCII,
)

# What can end a drawing or hide its end, outside its tags and inside one. A "</svg"
# with space but no ">" after it is read no further than that space.
_IN_CONTENT = re.compile(
    rf"\{{|<svg(?=[{WHITESPACE_CLASS}/>])|</svg[{WHITESPACE_CLASS}]*>|<!--"
    r"|<!\[CDATA\[|<[A-Za-z/]"
)
_IN_TAG = re.compile("[{\"'>]")
_IN_QUOTES = {'"': re.compile('[{"]'), "'": re.compile("[{']")}

# What hides a drawing's text, with how it ends.
_HIDES = {"<!--": "-->", "<![CDATA[": "]]>"}

_OPENS_SVG = "<svg"

# Where a drawing that never ends is taken to end.
_SVG_TAG = re.compile(rf"<svg(?=[{WHITESPACE_CLASS}/>])|</svg[{WHITESPACE_CLASS}]*>")

# What matters for a condition of JSX in the text between drawings.
_IN_PAGE = re.compile(r"\}|\?\.|\?\?|\?")

# What may stand between a condition and the drawing it chooses, and between that
# drawing and the end of its choice.
_BEFORE_CHOSEN = frozenset(WHITESPACE + "(")
_AFTER_CHOSEN = frozenset(WHITESPACE + ")]")

# What can follow a choice.
_ENDS_CHOICE = ("}", ";", ",", ":", "&&", "||", "??")

_SURROGATE_PAIR = re.compile("[\ud800-\udbff][\udc00-\udfff]")


def _never_closed() -> ExprError:
    """Make the refusal of a block without its end.

    Returns:
        The refusal.

    """
    return ExprError(
        "A block around the drawing never closes", RefusalCode.BAD_TEMPLATE
    )


def _never_ends() -> ExprError:
    """Make the refusal of a drawing without its end.

    Returns:
        The refusal.

    """
    return ExprError("The drawing never ends", RefusalCode.BAD_TEMPLATE)


def _given_up() -> ExprError:
    """Make the refusal of everything that stands where the answer was given up.

    Returns:
        The refusal.

    """
    return ExprError(
        "The answer makes its reader look ahead too often", RefusalCode.TOO_MUCH_WORK
    )


def _end_of_drawing(text: str, start: int) -> int:
    """Find where a drawing ends: after the ``</svg>`` that belongs to its ``<svg``.

    One in a comment, an expression or an attribute does not count.

    It goes from one character that matters to the next and counts the ``<svg`` tags
    open: one that closes itself, or a ``</svg>``, takes one off, and the drawing
    ends when none is left. What matters differs inside a tag, where quotes hide a
    ``>``, and outside one.

    Args:
        text: The answer.
        start: Where its ``<svg`` is.

    Returns:
        The place after it. Nothing behind that was read.

    Raises:
        ExprError: If the drawing or a brace in it never ends.

    """
    depth = 0
    position: int | None = start
    # Whether the tag being read is an <svg …>; None outside a tag.
    is_svg_tag: bool | None = None
    while position is not None:
        pattern = _IN_CONTENT if is_svg_tag is None else _IN_TAG
        stop = pattern.search(text, position)
        if stop is None:
            break
        found = stop.group()
        position = stop.end()
        if found == "{":
            position = match_brace(text, stop.start()) + 1
        elif found in _IN_QUOTES:
            position = _end_of_quotes(text, position, found)
        elif found == ">":
            if is_svg_tag and text[stop.start() - 1] == "/":
                depth -= 1
            if is_svg_tag and depth == 0:
                return position
            is_svg_tag = None
        elif found in _HIDES:
            end = text.find(_HIDES[found], position)
            position = None if end < 0 else end + len(_HIDES[found])
        elif found == _OPENS_SVG:
            depth += 1
            is_svg_tag = True
        elif found.startswith("</svg"):
            depth -= 1
            if depth == 0:
                return position
        else:
            is_svg_tag = False
    raise _never_ends()


def _end_of_quotes(text: str, position: int, quote: str) -> int | None:
    """Find where an attribute in quotes ends.

    An expression inside the quotes can hold the same quote.

    Args:
        text: The answer.
        position: The place after the opening quote.
        quote: The quote.

    Returns:
        The place after the closing one, or None when there is none.

    Raises:
        ExprError: If a brace in it never closes.

    """
    pattern = _IN_QUOTES[quote]
    while (part := pattern.search(text, position)) is not None:
        if part.group() == quote:
            return part.end()
        position = match_brace(text, part.start()) + 1
    return None


@dataclass(eq=False)
class _OpenBrace:
    """A ``{`` of the page that is open, and what is known about a condition in it.

    Attributes:
        start: Where it is.
        has_question: Whether a ``?`` of a condition stands in it, outside any brace
            inside it.
        chosen: The drawings in it that are what a condition chooses.

    """

    start: int
    has_question: bool = False
    chosen: list[_WrittenDrawing] = field(default_factory=list)


class _Conditions:
    """Finds the drawings that a condition of JSX chooses.

    That is ``{a ? (<svg>…</svg>) : (<svg>…</svg>)}`` or ``{a && (<svg>…</svg>)}``. The
    page would show one of them or none. This library doesn't work such a condition out,
    and shown without it, a drawing could be the one that was not meant, so those found
    here are refused.

    Text around a drawing can hold a stray ``{`` or a question mark as well, and that
    must never cost a picture. So three things have to hold: the sign of the condition
    stands directly before the drawing, with only space, comments and ``(`` between;
    what can follow a choice stands directly after it; and the brace around both is
    closed further on. For a ``:`` a ``?`` must have come before it in the same brace,
    too. What can follow includes the sign of another condition: in
    ``{a && <svg>…</svg> || b}`` the drawing is a choice as well.

    It is told of everything in the order it stands, but for the texts and comments of
    the page, where a brace or a ``?`` means nothing.
    """

    def __init__(self, text: str, page: PageLexer, ahead: LookAhead) -> None:
        """Start at the beginning of an answer.

        Args:
            text: The answer, as UTF-16 units.
            page: Knows the comments in the braces read so far.
            ahead: Counts what is looked at.

        """
        self._text = text
        self._page = page
        self._ahead = ahead
        # The braces open now, the innermost last.
        self._open: list[_OpenBrace] = []

    def skip(self, start: int, end: int) -> None:
        """Go through a part of the page with nothing in it that was read.

        A ``}`` closes the innermost brace, and only then is it certain that the
        drawings noted in it stood in a condition. They are refused here, unless they
        have a refusal of their own.

        Args:
            start: Where it starts.
            end: Where it ends. Any ``{`` in it is given to ``open_brace`` instead.

        """
        if not self._open:
            return
        self._ahead.charge(start, end)
        for found in _IN_PAGE.finditer(self._text, start, end):
            if found.group() == "?" and self._open:
                self._open[-1].has_question = True
            elif found.group() == "}" and self._open:
                self._refuse_chosen(
                    ExprError(
                        "A condition such as {a ? b : c} around a drawing is not "
                        "supported; {#if} is",
                        RefusalCode.BAD_TEMPLATE,
                    )
                )

    def give_up(self) -> None:
        """Refuse the drawings that a condition may choose in any brace still open.

        That is for an answer that is given up: nobody knows whether the brace would
        have been closed.
        """
        while self._open:
            self._refuse_chosen(_given_up())

    def _refuse_chosen(self, error: ExprError) -> None:
        """Close the innermost brace and refuse the drawings noted in it.

        Args:
            error: Why, for those that have no refusal of their own.

        """
        for drawing in self._open.pop().chosen:
            if not isinstance(drawing.template, ExprError):
                drawing.template = error

    def open_brace(self, start: int) -> None:
        """Note a brace of the page.

        Args:
            start: Where its ``{`` is.

        """
        self._open.append(_OpenBrace(start))

    def add_drawing(self, drawing: _WrittenDrawing) -> None:
        """Note a drawing when a condition seems to choose it.

        Whether one does is only certain at the ``}``.

        Args:
            drawing: The drawing, whose end was found.

        """
        if not self._open:
            return
        around = self._open[-1]
        text = self._text
        before, after = drawing.start, drawing.end
        while True:
            comment_start = self._page.comment_starts.get(before)
            if comment_start is not None:
                before = comment_start
            elif text[before - 1] in _BEFORE_CHOSEN:
                before -= 1
            else:
                break
        while True:
            comment_end = self._page.comment_ends.get(after)
            if comment_end is not None:
                after = comment_end
            elif after < len(text) and text[after] in _AFTER_CHOSEN:
                after += 1
            else:
                break
        self._ahead.charge(before, drawing.start)
        self._ahead.charge(drawing.end, after)

        sign = text[max(around.start + 1, before - 2) : before]
        if sign in ("&&", "||", "??"):
            is_chosen = text.startswith(_ENDS_CHOICE, after)
        elif sign.endswith("?"):
            is_chosen = text.startswith(":", after)
        else:
            is_else = sign.endswith(":") and around.has_question
            is_chosen = is_else and text.startswith(_ENDS_CHOICE, after)
        if is_chosen:
            around.chosen.append(drawing)


class _Reader:
    """Finds the drawings of an answer and what they depend on."""

    def __init__(self, text: str) -> None:
        """Prepare for one answer.

        Nothing is read yet. The fields are the state of one pass from front to back, so
        a reader is used once.

        Args:
            text: The answer, as UTF-16 units.

        """
        self._text = text
        self._top = _Contents()
        # The blocks open now, the innermost last, and how many more are open past
        # _MAX_BLOCKS and are not nested.
        self._open: list[_Block] = []
        self._ignored = 0
        # The blocks that an {#await} opened. They count as an {#if} that is refused,
        # and are only kept apart to find their own {/await}.
        self._awaits: set[_Block] = set()
        # Where the last drawing that never ended is taken to end.
        self._doubtful_until = 0
        self._code = MarkdownCode(text)
        self._ahead = LookAhead(text)
        self._page = PageLexer(text, self._ahead, self._end_for_page)
        # Where the drawings end that the page lexer came to first, by their start, and
        # how many of the texts and comments it found were passed.
        self._known_ends: dict[int, int] = {}
        self._passed = 0
        self._conditions = _Conditions(text, self._page, self._ahead)

    def read(self) -> _Contents:
        """Read the answer.

        One pattern finds the next piece that could matter: an ``<svg`` or other tag, a
        comment, a code mark, or a ``{``. Code, comments and the tags of blocks are
        passed over as a whole, so what is inside them is never taken for a drawing. Of
        any other tag or brace of the page only the texts and comments are passed over
        (``PageLexer``), since a drawing can stand in it: ``<Card icon={<svg>…</svg>}>``
        holds one, and ``<Card title="<svg>…</svg>">`` doesn't.

        A comment that never ends is only text, and reading goes on right after its
        ``<!--``. An XML or
        HTML reader would hide the rest of the answer. Here the mark is far more often a
        word in a sentence about comments, and then every drawing after it would be
        lost.

        A brace that is no block's tag is part of the page, and reading goes on inside
        it. It is noted for a drawing that a condition in it chooses (``_Conditions``).

        Once the ``LookAhead`` of the answer is used up, the answer is given up at that
        place. What was finished before stays. From there on no end is looked for any
        more: each further drawing is refused, each ``{`` is only text, and so the
        blocks that are open never close. They are refused with all that is in them, the
        doubtful ones too, since nobody knows what would have come. So is a drawing that
        a condition may choose in a brace that is still open.

        Returns:
            Its contents. A block without a drawing in it is left out.

        """
        text = self._text
        position = 0
        while (piece := self._ahead.search(_PIECE, position)) is not None:
            found, start = piece.group(), piece.start()
            position = self._pass_over(position, start)
            if position > start:
                continue
            position = piece.end()
            if found == _OPENS_SVG:
                position = self._read_drawing(start)
            elif found == "<!--":
                position = self._ahead.after("-->", position) or position
            elif found == "{":
                close = self._page.read(start)
                tag_end = self._read_page_tag(start, close)
                if tag_end is not None:
                    position = tag_end
                    continue
                if close is None and text.startswith("{/*", start):
                    # No expression, but what starts so is a comment all the same.
                    end = self._ahead.after("*/", start + len("{/*"))
                    position = end or position
                self._conditions.open_brace(start)
            elif found.startswith("<"):
                # Only for what it hides; a drawing in it is found on the way.
                self._page.read(start)
            else:
                position = self._code.end_of(start, found)
        self._pass_over(position, len(text))
        is_given_up = self._ahead.is_used_up
        if is_given_up:
            self._conditions.give_up()
        while self._open:
            if is_given_up:
                self._open[-1].is_doubtful = False
            self._close(_given_up() if is_given_up else _never_closed())
        return self._top

    def _pass_over(self, position: int, goal: int) -> int:
        """Go over the page up to a place, without the texts and comments before it.

        One that holds the place, or starts there, is passed over to its end, and so is
        each that follows it at once. A row of a million backticks can be half a million
        empty texts, and the reading would take up the rest of the row again after each.

        Args:
            position: Where the reading is.
            goal: The place.

        Returns:
            Where to read on: the place, or the end of what holds it.

        """
        hidden = self._page.hidden
        while self._passed < len(hidden):
            start, end = hidden[self._passed]
            if start > max(position, goal):
                break
            self._passed += 1
            # A tag or a drawing that was read as a whole can hold some, too.
            if start >= position:
                self._conditions.skip(position, start)
                position = end
        if position < goal:
            self._conditions.skip(position, goal)
        return max(position, goal)

    def _end_for_page(self, start: int) -> int | None:
        """Find where a drawing in a tag or a brace of the page ends.

        The end is kept, since the reading comes to the same drawing later.

        Args:
            start: Where its ``<svg`` is.

        Returns:
            The place after it, or None when it never ends.

        """
        try:
            end = self._ahead.end_from(start, _end_of_drawing)
        except ExprError:
            return None
        self._known_ends[start] = end
        return end

    def _read_page_tag(self, start: int, close: int | None) -> int | None:
        """Read a brace of the page if it is a tag.

        That is the tag of a definition, a block, its end or, in an open block, a
        branch. Outside any block the word of a branch is only text.

        Args:
            start: Where its ``{`` is.
            close: Where the page lexer found its ``}``, or None.

        Returns:
            The place after it. None when it is no tag, or one of which only the start
            counts, so that reading goes on inside it.

        """
        if self._ahead.is_used_up:
            return None
        text = self._text
        tag = _TAG_IN_BRACES.match(text, start)
        is_branch = bool(self._open) and _BRANCH.match(text, start) is not None
        mistake = None
        # Where the word of the tag is, when a comment stands before it.
        word_at: int | None = None
        if tag is None and not is_branch:
            found = self._start_behind_comments(start)
            if found is None:
                return None
            behind, word_at = found
            tag = _TAG_IN_BRACES.match(behind)
            is_branch = bool(self._open) and _BRANCH.match(behind) is not None
            if tag is not None and "/" in tag.group() and close is not None:
                # The page lexer could only read it as a regular expression, such as
                # "/if}/". That is hardly meant, and neither is clear enough to draw.
                self._refuse_unclear_end(tag.group(), is_mention=False)
                tag = None
            if tag is None and not is_branch:
                return None
            mistake = "A comment before the word of a tag"
        is_definition = tag is not None and "@" in tag.group()
        close = self._end_of_tag(start, close, is_definition=is_definition)
        inside = None
        if close is not None:
            inside = self._ahead.slice(start + 1, close).strip(WHITESPACE)
        is_read = inside is not None
        if is_branch:
            is_read = self._add_branch(inside)
        elif tag is not None and inside is not None:
            written = inside
            if word_at is not None:
                # Without the comment a definition is a right one. Of any other tag only
                # the word counts, since its block is refused.
                written = tag.group()[1:]
                if is_definition:
                    written = f"@{text[word_at:close]}".strip(WHITESPACE)
            self._read_tag(start, tag.group(), written, mistake)
        elif tag is not None and "#" in tag.group():
            self._push_mistaken(start, tag.group(), "The tag of a block never closes")
        elif tag is not None and "/" in tag.group():
            self._refuse_unclear_end(tag.group(), is_mention=True)
        return close + 1 if is_read and close is not None else None

    def _refuse_unclear_end(self, tag: str, *, is_mention: bool) -> None:
        """Refuse a block because of an end that may be none.

        That is so in ``{/if it's}``, ``{/if "<svg>…</svg>"}`` or
        ``{/* c */ /if}/.test(x)}``. Whether the block ends there isn't known either, so
        it stays open until an end that is right, and the drawings up to there are
        refused with it.

        It is the innermost block of that kind, and those inside it are refused, too.
        With none of that kind the end is text, like any end that closes nothing.

        Args:
            tag: How the end starts, such as ``{/if``.
            is_mention: Whether it may be only a word in a sentence. Otherwise no
                open block is one either, and a refused one stays so even without
                an end.

        """
        is_open = [tag.endswith(self._word_of(block)) for block in self._open]
        if not any(is_open):
            return
        outermost = len(is_open) - 1 - is_open[::-1].index(True)
        for block in self._open[outermost:]:
            error = ExprError("An end that isn't clear", RefusalCode.BAD_TEMPLATE)
            block.error = block.error or error
        if not is_mention:
            for block in self._open:
                block.is_doubtful = False

    def _start_behind_comments(self, start: int) -> tuple[str, int] | None:
        """Give a brace's start without the comments before its first word.

        It is ``{:else`` for ``{/* note */ :else}``. Svelte allows no comment there, so
        such a tag is a mistake. It must not be taken for text, though: the drawings of
        both branches would be shown. Once a comment follows a colon, only a branch can
        be meant, and which one doesn't matter, since its block is refused.

        Args:
            start: Where the brace is.

        Returns:
            Its start without comments, and where its word is; None when it has no
            comment, or one that never ends.

        """
        text = self._text
        position = start + 1
        sign = ""
        has_comment = False
        while True:
            space = _SPACE_AT.match(text, position)
            after = position if space is None else space.end()
            if has_comment:
                # Many braces can stand in one comment and look at the same space.
                self._ahead.charge(position, after)
            position = after
            if text.startswith(("//", "/*"), position):
                if sign == ":":
                    return "{:}", position
                end: int | None
                if text.startswith("//", position):
                    line_end = self._ahead.search(_LINE_END, position)
                    end = None if line_end is None else line_end.end()
                else:
                    end = self._ahead.after("*/", position + 2)
                if end is None:
                    return None
                position = end
                has_comment = True
            elif not sign and text.startswith(("#", ":", "@", "/"), position):
                sign = text[position]
                position += 1
            else:
                break
        if not has_comment:
            return None
        return f"{{{sign}{text[position : position + _WORD_LENGTH]}", position

    def _end_of_tag(
        self, start: int, close: int | None, *, is_definition: bool
    ) -> int | None:
        """Find where the tag of a block or a definition ends.

        The page lexer is asked first, because only it knows a regular expression: the
        quote in ``{#if /'/.test(a)}`` starts no text. What it can't read may still be a
        tag with a mistake in it, whose drawings have to be refused, so then the braces
        are only counted.

        For a block or a branch, an end that is found so counts only when no other tag
        and no drawing stands before it. In ``{:else it's}B{/if} isn't }`` the quotes
        would pair up, and the last brace would close the tag.

        Args:
            start: Where its ``{`` is.
            close: Where the page lexer found its ``}``, or None.
            is_definition: Whether it is the tag of a definition.

        Returns:
            Where its ``}`` is, or None when it never closes.

        """
        if close is not None:
            return close
        try:
            close = self._ahead.end_from(start, match_brace)
        except ExprError:
            return None
        if is_definition:
            return close
        is_past_tag = _PAST_TAG.search(self._ahead.slice(start + 1, close)) is not None
        return None if is_past_tag else close

    def _innermost(self) -> _Contents:
        """Give the place the next piece belongs to.

        Returns:
            The contents of the innermost open block, or of the answer.

        """
        return self._open[-1].branches[-1][1] if self._open else self._top

    def _close(self, error: ExprError | None) -> None:
        """Close the innermost block, and keep it when a drawing is in it.

        Its error is why nothing in it can be shown, such as a missing ``{/each}``. A
        doubtful block with an error is the exception: it began in the text of a drawing
        that was cut off, so its tag is taken as plain text, and what it held moves to
        the place around it.

        Args:
            error: Why nothing in it can be shown, or None.

        """
        block = self._open.pop()
        if error is not None and block.is_doubtful:
            # Its tag was only text, so what follows it stands beside it.
            around = self._innermost()
            for _, body in block.branches:
                around.parts += body.parts
                around.definitions.add_all(body.definitions)
            return
        block.error = block.error or error
        block.held = [part for _, body in block.branches for part in body.parts]
        if block.held:
            self._innermost().parts.append(block)

    def _read_drawing(self, start: int) -> int:
        """Read a drawing.

        Where it ends is found by reading it as a template, because a text or an
        expression in it may hold ``</svg>`` too. When that fails, because a brace or a
        tag never closes, only the text is left to go by: it ends after the first
        ``</svg>``, or before the next ``<svg``, whichever comes first, or else with the
        answer. In the second case it was cut off, or it is only a word in a sentence,
        so reading goes on right after its ``<svg``: a definition or a loop between the
        two may belong to the drawing that follows. Such blocks are doubtful, and count
        as plain text when they never close.

        A drawing that can't be read is kept with its refusal, so that it has its place
        in the list.

        Args:
            start: Where its ``<svg`` is.

        Returns:
            The place where to read on: after it, or after its ``<svg`` when it was cut
            off.

        """
        text = self._text
        position: int | None = None
        template: TemplateBody | ExprError
        end = self._known_ends.get(start)
        try:
            if self._ahead.is_used_up:
                raise _given_up()
            if end is None:
                end = self._ahead.end_from(start, _end_of_drawing)
            template = read_template(self._ahead.slice(start, end))
        except (ExprError, RecursionError) as error:
            template = as_refusal(error)
            if end is None:
                # Found by its text alone when its braces or tags don't match: its own
                # </svg>, or else the next drawing. Then this one was cut off, or it is
                # only a word in a sentence, and what stands between the two may belong
                # to the next one.
                after = start + len(_OPENS_SVG)
                tag = self._ahead.search(_SVG_TAG, after)
                end = len(text) if tag is None else tag.end()
                if tag is not None and tag.group() == _OPENS_SVG:
                    end = self._doubtful_until = tag.start()
                    position = after
        drawing = _WrittenDrawing(start, end, template)
        self._innermost().parts.append(drawing)
        if position is not None:
            return position  # one that was cut off has no end to look behind
        self._conditions.add_drawing(drawing)
        return end

    def _read_tag(
        self, start: int, tag: str, written: str, mistake: str | None
    ) -> None:
        """Read the tag of a definition, a block or its end.

        A definition goes to the innermost open block, and an opening tag starts a new
        one. A closing tag goes to ``_end_block``.

        An opening tag that can't be read still opens a block, with its refusal, so that
        its closing tag finds it and the drawings in it are refused and not lost. Blocks
        past ``_MAX_BLOCKS`` are only counted, and refuse the deepest one kept.

        With space after its ``#`` or ``/`` a tag is a mistake, and so it is with a
        comment before its word. ``{# if a}`` opens a block that is refused, and
        ``{/ if}`` closes one, which is refused then. So does a closing tag with
        anything after its word, such as ``{/if note}``.

        Args:
            start: Where it is.
            tag: How it starts, such as ``{#if``.
            written: What its braces hold.
            mistake: What is known to be wrong with it, or None.

        """
        inside = _SPACE_IN_TAG.sub(r"\1", written)
        if mistake is None and inside != written:
            mistake = f"Space after the {inside[0]} of a tag"
        if mistake is not None and inside.startswith("#"):
            self._push_mistaken(start, tag, mistake)
            return
        is_opening = inside.startswith("#")
        if is_opening and self._is_too_deep():
            return
        if self._ignored and not inside.startswith("@"):
            if inside.startswith("/"):
                self._ignored -= 1
            return
        if inside.startswith("#await"):
            if inside != "#await":  # with nothing to wait for, it is only mentioned
                self._push_await(start)
            return
        closing = _CLOSING_TAG.fullmatch(inside)
        if closing is not None:
            word, rest = closing.groups()
            if rest and mistake is None:
                mistake = "Something after the word of a tag"
            self._end_block(word, mistake)
            return
        try:
            token = read_block_tag(inside)
        except ExprError as error:
            if is_opening:
                each = _UNREAD_EACH if inside.startswith("#each") else None
                self._push(start, each, None, as_refusal(error))
            return
        match token:
            case WrittenDefinition():
                self._innermost().add_definition(start, token)
            case EachTag():
                self._push(start, token, None)
            case IfTag(condition):
                self._push(start, None, condition)

    def _is_too_deep(self) -> bool:
        """Tell whether another block would be nested too deeply.

        Then it is only counted, and the deepest one kept is refused.

        Returns:
            True when it must not be opened.

        """
        if len(self._open) < _MAX_BLOCKS:
            return False
        self._ignored += 1
        deepest = self._open[-1]
        deepest.error = deepest.error or ExprError(
            "Blocks nested too deeply", RefusalCode.TOO_DEEP
        )
        return True

    def _add_branch(self, inside: str | None) -> bool:
        """Read the tag of a branch, such as ``{:else}``, into the innermost block.

        Only an ``{#if}`` has branches here, and none after its ``{:else}``. With any
        other tag nobody knows which of the block's drawings was meant, so the block
        gets a refusal and all of them are refused. So it does when the tag never
        closes: what comes after it may belong to the next branch.

        It is only called inside a block. Outside one such a tag is text.

        Args:
            inside: What its braces hold, or None when it never closes.

        Returns:
            Whether it is one of the two that are known, ``{:else}`` and
            ``{:else if …}``. Of any other only the start was understood, and a drawing
            can stand in the rest.

        """
        if self._ignored:
            return inside is not None
        block = self._open[-1]
        message = "A branch that never closes" if inside is None else "Unknown branch"
        error: ExprError | None = ExprError(message, RefusalCode.BAD_TEMPLATE)
        token: object = None
        try:
            if inside is not None:
                token = read_block_tag(inside)
        except ExprError as refusal:
            error = as_refusal(refusal)
        if not isinstance(token, ElseTag):
            block.error = block.error or error
            return False
        error = None
        if block.each is not None:
            error = ExprError(
                "{:else} in an {#each} around a drawing is not supported",
                RefusalCode.BAD_TEMPLATE,
            )
        else:
            if len(block.branches) > 1 and block.branches[-1][0] is None:
                error = ExprError("A branch after {:else}", RefusalCode.BAD_TEMPLATE)
            block.branches.append((token.source, _Contents()))
        block.error = block.error or error
        return True

    def _push(
        self,
        start: int,
        each: EachTag | None,
        condition: str | None,
        error: ExprError | None = None,
        *,
        is_mention: bool = False,
    ) -> None:
        """Open a block.

        Args:
            start: Where its tag is.
            each: What an ``{#each}`` repeats, or None.
            condition: The condition of an ``{#if}``, or None.
            error: Why the tag can't be read, or None.
            is_mention: Whether its tag may be only a word in a sentence. Then it is
                doubtful, unless it stands in a block that is not.

        """
        is_doubtful = start < self._doubtful_until or (
            is_mention and all(block.is_doubtful for block in self._open)
        )
        branches = [(condition, _Contents())]
        self._open.append(_Block(start, each, branches, error, is_doubtful))

    def _push_await(self, start: int) -> None:
        """Open an ``{#await}``, which shows one of its branches as a promise goes on.

        No drawing can wait for one, so those in it are refused.

        Outside any other block it can be a mention, which is doubtful like a tag in a
        drawing that was cut off: without its end it is taken for a word in a sentence
        and costs no drawing. Inside another block it is not. There a ``{:else}`` after
        it may be the other block's, and as plain text it would let both branches be
        shown.

        Args:
            start: Where its tag is.

        """
        error = ExprError(
            "An {#await} around a drawing is not supported", RefusalCode.BAD_TEMPLATE
        )
        self._push(start, None, None, error, is_mention=True)
        self._awaits.add(self._open[-1])

    def _push_mistaken(self, start: int, tag: str, mistake: str) -> None:
        """Open a block whose tag has a mistake that a mention in a sentence has, too.

        It never closes, as in ``{#if it's false}…{/if}``, or it has space after its
        ``#``, as in ``{# if a}…{/if}``.

        Its drawings are refused when its end comes, such as ``{/if}``, because then a
        block was meant. Without an end it is a word in a sentence, such as "Svelte has
        {#if for this", and costs no drawing. Inside another block it is taken for a
        block in any case: it may have been meant to hide what follows.

        Args:
            start: Where its tag is.
            tag: How the tag starts, such as ``{#if``.
            mistake: What is wrong with it.

        """
        if self._is_too_deep():
            return
        if tag.endswith("await"):
            self._push_await(start)
            return
        each = _UNREAD_EACH if tag.endswith("each") else None
        error = ExprError(mistake, RefusalCode.BAD_TEMPLATE)
        self._push(start, each, None, error, is_mention=True)

    def _word_of(self, block: _Block) -> str:
        """Give the word of a block.

        Args:
            block: The block.

        Returns:
            What stands in its closing tag: ``each``, ``if`` or ``await``.

        """
        if block.each is not None:
            return "each"
        return "await" if block in self._awaits else "if"

    def _end_block(self, word: str, mistake: str | None) -> None:
        """Close the innermost block of a kind, and those left open inside it.

        The latter get a refusal, since they never closed. An end that closes nothing is
        only text.

        Args:
            word: The word in the closing tag.
            mistake: What is wrong with that tag, or None. Then the block is refused.

        """
        if all(self._word_of(block) != word for block in self._open):
            return
        while self._word_of(self._open[-1]) != word:
            self._close(_never_closed())
        ended = self._open[-1]
        if mistake is not None and ended.error is None:
            ended.error = ExprError(mistake, RefusalCode.BAD_TEMPLATE)
        self._close(None)


# How many times the steps of one drawing a whole answer may use, so that one drawing
# that never stops leaves enough for the others.
_STEP_BUDGETS = 2

# The same for the size of what is made.
_SIZE_BUDGETS = 3

# The longest answer that is read, in UTF-16 units. The longest real one known has
# less than a tenth of that.
_MAX_ANSWER = 2_000_000

# How many drawings and blocks of an answer are gone through, each round of a loop
# counted again. Without it a loop could give any number of tiny ones.
#
# Every drawing after that is refused with ``too-much-work`` (_reason_for). All are
# still in the list, since a caller must learn about every drawing of the text. What a
# loop has left is refused only once, so the list can't grow past what the answer's own
# length allows.
_MAX_PARTS = 50_000

# What a round of a loop around a drawing counts for in size, besides the names copied
# for it. The variables of all rounds are kept until the last one is shown, and this
# many rounds more than _MAX_PARTS could never be shown.
_ROUND_COST = 64


def steps_of_answer(max_steps: int) -> int:
    """Work out the steps a whole answer may use.

    Past ``LARGEST_COUNT`` the TypeScript package can't count one by one any more, and
    ``max_steps`` may be as large as that. Python could, but both stop there, so that
    they stay alike. Nobody can wait for so many steps, so no answer notices.

    Args:
        max_steps: The steps of one drawing.

    Returns:
        ``_STEP_BUDGETS`` times as many, but no more than ``LARGEST_COUNT``.

    """
    return min(max_steps * _STEP_BUDGETS, LARGEST_COUNT)


def _too_much_work() -> ExprError:
    """Make the refusal of a drawing that the others have left no work for.

    Returns:
        The refusal.

    """
    return ExprError(
        "The answer needs too much work: its drawings are too many or too large, or "
        "take more than twice max_steps together",
        RefusalCode.TOO_MUCH_WORK,
    )


@dataclass(frozen=True, eq=False)
class _Layer:
    """What a block around a drawing adds to its names.

    Attributes:
        names: The variables of a loop's round.
        definitions: The definitions beside the drawing or around it.
        round: Tells this block, and this round of it, from all others. It is a part of
            what decides the random numbers of its definitions, so that each round has
            its own.

    """

    names: Scope
    definitions: DefinitionList
    round: str


class _Run:
    """One conversion of an answer.

    Attributes:
        drawings: The drawings so far, their places counted in UTF-16 units.

    """

    def __init__(
        self, top: _Contents, scope: Scope, ink: str, font: str, max_steps: int
    ) -> None:
        """Start with the full budget.

        The answer's budget is a few times a drawing's: enough for an answer full of
        large drawings, and still an end for one with a thousand endless ones. The
        answer's own definitions win over the caller's names, so those are left out of
        the scope here.

        Args:
            top: The answer's contents.
            scope: The caller's names.
            ink: The color for each drawing, as UTF-16 units.
            font: The font, too.
            max_steps: The steps for each drawing.

        """
        self.drawings: list[AnswerDrawing] = []
        self._page = (ink, font)
        # What a single drawing may use at most.
        self._full = drawing_budget(max_steps)
        # What is left for the whole answer. Everything that runs spends from this one
        # object, so that a function a loop made still does when a drawing inside the
        # loop calls it.
        self._budget = Budget(
            steps=steps_of_answer(self._full.steps),
            size=self._full.size * _SIZE_BUDGETS,
        )
        # How many more drawings and blocks may be gone through.
        self._parts = _MAX_PARTS
        # The refusal of every drawing that comes after nothing was left.
        self._nothing_left = _too_much_work()
        # The blocks whose drawings were refused because nothing was left. A loop around
        # one doesn't refuse them again on each round.
        self._given_up: set[_Block] = set()
        # The definitions outside any block.
        self._definitions = top.definitions
        # What decides the random numbers of the answer's definitions, together with
        # where each stands. It is another one each time an answer is converted, and
        # stays the same for all of its drawings (_randomness).
        self._seed = f"{next_random()}{next_random()}"
        # The caller's names, without those the answer defines itself.
        # They are the caller's to limit.
        self._scope = without_names(self._definitions.by_name, scope, drawing_budget())

    def show(
        self, parts: list[_WrittenDrawing | _Block], layers: tuple[_Layer, ...] = ()
    ) -> None:
        """Go through what stands beside each other.

        Each is one of the parts an answer may have, which ``_is_spent`` checks: a loop
        inside a loop could go through any number of them without doing any work a
        budget counts.

        Args:
            parts: Drawings and blocks.
            layers: What the blocks around them add, from the outside in.

        """
        for part in parts:
            self._parts -= 1
            if isinstance(part, _WrittenDrawing):
                self._draw(part, layers)
            elif part.error is not None:
                self._refuse(part, part.error)
            elif part.each is not None:
                self._repeat(part, part.each, layers)
            else:
                self._choose(part, layers)

    def _is_spent(self) -> bool:
        """Say whether nothing is left for another drawing.

        Returns:
            True once the answer's budget is used up.

        """
        budget = self._budget
        return budget.steps <= 0 or budget.size <= 0 or self._parts <= 0

    def _reason_for(self, error: ExprError) -> ExprError:
        """Say why a drawing is refused that has a reason of its own.

        That is a mistake in its template or in a block around it. Once nothing is left
        for the answer, that comes first, for every drawing alike. A caller can tell by
        it that the answer was given up there and that a higher limit may show more.
        Otherwise the last drawings would seem to have been looked at.

        Args:
            error: Its own reason.

        Returns:
            That, or the one for an answer with nothing left.

        """
        return self._nothing_left if self._is_spent() else error

    def _with_budget[Result](
        self,
        start: int,
        layers: tuple[_Layer, ...],
        work: Callable[[Budget, Surroundings], Result],
    ) -> Result | ExprError:
        """Run something with no more than one drawing may use.

        What the answer has beyond that is put aside meanwhile and given back
        afterwards. It is the same object all the time, and only its numbers change.
        Work that was refused has still used what it used, since refusing can take as
        long as drawing. When the answer had less left than a drawing may use, and that
        ran out, it is refused because of the other drawings and the message says so;
        its own limit was not reached.

        Args:
            start: Where in the answer it stands.
            layers: What the blocks around it add.
            work: What to do, given the budget and what it can see.

        Returns:
            What ``work`` returned, or the refusal.

        """
        if self._is_spent():
            return _too_much_work()
        budget, full = self._budget, self._full
        steps_aside = max(0, budget.steps - full.steps)
        size_aside = max(0, budget.size - full.size)
        budget.steps -= steps_aside
        budget.size -= size_aside
        steps, size = budget.steps, budget.size
        start_next(budget)
        try:
            around = self._surroundings_of(start, layers)
            around.use(budget)
            return work(budget, around)
        except (ExprError, RecursionError) as error:
            is_answer_spent = (budget.steps < 0 and steps < full.steps) or (
                budget.size < 0 and size < full.size
            )
            return _too_much_work() if is_answer_spent else as_refusal(error)
        finally:
            # Below 0 means that it asked for more than it was given.
            budget.steps = max(0, budget.steps) + steps_aside
            budget.size = max(0, budget.size) + size_aside

    def _surroundings_of(self, start: int, layers: tuple[_Layer, ...]) -> Surroundings:
        """Give what a place in the answer can see.

        These are the caller's names, the definitions outside any block, and what each
        block around the place adds. They are made anew for each budget, because a
        definition is worked out, and paid for, by the drawing that uses it. What a
        loop's round and the definitions of a block need is charged. Those outside any
        block are not gone through here, but looked up by name.

        Args:
            start: The place. It tells also which definitions of the blocks around it
                stand before it, since the places in an answer count through.
            layers: What the blocks add.

        Returns:
            The names and definitions.

        Raises:
            ExprError: If the budget runs out.

        """
        budget, seed = self._budget, self._seed
        outermost = RunningDefinitions(self._definitions, self._scope, budget, seed)
        around = Surroundings(self._scope, DefinitionPlace(outermost, start, None))
        for layer in layers:
            charge_names(budget, len(around.scope) + len(layer.names))
            inner = Surroundings({**around.scope, **layer.names}, around.place)
            seed += f":{layer.round}"
            around = enter_definitions(layer.definitions, start, inner, budget, seed)
        return around

    def _draw(self, drawing: _WrittenDrawing, layers: tuple[_Layer, ...]) -> None:
        """Convert one drawing.

        A drawing that could not be read has its reason already. Any other is run and
        finished with what is left of the answer's budget. The length of its SVG is then
        charged to the answer, because the result stays in memory until the caller gets
        the list. It is charged to the answer and not to the drawing, whose own work is
        done by then. An SVG the answer can't pay is dropped, and the drawing refused
        like any other for which nothing is left: the finished SVG can be a few times
        longer than the markup that was paid for.

        Args:
            drawing: The drawing.
            layers: What the blocks around it add.

        """
        start, end, template = drawing.start, drawing.end, drawing.template
        result: str | ExprError
        if isinstance(template, ExprError):
            result = self._reason_for(template)
        else:
            result = self._with_budget(
                start,
                layers,
                lambda budget, around: draw_template(
                    template, budget, around, self._page
                ),
            )
        if isinstance(result, ExprError):
            self.drawings.append(AnswerDrawing(start, end, error=result))
            return
        try:
            spend(self._budget, len(result), steps=0)
        except ExprError:
            # It refuses for no other reason, and its message is about a single drawing.
            # Below 0 means that it asked for more than there was.
            self._budget.size = 0
            self.drawings.append(AnswerDrawing(start, end, error=_too_much_work()))
            return
        self.drawings.append(AnswerDrawing(start, end, svg=from_units(result)))

    def _refuse(self, block: _Block, error: ExprError) -> None:
        """Refuse every drawing in a block, once each.

        That costs something, too: a loop could do it any number of times. Each is a
        part, and once nothing is left it gets the same reason as a drawing outside a
        block does.

        Args:
            block: The block.
            error: Why, as long as something is left.

        """
        if self._is_spent():
            if block in self._given_up:
                return
            self._given_up.add(block)
        for part in block.held:
            if isinstance(part, _Block):
                self._refuse(part, part.error or error)
            else:
                self._parts -= 1
                reason = self._reason_for(error)
                self.drawings.append(AnswerDrawing(part.start, part.end, error=reason))

    def _repeat(self, block: _Block, each: EachTag, layers: tuple[_Layer, ...]) -> None:
        """Show what an ``{#each}`` holds, once for each item.

        The list and the variables of all rounds are worked out first, as if they were
        one drawing, and then the body is shown once for each. So a list that can't be
        taken apart refuses all rounds. What a round gives is shared with several
        drawings, so none of them may change it.

        When the answer has nothing left, the rounds that remain are refused all at
        once, each drawing in the body one time. Without that, a loop over a million
        items would give a million refusals, which takes time and memory that no budget
        counts.

        Args:
            block: The block.
            each: What it repeats.
            layers: What the blocks around it add.

        """

        def list_rounds(budget: Budget, around: Surroundings) -> list[Scope]:
            """Work out the variables of each round.

            Each round costs a step, ``_ROUND_COST`` and the names it copies. The
            pattern's fallbacks can use the names around the loop, so it is filled in a
            copy of them, and only the loop's own names are kept from that.

            Args:
                budget: Who pays.
                around: What the list can see.

            Returns:
                The variables.

            Raises:
                ExprError: If the list is refused or can't be taken apart.

            """
            rounds: list[Scope] = []
            scope = around.scope
            items = list_items(evaluate(each.source, scope, budget), budget)
            for index, item in enumerate(items):
                spend(budget, _ROUND_COST)
                # Several drawings see the item, and none may change it for the next.
                share(item)
                # A fallback in the pattern can use the names around the loop.
                charge_names(budget, len(scope) + len(each.names))
                inner = dict(scope)
                bind_item(each.item, item, inner, budget)
                names: Scope = {name: inner[name] for name in each.names}
                for value in names.values():
                    share(value)
                if each.index is not None:
                    names[each.index] = float(index)
                rounds.append(names)
            return rounds

        rounds = self._with_budget(block.start, layers, list_rounds)
        if isinstance(rounds, ExprError):
            self._refuse(block, rounds)
            return
        _, body = block.branches[0]
        for index, names in enumerate(rounds):
            if self._is_spent():
                # One refusal of each drawing stands for all rounds that are left.
                self._refuse(block, _too_much_work())
                return
            layer = _Layer(names, body.definitions, f"{block.start}/{index}")
            self.show(body.parts, (*layers, layer))

    def _choose(self, block: _Block, layers: tuple[_Layer, ...]) -> None:
        """Show the branch of an ``{#if}`` whose condition holds, if any does.

        The conditions are worked out in order and only up to the first that holds, as
        in JavaScript, and the drawings pay for them from the answer's budget. When one
        is refused, nobody knows which branch was meant, so all drawings of the block
        are refused. The branch's own definitions join the layers around its drawings.

        Args:
            block: The block.
            layers: What the blocks around it add.

        """

        def find_branch(budget: Budget, around: Surroundings) -> _Contents | None:
            """Work out the conditions, up to the first that holds.

            Args:
                budget: Who pays.
                around: What the conditions can see.

            Returns:
                The branch, or None.

            Raises:
                ExprError: If a condition is refused.

            """
            for condition, body in block.branches:
                if condition is None or is_true(
                    evaluate(condition, around.scope, budget)
                ):
                    return body
            return None

        body = self._with_budget(block.start, layers, find_branch)
        if isinstance(body, ExprError):
            self._refuse(block, body)
        elif body is not None:
            layer = _Layer({}, body.definitions, str(block.start))
            self.show(body.parts, (*layers, layer))


def find_drawings(
    answer: str, options: SvgOptions, scope: Scope, max_steps: int
) -> list[AnswerDrawing]:
    """Convert every drawing in an answer.

    The answer is read once, which finds the drawings and everything around them, and
    then each drawing is run with its part of the answer's budget. The length is checked
    first, since reading is not counted by a budget. Inside, places count UTF-16 units,
    as in JavaScript; they are turned into the places of Python's characters at the end.

    Args:
        answer: The answer's text.
        options: The color and font.
        scope: The caller's names.
        max_steps: The steps for each drawing.

    Returns:
        The drawings, as ``drawings_in_answer`` describes them.

    Raises:
        ExprError: If the answer is longer than ``_MAX_ANSWER``, before anything in it
            is read.

    """
    # Its units are never fewer than its characters, so this needs no copy.
    text = to_units(answer) if len(answer) <= _MAX_ANSWER else answer
    if len(text) > _MAX_ANSWER:
        raise ExprError("The answer is too long", RefusalCode.TOO_LARGE)
    top = _Reader(text).read()
    ink, font = to_units(options.ink), to_units(options.font)
    run = _Run(top, scope, ink, font, max_steps)
    run.show(top.parts)
    # A character that is two units here is one in the caller's text.
    pairs = [pair.start() for pair in _SURROGATE_PAIR.finditer(text)]
    if len(text) == len(answer) or not pairs:
        return run.drawings
    return [
        AnswerDrawing(
            drawing.start - bisect_left(pairs, drawing.start),
            drawing.end - bisect_left(pairs, drawing.end),
            drawing.svg,
            drawing.error,
        )
        for drawing in run.drawings
    ]
