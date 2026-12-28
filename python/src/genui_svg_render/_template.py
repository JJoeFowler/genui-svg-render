"""Reads a drawing's template: its markup, ``{expressions}`` and blocks.

``tokenize_template`` cuts it into pieces and ``build_tree`` nests the blocks. Both work
on text as UTF-16 units.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass

from genui_svg_render._errors import ExprError, RefusalCode
from genui_svg_render._raw_sections import RawSections
from genui_svg_render._text import (
    LINE_BREAK_CLASS,
    WHITESPACE,
    WHITESPACE_CLASS,
    XML_NAME_CLASS,
    XML_NAME_PAIR,
)
from genui_svg_render._tokens import can_name_value, find_loop_as, match_brace

# A drawing's markup, before or after it runs, past this many characters is refused.
MAX_MARKUP = 2_000_000

# {#each} and {#if} blocks nested deeper than this are refused; real drawings nest two
# or three.
_MAX_BLOCKS = 64

# A block tag's inside: #each, #if, :else or /each, and whatever follows the word.
_BLOCK_TAG = re.compile(
    rf"([#:/])([A-Za-z0-9_]++)[{WHITESPACE_CLASS}]*+([\s\S]*)", re.ASCII
)

# The "if …" after ":else", which makes it an {:else if …}; "if(…)" needs no space.
_ELSE_IF = re.compile(rf"if(?![A-Za-z0-9_])[{WHITESPACE_CLASS}]*+([\s\S]+)")

# What follows the "as" of an {#each}: the item's name, the index's name when there is
# one, and a key in parentheses. Nothing after the comma means no index, the same as no
# comma.
_NAME = "([A-Za-z_$][A-Za-z0-9_$]*+)"
_EACH_NAMES = re.compile(
    rf"[{WHITESPACE_CLASS}]*+{_NAME}[{WHITESPACE_CLASS}]*+"
    rf"(?:,[{WHITESPACE_CLASS}]*+(?:{_NAME}[{WHITESPACE_CLASS}]*+)?)?"
    rf"(?:\([\s\S]*\)[{WHITESPACE_CLASS}]*+)?"
)

# The attribute at the end of the text before an expression, as in " cx=" before {x},
# with one space before it when there is one and any around the "=". A match may only
# start where a name does: tried from every letter of a long word, the search would take
# the square of the word's length.
_ATTRIBUTE_BEFORE = re.compile(
    rf"[{WHITESPACE_CLASS}]?(?<![{XML_NAME_CLASS}:])(?<!{XML_NAME_PAIR})"
    rf"((?:[{XML_NAME_CLASS}:]++|{XML_NAME_PAIR})++)"
    rf"[{WHITESPACE_CLASS}]*+=[{WHITESPACE_CLASS}]*+\Z"
)

# Nothing but space and comments, which show nothing.
_ONLY_COMMENTS = re.compile(
    rf"(?:[{WHITESPACE_CLASS}]++|//[^{LINE_BREAK_CLASS}]*+"
    r"|/\*(?:[^*]++|\*(?!/))*+\*/)*+"
)

# The characters that can end a tag, or start or end a quoted value.
_TAG_STOP = re.compile("[\"'>]")

# What makes a "<" start a tag, a comment or the like. Any other is text, as in `a < b`.
# A brace counts, so that `<{name}>` is refused as a tag without a name and not shown as
# text.
STARTS_TAG = re.compile("<[A-Za-z/!?{]")

# What can follow an attribute's value in a tag, so that no space has to be added.
_AFTER_VALUE = re.compile(rf"[{WHITESPACE_CLASS}/>]")

# Where plain markup may end: at an expression or block, or at a comment and the like.
_MARKUP_STOP = re.compile("[{<]")


@dataclass(frozen=True, slots=True)
class Markup:
    """Plain markup, kept as it is.

    Attributes:
        text: The markup.

    """

    text: str


@dataclass(frozen=True, slots=True)
class OpenAttribute:
    """The start of an attribute whose value is an expression.

    It is kept apart from the markup before it, since an attribute whose value comes out
    empty is not written at all.

    Attributes:
        name: Its name.
        text: Its text up to the value, such as `` cx=``.

    """

    name: str
    text: str


@dataclass(frozen=True, slots=True)
class Expression:
    """An ``{expression}`` whose value is shown.

    Attributes:
        source: Its source.
        attribute: The attribute it is the whole value of, as in ``cx={x}``, or None.
        quote: The quotes it stands between, as in ``class="a {b}"``, or None.

    """

    source: str
    attribute: OpenAttribute | None = None
    quote: str | None = None


@dataclass(frozen=True, slots=True)
class EachTag:
    """``{#each list as item, index}``.

    Attributes:
        source: The expression that gives the list.
        item: The name of the item.
        index: The name of its position, or None.

    """

    source: str
    item: str
    index: str | None


@dataclass(frozen=True, slots=True)
class IfTag:
    """``{#if condition}``.

    Attributes:
        source: The condition.

    """

    source: str


@dataclass(frozen=True, slots=True)
class ElseTag:
    """``{:else}`` or ``{:else if condition}``.

    Attributes:
        source: The condition, or None without one.

    """

    source: str | None


@dataclass(frozen=True, slots=True)
class EndTag:
    """``{/each}`` or ``{/if}``.

    Attributes:
        block: ``each`` or ``if``.

    """

    block: str


type TemplateToken = Markup | Expression | EachTag | IfTag | ElseTag | EndTag


@dataclass(frozen=True, slots=True)
class EachBlock:
    """An ``{#each}`` with what it repeats.

    Attributes:
        tag: Its opening tag.
        body: What each round shows.

    """

    tag: EachTag
    body: list[TemplateNode]


@dataclass(frozen=True, slots=True)
class IfBlock:
    """An ``{#if}`` with its branches.

    Attributes:
        branches: Each condition with what it shows, in order. The condition of an
            ``{:else}`` is None.

    """

    branches: list[tuple[str | None, list[TemplateNode]]]


type TemplateNode = Markup | Expression | EachBlock | IfBlock


def _bad_template(message: str) -> ExprError:
    """Make the error for a block that is unclosed, misplaced or malformed.

    Args:
        message: What is wrong.

    Returns:
        The error, to be raised.

    """
    return ExprError(message, RefusalCode.BAD_TEMPLATE)


# ---------- tokens ----------


@dataclass
class _TagState:
    """Where the markup read so far has left off.

    Attributes:
        is_in_tag: Whether that is inside a tag.
        quote: The quote of the attribute value it is inside, or None. A ``>`` in there,
            as in ``aria-label="a > b"``, does not end the tag.

    """

    is_in_tag: bool = False
    quote: str | None = None

    def open_tag(self) -> None:
        """Move past a ``<`` that starts a tag, unless it is inside a quoted value."""
        if self.quote is None:
            self.is_in_tag = True

    def read(self, text: str) -> None:
        """Move past some plain markup.

        Args:
            text: The markup, without a ``<``.

        """
        for stop in _TAG_STOP.finditer(text):
            character = stop.group()
            if self.quote is not None:
                if character == self.quote:
                    self.quote = None
            elif character == ">":
                self.is_in_tag = False
            elif self.is_in_tag:
                self.quote = character


def tokenize_template(source: str) -> list[TemplateToken]:
    """Cut a template into tokens.

    Args:
        source: The template.

    Returns:
        Its tokens. A comment, CDATA or document type is markup as it stands: a brace or
        an apostrophe in one means nothing.

    Raises:
        ExprError: If the template is too large, a ``{`` has no ``}``, as when a reply
            was cut off, an ``{#each}`` names nothing, a block is not known, or a value
            stands in a tag without being that of an attribute. It would become a name,
            as ``{cx}`` would write ``5`` for Svelte's ``cx={cx}``.

    """
    if len(source) > MAX_MARKUP:
        raise ExprError("The drawing is too large", RefusalCode.TOO_LARGE)
    tokens: list[TemplateToken] = []
    state = _TagState()
    raw_sections = RawSections(source)
    # The markup read since the last token starts here, and is read up to there.
    start = position = 0
    while True:
        stop = _MARKUP_STOP.search(source, position)
        if stop is None:
            break
        opening = stop.start()
        state.read(source[position:opening])
        if stop.group() == "<":
            end = opening if state.is_in_tag else raw_sections.end_of(opening)
            if end == opening:
                if STARTS_TAG.match(source, opening):
                    state.open_tag()
                end += 1
            position = end
            continue

        closing = match_brace(source, opening)
        text = source[start:opening]
        inside = source[opening + 1 : closing].strip(WHITESPACE)
        position = closing + 1
        quote = state.quote if state.is_in_tag else None
        attribute = None
        if state.is_in_tag and quote is None:
            attribute = _ATTRIBUTE_BEFORE.search(text)

        # Between tags a comment shows nothing. As a value it is refused when it runs,
        # as an empty expression: the attribute would be left without one.
        if attribute is None and _ONLY_COMMENTS.fullmatch(inside):
            if text:
                tokens.append(Markup(text))
            start = position
            continue
        block = _BLOCK_TAG.fullmatch(inside)
        if block is None and state.is_in_tag and attribute is None and quote is None:
            raise _bad_template(f"A value without a name: {{{inside}}}")
        if block is None and attribute is not None:
            text = text[: attribute.start()]
        if text:
            tokens.append(Markup(text))
        start = position
        if block is not None:
            tokens.append(_block_tag(inside, *block.groups()))
        else:
            opened = attribute and OpenAttribute(attribute[1], attribute[0])
            # Equal sources become one string, which Python compares at once.
            tokens.append(Expression(sys.intern(inside), opened, quote))
            # JSX needs no space after a value in braces. If this attribute is left out,
            # the space before it goes too, and the next name would run into the one
            # before.
            if opened and not _AFTER_VALUE.match(source, position):
                tokens.append(Markup(" "))
    if start < len(source):
        tokens.append(Markup(source[start:]))
    return tokens


def _block_tag(tag: str, sign: str, word: str, rest: str) -> TemplateToken:
    """Read a block tag.

    Args:
        tag: The whole inside of its braces, for the message.
        sign: ``#``, ``:`` or ``/``.
        word: The word after it.
        rest: What follows the word.

    Returns:
        The token.

    Raises:
        ExprError: If an ``{#each}`` names nothing, or there is no such block, as for
            Svelte's ``{#key}`` or a mistyped ``{:elseif}``. Shown as text, its source
            would stand in the middle of the picture.

    """
    match sign + word:
        case "#each":
            return _each_tag(rest)
        case "#if":
            return IfTag(sys.intern(rest))
        case ":else" if not rest:
            return ElseTag(None)
        case ":else":
            else_if = _ELSE_IF.fullmatch(rest)
            if else_if is not None:
                return ElseTag(sys.intern(else_if[1]))
        case "/each" | "/if":
            return EndTag(word)
    raise _bad_template(f"Unknown block {{{tag}}}")


def _each_tag(head: str) -> EachTag:
    """Read what follows ``#each``: ``list as item, index (key)``.

    Args:
        head: The text. The key only matters to a page that changes, so it is left out
            unread.

    Returns:
        The token.

    Raises:
        ExprError: If the item has no name, or a text or comment does not end, or a name
            is one no expression could use, such as ``if``.

    """
    start = find_loop_as(head)
    names = None if start < 0 else _EACH_NAMES.fullmatch(head, start + len(" as "))
    if names is None:
        raise _bad_template(f"Bad #each: {head}")
    item, index = names.groups()
    if not can_name_value(item) or (index and not can_name_value(index)):
        raise _bad_template(f"Bad #each: {head}")
    # As with a name in an expression, equal ones become one string.
    return EachTag(
        sys.intern(head[:start]), sys.intern(item), index and sys.intern(index)
    )


# ---------- tree ----------


def build_tree(tokens: list[TemplateToken]) -> list[TemplateNode]:
    """Nest a template's tokens.

    Args:
        tokens: The tokens.

    Returns:
        The tree.

    Raises:
        ExprError: If a block never closes, a closing or ``{:else}`` tag has nothing
            open, a branch follows ``{:else}``, or blocks are nested too deeply. A
            broken template is refused, not drawn wrong.

    """
    tree: list[TemplateNode] = []
    # The blocks open now, the innermost last, and where the next node goes.
    open_blocks: list[EachBlock | IfBlock] = []
    nodes = tree
    for token in tokens:
        innermost = open_blocks[-1] if open_blocks else None
        match token:
            case Markup() | Expression():
                nodes.append(token)
            case EachTag() | IfTag():
                block: EachBlock | IfBlock
                body: list[TemplateNode] = []
                if isinstance(token, EachTag):
                    block = EachBlock(token, body)
                else:
                    block = IfBlock([(token.source, body)])
                nodes.append(block)
                open_blocks.append(block)
                nodes = body
                # The template itself counts as one.
                if len(open_blocks) >= _MAX_BLOCKS:
                    raise ExprError("Blocks nested too deeply", RefusalCode.TOO_DEEP)
            case ElseTag(condition):
                if not isinstance(innermost, IfBlock):
                    raise _bad_template("Unexpected {:else}")
                last_condition, _ = innermost.branches[-1]
                if last_condition is None:
                    raise _bad_template("A branch after {:else}")
                nodes = []
                innermost.branches.append((condition, nodes))
            case EndTag(word):
                expected = EachBlock if word == "each" else IfBlock
                if not isinstance(innermost, expected):
                    raise _bad_template(f"Unexpected {{/{word}}}")
                open_blocks.pop()
                nodes = _innermost_nodes(open_blocks, tree)
    if open_blocks:
        name = "each" if isinstance(open_blocks[-1], EachBlock) else "if"
        raise _bad_template(f"Unclosed {{#{name}}}")
    return tree


def _innermost_nodes(
    open_blocks: list[EachBlock | IfBlock], tree: list[TemplateNode]
) -> list[TemplateNode]:
    """Find where the next node goes after a block has closed.

    Args:
        open_blocks: The blocks still open.
        tree: The nodes outside any block.

    Returns:
        The body of the innermost block, or its last branch.

    """
    if not open_blocks:
        return tree
    block = open_blocks[-1]
    return block.body if isinstance(block, EachBlock) else block.branches[-1][1]
