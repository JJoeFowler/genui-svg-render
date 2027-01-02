"""Reads a drawing's template: its markup, ``{expressions}`` and blocks.

``tokenize_template`` cuts it into pieces and ``build_tree`` nests the blocks. Both work
on text as UTF-16 units.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field

from genui_svg_render._budget import drawing_budget
from genui_svg_render._definitions import (
    DefinitionList,
    WrittenDefinition,
    read_definition,
)
from genui_svg_render._errors import ExprError, RefusalCode
from genui_svg_render._parser import parse_pattern
from genui_svg_render._raw_sections import RawSections
from genui_svg_render._text import (
    LINE_BREAK_CLASS,
    WHITESPACE,
    WHITESPACE_CLASS,
    XML_NAME_CLASS,
    XML_NAME_PAIR,
)
from genui_svg_render._tokens import (
    can_name_value,
    find_closing_bracket,
    find_loop_as,
    match_brace,
)
from genui_svg_render._tree import Pattern, names_in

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

# What follows the pattern of an {#each}, `{x, y}, i (key)`: the index's name and the
# key, each of them optional.
_AFTER_PATTERN = re.compile(
    rf"[{WHITESPACE_CLASS}]*+(?:,[{WHITESPACE_CLASS}]*+"
    rf"(?:{_NAME}[{WHITESPACE_CLASS}]*+)?)?"
    rf"(?:\([\s\S]*\)[{WHITESPACE_CLASS}]*+)?"
)

# A definition's tag. ChatGPT writes {@body const …} and {@module const …}, Svelte
# {@const …}.
_DEFINITION = re.compile(
    rf"@(?:(?:body|module)\b|(?=const\b))[{WHITESPACE_CLASS}]*+([\s\S]*)", re.ASCII
)

# An event's name in JSX, such as onClick, or as HTML and SVG write it, in lowercase.
# The shortest of those are oncut and onend; one is none. Svelte writes a colon,
# on:click.
EVENT_NAME = re.compile(r"on(?:[A-Z]|[a-z]{3,}\Z|:)")

# The tags that group elements in JSX and mean nothing in a picture.
_GROUP_TAG = re.compile("</?>")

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
        item: What each item goes to: a name, or a pattern that takes it apart.
        names: The names in ``item``.
        index: The name of its position, or None.

    """

    source: str
    item: Pattern
    names: list[str]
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


type TemplateToken = (
    Markup | Expression | WrittenDefinition | EachTag | IfTag | ElseTag | EndTag
)


@dataclass(frozen=True, slots=True)
class EachBlock:
    """An ``{#each}`` with what it repeats.

    Attributes:
        tag: Its opening tag.
        body: What each round shows.

    """

    tag: EachTag
    body: TemplateBody


@dataclass(frozen=True, slots=True)
class IfBlock:
    """An ``{#if}`` with its branches.

    Attributes:
        branches: Each condition with what it shows, in order. The condition of an
            ``{:else}`` is None.

    """

    branches: list[tuple[str | None, TemplateBody]]


type TemplateNode = Markup | Expression | WrittenDefinition | EachBlock | IfBlock


@dataclass(eq=False)
class TemplateBody:
    """What a drawing or one of its blocks holds.

    Attributes:
        nodes: The nodes, in order.
        definitions: The definitions among them, each with its place in ``nodes``. They
            are listed here while the template is read, since every round of a loop
            needs them.

    """

    nodes: list[TemplateNode] = field(default_factory=list)
    definitions: DefinitionList = field(default_factory=DefinitionList)

    def add(self, node: TemplateNode) -> None:
        """Add a node after those already there.

        Args:
            node: The node.

        """
        if isinstance(node, WrittenDefinition):
            self.definitions.add(len(self.nodes), node)
        self.nodes.append(node)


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

    Two things that only mean something on a page are left out here: the tags ``<>`` and
    ``</>``, which group elements in JSX, and what an event such as ``onClick`` runs.
    Such a function is not even read, so that it can't cause a refusal.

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
            if not state.is_in_tag and _GROUP_TAG.match(source, opening):
                if start < opening:
                    tokens.append(Markup(source[start:opening]))
                start = position = source.index(">", opening) + 1
                continue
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
        # A definition inside a tag is refused below, as a value without a name.
        is_expression = state.is_in_tag and inside.startswith("@")
        block = None if is_expression else read_block_tag(inside)
        if block is None and state.is_in_tag and attribute is None and quote is None:
            raise _bad_template(f"A value without a name: {{{inside}}}")
        if block is None and attribute is not None:
            text = text[: attribute.start()]
        if text:
            tokens.append(Markup(text))
        start = position
        if block is not None:
            tokens.append(block)
        else:
            opened = attribute and OpenAttribute(attribute[1], attribute[0])
            # Equal sources become one string, which Python compares at once.
            if opened is None or not EVENT_NAME.match(opened.name):
                tokens.append(Expression(sys.intern(inside), opened, quote))
            # JSX needs no space after a value in braces. If this attribute is left out,
            # the space before it goes too, and the next name would run into the one
            # before.
            if opened and not _AFTER_VALUE.match(source, position):
                tokens.append(Markup(" "))
    if start < len(source):
        tokens.append(Markup(source[start:]))
    return tokens


def read_block_tag(tag: str) -> TemplateToken | None:
    """Read a block tag, such as ``{#each …}``, ``{/if}`` or ``{@body …}``.

    A definition is looked for first. A tag that starts with ``#``, ``:`` or ``/`` and
    is none of the known ones is refused, since no expression starts that way. An
    unknown one with ``@`` is left to the expression parser, which refuses it. A closing
    tag with anything after its word, as in ``{/if note}``, is none of the known ones.

    Args:
        tag: The inside of its braces, without space around it.

    Returns:
        The token, or None when this is no block tag but an expression.

    Raises:
        ExprError: If an ``{#each}`` names nothing, or there is no such block, as for
            Svelte's ``{#key}`` or a mistyped ``{:elseif}``. Shown as text, its source
            would stand in the middle of the picture.

    """
    definition = _DEFINITION.fullmatch(tag)
    if definition is not None:
        return read_definition(definition[1])
    block = _BLOCK_TAG.fullmatch(tag)
    if block is None:
        return None
    sign, word, rest = block.groups()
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
        case "/each" | "/if" if not rest:
            return EndTag(word)
    raise _bad_template(f"Unknown block {{{tag}}}")


def _each_tag(head: str) -> EachTag:
    """Read what follows ``#each``: ``list as item, index (key)``.

    The ``as`` is the first one outside brackets, texts and comments, since the list may
    hold the word itself. The usual case, plain names, is read with one pattern. When
    that doesn't fit, the item is a pattern in brackets, whose end is found first and
    which the expression parser then reads.

    Args:
        head: The text. The key only matters to a page that changes, so it is left out
            unread.

    Returns:
        The token.

    Raises:
        ExprError: If the item has no name, or a text or comment does not end, or a name
            is one no expression could use, such as ``if``.

    """
    bad = _bad_template(f"Bad #each: {head}")
    start = find_loop_as(head)
    if start < 0:
        raise bad
    # As with a name in an expression, equal ones become one string.
    source = sys.intern(head[:start])
    start += len(" as ")
    names = _EACH_NAMES.fullmatch(head, start)
    if names is not None:
        item, index = names.groups()
        if not can_name_value(item) or (index and not can_name_value(index)):
            raise bad
        item = sys.intern(item)
        return EachTag(source, item, [item], index and sys.intern(index))

    while start < len(head) and head[start] in WHITESPACE:
        start += 1
    if head[start : start + 1] not in ("[", "{"):
        raise bad
    end = find_closing_bracket(head, start) + 1
    after = _AFTER_PATTERN.fullmatch(head, end) if end > 0 else None
    if after is None or (after[1] and not can_name_value(after[1])):
        raise bad
    try:
        pattern = parse_pattern(head[start:end], drawing_budget())
    except ExprError as refusal:
        raise bad from refusal
    index = after[1] and sys.intern(after[1])
    return EachTag(source, pattern, names_in(pattern), index)


# ---------- tree ----------


def build_tree(tokens: list[TemplateToken]) -> TemplateBody:
    """Nest a template's tokens.

    It goes through the tokens once and keeps the blocks open now in a list. Each node
    goes to the innermost one, a closing tag must fit that one, and an else tag starts
    its next branch.

    Args:
        tokens: The tokens.

    Returns:
        The tree.

    Raises:
        ExprError: If a block never closes, a closing or ``{:else}`` tag has nothing
            open, a branch follows ``{:else}``, or blocks are nested too deeply. A
            broken template is refused, not drawn wrong.

    """
    tree = TemplateBody()
    # The blocks open now, the innermost last, and where the next node goes.
    open_blocks: list[EachBlock | IfBlock] = []
    current = tree
    for token in tokens:
        innermost = open_blocks[-1] if open_blocks else None
        match token:
            case Markup() | Expression() | WrittenDefinition():
                current.add(token)
            case EachTag() | IfTag():
                block: EachBlock | IfBlock
                body = TemplateBody()
                if isinstance(token, EachTag):
                    block = EachBlock(token, body)
                else:
                    block = IfBlock([(token.source, body)])
                current.add(block)
                open_blocks.append(block)
                current = body
                # The template itself counts as one.
                if len(open_blocks) >= _MAX_BLOCKS:
                    raise ExprError("Blocks nested too deeply", RefusalCode.TOO_DEEP)
            case ElseTag(condition):
                if not isinstance(innermost, IfBlock):
                    raise _bad_template("Unexpected {:else}")
                last_condition, _ = innermost.branches[-1]
                if last_condition is None:
                    raise _bad_template("A branch after {:else}")
                current = TemplateBody()
                innermost.branches.append((condition, current))
            case EndTag(word):
                expected = EachBlock if word == "each" else IfBlock
                if not isinstance(innermost, expected):
                    raise _bad_template(f"Unexpected {{/{word}}}")
                open_blocks.pop()
                current = _innermost_body(open_blocks, tree)
    if open_blocks:
        name = "each" if isinstance(open_blocks[-1], EachBlock) else "if"
        raise _bad_template(f"Unclosed {{#{name}}}")
    return tree


def _innermost_body(
    open_blocks: list[EachBlock | IfBlock], tree: TemplateBody
) -> TemplateBody:
    """Find where the next node goes after a block has closed.

    Args:
        open_blocks: The blocks still open.
        tree: What stands outside any block.

    Returns:
        The body of the innermost block, or its last branch.

    """
    if not open_blocks:
        return tree
    block = open_blocks[-1]
    return block.body if isinstance(block, EachBlock) else block.branches[-1][1]
