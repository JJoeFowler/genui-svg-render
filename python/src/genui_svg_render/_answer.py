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
drawings it is about.
"""

from __future__ import annotations

import re
from bisect import bisect_left
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from functools import partial

from genui_svg_render._budget import Budget, charge_names, drawing_budget, spend
from genui_svg_render._containers import Definition, Scope, share
from genui_svg_render._definitions import LazyDefinition, WrittenDefinition
from genui_svg_render._errors import ExprError, RefusalCode, as_refusal
from genui_svg_render._evaluator import (
    bind_item,
    evaluate,
    start_next,
    use_definitions,
)
from genui_svg_render._renderer import (
    define_in,
    list_items,
    read_template,
    without_names,
)
from genui_svg_render._standalone import SvgOptions, draw_template
from genui_svg_render._template import (
    EachTag,
    ElseTag,
    EndTag,
    IfTag,
    TemplateNode,
    read_block_tag,
)
from genui_svg_render._text import WHITESPACE, WHITESPACE_CLASS, from_units, to_units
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
    template: list[TemplateNode] | ExprError


@dataclass(eq=False)
class _Contents:
    """What stands beside each other in the answer or in one of its blocks.

    Attributes:
        parts: The drawings, and the blocks that hold any, in order.
        definitions: The definitions, with their places.
        written: The same definitions without their places, as a drawing in a block
            needs them: there the last one of a name counts, wherever it stands. The
            list is made while the answer is read, since every round of a loop asks for
            it.

    """

    parts: list[_WrittenDrawing | _Block] = field(default_factory=list)
    definitions: list[tuple[int, WrittenDefinition]] = field(default_factory=list)
    written: list[WrittenDefinition] = field(default_factory=list)

    def add_definition(self, start: int, written: WrittenDefinition) -> None:
        """Add a definition to both lists, after those already there.

        Args:
            start: Where its tag stands.
            written: The definition.

        """
        self.definitions.append((start, written))
        self.written.append(written)


@dataclass(eq=False)
class _Block:
    """An ``{#each}`` or ``{#if}`` around drawings, with what is in it.

    Attributes:
        start: Where its tag stands, which decides which definitions it sees.
        each: What an ``{#each}`` repeats; None for an ``{#if}``.
        branches: One, or those of an ``{#if}`` with their conditions, None for
            ``{:else}``.
        error: Why nothing in it can be shown, or None.
        is_doubtful: Whether its tag stands in a drawing that never ends. Then it may be
            a part of that drawing, and is only text when it never closes.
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


# Blocks nested deeper than this are not nested any further, and nothing in them is
# shown.
_MAX_BLOCKS = 64

# How many characters may be read in vain for the end of a brace or a drawing that never
# ends. Each such search goes on to the end of the answer, and after so many characters
# no further end is looked for. It counts characters and not searches, because a short
# answer can mention ``<svg`` in its sentences hundreds of times and still have a
# drawing at the end, while a few dozen searches through the longest answer take most of
# a minute.
_MAX_SEARCHED = 16_000_000

_BLANK = WHITESPACE_CLASS.replace(r"\n", "")

# What can start something that matters between drawings: code, a drawing, a tag in
# braces or a comment.
_PIECE = re.compile(rf"`+|~{{3,}}|<svg(?=[{WHITESPACE_CLASS}/>])|\{{|<!--")

# The {…} this reads; any other belongs to a part of the page. What starts a branch
# counts however it is misspelled, such as {:elseif …}, {:elsif …} or {else}: taken for
# a part of the page, it would put the drawings of two branches into one.
_TAG_IN_BRACES = re.compile(
    rf"\{{[{WHITESPACE_CLASS}]*(?:@(?:body|module|const)|[#/](?:each|if|else)"
    rf"|:[{WHITESPACE_CLASS}]*(?:each|if|[Ee][Ll][A-Za-z]*)|else(?:if)?|elif)\b",
    re.ASCII,
)

# What a tag starts with that is no branch: a definition, a block or its end.
_NO_BRANCH = ("@", "#", "/")

# How far to look for that. The same limit holds in the TypeScript package.
_TAG_START = 64

# What can end a drawing or hide its end, outside its tags and inside one.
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

# The end of a paragraph, past which inline code does not go.
_BLANK_LINE = re.compile(rf"\n[{_BLANK}]*\n")

# What may stand before the marks of a code block in their line: space, and the marks of
# a quotation.
_BEFORE_FENCE = frozenset(WHITESPACE.replace("\n", "") + ">")

# So many marks or more make a code block when they start a line.
_FENCE = 3

_BACKTICK_OR_LINE_END = re.compile("[`\n]")

_BACKTICKS = re.compile("`+")

# A line that can end a block of code: nothing but marks, in a quotation too. The lines
# end where JavaScript ends them.
_FENCE_LINE = re.compile(
    r"(?:\A|(?<=[\n\r\u2028\u2029]))[ \t>]*(`{3,}|~{3,})[ \t\r]*"
    r"(?=[\n\r\u2028\u2029]|\Z)"
)

# What matters for a condition of JSX in the text between drawings.
_IN_PAGE = re.compile(r"\}|\?\.|\?\?|\?")

# What may stand between a condition and the drawing it chooses, and between that
# drawing and the end of its choice.
_BEFORE_CHOSEN = frozenset(WHITESPACE + "(")
_AFTER_CHOSEN = frozenset(WHITESPACE + ")]")

# What can follow a choice.
_ENDS_CHOICE = ("}", ";", ",", ":")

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


class _CodeEnds:
    """Finds where the pieces of code in an answer end, from front to back.

    The runs of backticks are listed by their length when the first inline code is met,
    and the next empty line is kept until the reading has passed it. So the answer is
    gone through once, however many pieces of code it has.
    """

    def __init__(self, text: str) -> None:
        """Prepare for one answer.

        Args:
            text: The answer, as UTF-16 units.

        """
        self._text = text
        # Where the runs of backticks start, in order, by their length.
        self._runs: dict[int, list[int]] | None = None
        # Where the last empty line looked for starts; -1 before the first.
        self._blank_line = -1

    def find(self, start: int, marks: str) -> int:
        """Find where a piece of code in Markdown ends.

        A block starts at the beginning of its line, after nothing but spaces and ``>``,
        with three marks or more. It ends at a line that holds only the same mark, at
        least as many times, or at the end of the answer. Backticks with another
        backtick later in their line can't start a block, since Markdown allows none in
        a block's first line; they are inline code, which ends at the next run of
        exactly as many backticks, unless an empty line comes first. Marks that start
        neither are plain text, so only they are passed over: skipping more would hide a
        drawing after them.

        Args:
            start: Where its first mark is, never before that of an earlier call.
            marks: Its marks: backticks, or tildes for a block.

        Returns:
            The place after it. That is the end of the text for a block that never
            closes, and just after the marks when they start no code.

        """
        text = self._text
        after = start + len(marks)
        before = start
        while before > 0 and text[before - 1] in _BEFORE_FENCE:
            before -= 1
        starts_line = before == 0 or text[before - 1] == "\n"
        # Backticks with another one later in their line are inline code.
        following = _BACKTICK_OR_LINE_END.search(text, after)
        is_inline = marks.startswith("`") and following and following.group() == "`"
        if len(marks) >= _FENCE and starts_line and not is_inline:
            for line in _FENCE_LINE.finditer(text, after):
                if line[1].startswith(marks):
                    return line.end()
            return len(text)
        if marks.startswith("~"):
            return after
        close = self._next_run(len(marks), after)
        if close is None:
            return after
        if self._blank_line < after:
            blank = _BLANK_LINE.search(text, after)
            self._blank_line = len(text) if blank is None else blank.start()
        return close + len(marks) if close < self._blank_line else after

    def _next_run(self, length: int, position: int) -> int | None:
        """Find the next run of exactly as many backticks.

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
    stands directly before the drawing, with only space and ``(`` between; what can
    follow a choice stands directly after it; and the brace around both is closed
    further on. For a ``:`` a ``?`` must have come before it in the same brace, too.

    It is told of everything in the order it stands, and looks at each character a fixed
    number of times.
    """

    def __init__(self, text: str) -> None:
        """Start at the beginning of an answer.

        Args:
            text: The answer, as UTF-16 units.

        """
        self._text = text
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
        for found in _IN_PAGE.finditer(self._text, start, end):
            if found.group() == "?" and self._open:
                self._open[-1].has_question = True
            elif found.group() == "}" and self._open:
                for drawing in self._open.pop().chosen:
                    if not isinstance(drawing.template, ExprError):
                        drawing.template = ExprError(
                            "A condition such as {a ? b : c} around a drawing is not "
                            "supported; {#if} is",
                            RefusalCode.BAD_TEMPLATE,
                        )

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
        while text[before - 1] in _BEFORE_CHOSEN:
            before -= 1
        while after < len(text) and text[after] in _AFTER_CHOSEN:
            after += 1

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
        # How many characters were read for an end that never came.
        self._searched = 0
        # Where the last drawing that never ended is taken to end.
        self._doubtful_until = 0
        self._code_ends = _CodeEnds(text)
        self._conditions = _Conditions(text)

    def read(self) -> _Contents:
        """Read the answer.

        One pattern finds the next piece that could matter: an ``<svg``, a comment, a
        code mark, or a ``{``. Each is read to its end, and the search goes on after it,
        so what is inside a comment or a code block is never taken for a drawing. Once a
        comment has turned out never to end, later ones aren't searched for their end
        again, since each search would go through the rest of the answer. A brace that
        is no tag is part of the page, and reading goes on inside it. It is only noted,
        for a drawing that a condition in it chooses (``_Conditions``).

        Returns:
            Its contents. A block without a drawing in it is left out.

        """
        text = self._text
        position = 0
        # Whether a comment never ended, so that no later one does.
        has_open_comment = False
        while (piece := _PIECE.search(text, position)) is not None:
            found, start = piece.group(), piece.start()
            self._conditions.skip(position, start)
            position = piece.end()
            if found == _OPENS_SVG:
                position = self._read_drawing(start)
            elif found == "<!--":
                end = -1 if has_open_comment else text.find("-->", position)
                has_open_comment = end < 0
                if end >= 0:
                    position = end + len("-->")
            elif found != "{":
                position = self._code_ends.find(start, found)
            else:
                is_tag = _TAG_IN_BRACES.match(text, start, start + _TAG_START)
                if not is_tag and not text.startswith("{/*", start):
                    self._conditions.open_brace(start)
                    continue
                try:
                    end = self._close_brace(start)
                except ExprError:
                    continue  # a brace that never closes is only text
                position = end + 1
                if is_tag:
                    self._read_tag(start, text[start + 1 : end].strip(WHITESPACE))
        self._conditions.skip(position, len(text))
        while self._open:
            self._close(_never_closed())
        return self._top

    def _close_brace(self, opening: int) -> int:
        """Find the end of a ``{…}``, giving up after too many searches in vain.

        Each failure has read the rest of the answer, so thousands of them would take
        the square of its length, and no budget counts that. ``_MAX_SEARCHED`` does.

        Args:
            opening: Where the ``{`` is.

        Returns:
            Where its ``}`` is.

        Raises:
            ExprError: If it never closes.

        """
        if self._searched >= _MAX_SEARCHED:
            raise ExprError("Unbalanced braces", RefusalCode.SYNTAX)
        try:
            return match_brace(self._text, opening)
        except ExprError:
            self._searched += len(self._text) - opening
            raise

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
                for placed in body.definitions:
                    around.add_definition(*placed)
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
        end: int | None = None
        position: int | None = None
        template: list[TemplateNode] | ExprError
        try:
            end = self._end_of_drawing(start)
            template = read_template(text[start:end])
        except (ExprError, RecursionError) as error:
            template = as_refusal(error)
            if end is None:
                # Found by its text alone when its braces or tags don't match: its own
                # </svg>, or else the next drawing. Then this one was cut off, or it is
                # only a word in a sentence, and what stands between the two may belong
                # to the next one.
                self._searched += len(text) - start
                after = start + len(_OPENS_SVG)
                tag = _SVG_TAG.search(text, after)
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

    def _end_of_drawing(self, start: int) -> int:
        """Find where a drawing ends: after the ``</svg>`` that belongs to its ``<svg``.

        One in a comment, an expression or an attribute does not count.

        It goes from one character that matters to the next and counts the ``<svg`` tags
        open: one that closes itself, or a ``</svg>``, takes one off, and the drawing
        ends when none is left. What matters differs inside a tag, where quotes hide a
        ``>``, and outside one.

        Args:
            start: Where its ``<svg`` is.

        Returns:
            The place after it.

        Raises:
            ExprError: If the drawing or a brace in it never ends.

        """
        if self._searched >= _MAX_SEARCHED:
            raise _never_ends()
        text = self._text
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
                position = self._close_brace(stop.start()) + 1
            elif found in _IN_QUOTES:
                position = self._end_of_quotes(position, found)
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

    def _end_of_quotes(self, position: int, quote: str) -> int | None:
        """Find where an attribute in quotes ends.

        An expression inside the quotes can hold the same quote.

        Args:
            position: The place after the opening quote.
            quote: The quote.

        Returns:
            The place after the closing one, or None when there is none.

        Raises:
            ExprError: If a brace in it never closes.

        """
        pattern = _IN_QUOTES[quote]
        while (part := pattern.search(self._text, position)) is not None:
            if part.group() == quote:
                return part.end()
            position = self._close_brace(part.start()) + 1
        return None

    def _read_tag(self, start: int, inside: str) -> None:
        """Read a tag in braces.

        A definition goes to the innermost open block, and an opening tag starts a new
        one. The tag of a branch goes to ``_add_branch``. A closing tag closes the
        innermost block of its kind, and those opened inside it with a refusal, since
        they never closed. One that closes nothing is only text.

        An opening tag that can't be read still opens a block, with its refusal, so that
        its closing tag finds it and the drawings in it are refused and not lost. Blocks
        past ``_MAX_BLOCKS`` are only counted, and refuse the deepest one kept.

        Args:
            start: Where it is.
            inside: What its braces hold.

        """
        is_opening = inside.startswith("#")
        if is_opening and len(self._open) >= _MAX_BLOCKS:
            self._ignored += 1
            deepest = self._open[-1]
            deepest.error = deepest.error or ExprError(
                "Blocks nested too deeply", RefusalCode.TOO_DEEP
            )
            return
        if self._ignored and not inside.startswith("@"):
            if inside.startswith("/"):
                self._ignored -= 1
            return
        try:
            token = read_block_tag(inside)
        except ExprError as error:
            if not inside.startswith(_NO_BRANCH):
                self._add_branch(as_refusal(error))
            elif is_opening:
                is_each = inside.startswith("#each")
                each = EachTag("", "_", [], None) if is_each else None
                self._push(start, each, None, as_refusal(error))
            return
        if not inside.startswith(_NO_BRANCH):
            self._add_branch(token)
            return
        match token:
            case WrittenDefinition():
                self._innermost().add_definition(start, token)
            case EachTag():
                self._push(start, token, None)
            case IfTag(condition):
                self._push(start, None, condition)
            case EndTag(block):
                self._end_block(is_each=block == "each")

    def _add_branch(self, token: object) -> None:
        """Read the tag of a branch, such as ``{:else}``, into the innermost block.

        Only an ``{#if}`` has branches here, and none after its ``{:else}``. With any
        other tag nobody knows which of the block's drawings was meant, so the block
        gets a refusal and all of them are refused. Outside any block the tag is only
        text.

        Args:
            token: The tag, or why it can't be read. Any other value than an ``ElseTag``
                starts no branch.

        """
        if not self._open:
            return
        block = self._open[-1]
        error: ExprError | None = None
        if isinstance(token, ExprError):
            error = token
        elif not isinstance(token, ElseTag):
            error = ExprError("Unknown branch", RefusalCode.BAD_TEMPLATE)
        elif block.each is not None:
            error = ExprError(
                "{:else} in an {#each} around a drawing is not supported",
                RefusalCode.BAD_TEMPLATE,
            )
        else:
            if len(block.branches) > 1 and block.branches[-1][0] is None:
                error = ExprError("A branch after {:else}", RefusalCode.BAD_TEMPLATE)
            block.branches.append((token.source, _Contents()))
        block.error = block.error or error

    def _push(
        self,
        start: int,
        each: EachTag | None,
        condition: str | None,
        error: ExprError | None = None,
    ) -> None:
        """Open a block.

        Args:
            start: Where its tag is.
            each: What an ``{#each}`` repeats, or None.
            condition: The condition of an ``{#if}``, or None.
            error: Why the tag can't be read, or None.

        """
        is_doubtful = start < self._doubtful_until
        branches = [(condition, _Contents())]
        self._open.append(_Block(start, each, branches, error, is_doubtful))

    def _end_block(self, *, is_each: bool) -> None:
        """Close the innermost block of a kind, and those left open inside it.

        Args:
            is_each: Whether it is an ``{#each}``. An end that closes nothing is only
                text.

        """
        if all((block.each is not None) != is_each for block in self._open):
            return
        while (self._open[-1].each is not None) != is_each:
            self._close(_never_closed())
        self._close(None)


# How many times the steps of one drawing a whole answer may use, so that one drawing
# that never stops leaves enough for the others.
_STEP_BUDGETS = 2

# The same for the size of what is made.
_SIZE_BUDGETS = 3

# The longest answer that is read, in UTF-16 units. The longest real one known has
# less than a tenth of that.
_MAX_ANSWER = 2_000_000

# How many drawings and blocks of an answer are gone through or refused, each round of a
# loop counted again. Without it a loop could give any number of tiny ones.
_MAX_PARTS = 50_000

# What a round of a loop around a drawing counts for in size, besides the names copied
# for it. The variables of all rounds are kept until the last one is shown, and this
# many rounds more than _MAX_PARTS could never be shown.
_ROUND_COST = 64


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
    """What a block around a drawing adds to its scope.

    Attributes:
        names: The variables of a loop's round.
        definitions: The definitions beside the drawing or around it.

    """

    names: Scope
    definitions: list[WrittenDefinition]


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
            steps=self._full.steps * _STEP_BUDGETS,
            size=self._full.size * _SIZE_BUDGETS,
        )
        # How many more drawings and blocks may be gone through.
        self._parts = _MAX_PARTS
        # The blocks whose drawings were refused because nothing was left. A loop around
        # one doesn't refuse them again on each round.
        self._given_up: set[_Block] = set()
        # The answer's definitions outside any block, by each name they give.
        self._by_name: dict[str, list[tuple[int, WrittenDefinition]]] = {}
        for start, written in top.definitions:
            for name in written.names:
                self._by_name.setdefault(name, []).append((start, written))
        # The caller's names, without those the answer defines itself.
        # They are the caller's to limit.
        self._scope = without_names(self._by_name, scope, drawing_budget())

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

    def _with_budget[Result](
        self,
        start: int,
        layers: tuple[_Layer, ...],
        work: Callable[[Budget, Scope, Callable[[str], Definition | None]], Result],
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
            work: What to do, given the budget, the names it can see, and what finds
                the definitions of the answer.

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
        find = self._definitions_at(start)
        use_definitions(budget, find)
        try:
            return work(budget, self._scope_in(layers, budget), find)
        except (ExprError, RecursionError) as error:
            is_answer_spent = (budget.steps < 0 and steps < full.steps) or (
                budget.size < 0 and size < full.size
            )
            return _too_much_work() if is_answer_spent else as_refusal(error)
        finally:
            # Below 0 means that it asked for more than it was given.
            budget.steps = max(0, budget.steps) + steps_aside
            budget.size = max(0, budget.size) + size_aside

    def _definitions_at(self, start: int) -> Callable[[str], Definition | None]:
        """Find the answer's definitions as a place in it sees them.

        An answer that defines a name again, for its next drawing, means the last one
        before that drawing. In the same way a definition means the last one before
        itself, wherever it is used. A name only defined further down is found, too.

        Args:
            start: The place.

        Returns:
            What finds a definition by its name, for one drawing: it keeps what it has
            worked out.

        """
        found: dict[WrittenDefinition, LazyDefinition] = {}

        def find_at(place: int, name: str) -> Definition | None:
            """Find one definition.

            The nearest one written before the place counts. It gets a finder of its
            own, for the place where it is written, so the names in it mean what they
            mean there and not where it is used. One that was found before is the same
            object, so its line runs once for a drawing.

            Args:
                place: Where the name is read.
                name: The name.

            Returns:
                The definition, or None.

            """
            every = self._by_name.get(name)
            if every is None:
                return None
            written_at, written = last_before(every, place)
            if written not in found:
                found[written] = LazyDefinition(
                    written, self._scope, self._budget, partial(find_at, written_at)
                )
            return found[written]

        return partial(find_at, start)

    def _scope_in(self, layers: tuple[_Layer, ...], budget: Budget) -> Scope:
        """Give the scope inside some blocks.

        It is made anew for each budget, because a definition in a block is worked out,
        and paid for, by the drawing that uses it.

        Args:
            layers: What the blocks add.
            budget: Who pays.

        Returns:
            The scope.

        Raises:
            ExprError: If the budget runs out.

        """
        inner = self._scope
        for layer in layers:
            charge_names(budget, len(inner) + len(layer.names))
            inner = {**inner, **layer.names}
            inner = define_in(layer.definitions, inner, budget)
        return inner

    def _draw(self, drawing: _WrittenDrawing, layers: tuple[_Layer, ...]) -> None:
        """Convert one drawing.

        A drawing that could not be read has its refusal already. Any other is run and
        finished with what is left of the answer's budget. The length of its SVG is then
        taken off the answer's size for good, because the result stays in memory until
        the caller gets the list.

        Args:
            drawing: The drawing.
            layers: What the blocks around it add.

        """
        start, end, template = drawing.start, drawing.end, drawing.template
        result: str | ExprError
        if isinstance(template, ExprError):
            result = template
        else:
            result = self._with_budget(
                start,
                layers,
                lambda budget, scope, find: draw_template(
                    template, budget, scope, self._page, find
                ),
            )
        if isinstance(result, ExprError):
            self.drawings.append(AnswerDrawing(start, end, error=result))
            return
        # It is kept until the whole answer is done.
        self._budget.size -= len(result)
        self.drawings.append(AnswerDrawing(start, end, svg=from_units(result)))

    def _refuse(self, block: _Block, error: ExprError) -> None:
        """Refuse every drawing in a block, once each.

        That costs something, too: a loop could do it any number of times.

        Args:
            block: The block.
            error: Why.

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
                self.drawings.append(AnswerDrawing(part.start, part.end, error=error))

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

        def list_rounds(budget: Budget, scope: Scope, _find: object) -> list[Scope]:
            """Work out the variables of each round.

            Each round costs a step, ``_ROUND_COST`` and the names it copies. The
            pattern's fallbacks can use the names around the loop, so it is filled in a
            copy of them, and only the loop's own names are kept from that.

            Args:
                budget: Who pays.
                scope: The names the list can see.

            Returns:
                The variables.

            Raises:
                ExprError: If the list is refused or can't be taken apart.

            """
            rounds: list[Scope] = []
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
        definitions = body.written
        for names in rounds:
            if self._is_spent():
                # One refusal of each drawing stands for all rounds that are left.
                self._refuse(block, _too_much_work())
                return
            self.show(body.parts, (*layers, _Layer(names, definitions)))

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

        def find_branch(
            budget: Budget, scope: Scope, _find: object
        ) -> _Contents | None:
            """Work out the conditions, up to the first that holds.

            Args:
                budget: Who pays.
                scope: The names the conditions can see.

            Returns:
                The branch, or None.

            Raises:
                ExprError: If a condition is refused.

            """
            for condition, body in block.branches:
                if condition is None or is_true(evaluate(condition, scope, budget)):
                    return body
            return None

        body = self._with_budget(block.start, layers, find_branch)
        if isinstance(body, ExprError):
            self._refuse(block, body)
        elif body is not None:
            self.show(body.parts, (*layers, _Layer({}, body.written)))


def last_before[Item](
    places: Sequence[tuple[int, Item]], place: int
) -> tuple[int, Item]:
    """Find the last of some places before another one, by halving the list again.

    An answer can define a name thousands of times and read it in thousands of drawings,
    and no budget counts this search.

    Args:
        places: Places in order, at least one, each with what stands there.
        place: The other place.

    Returns:
        The last one that starts before it, or the first of all when none does.

    """
    before = bisect_left(places, place, key=lambda placed: placed[0])
    return places[max(0, before - 1)]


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
