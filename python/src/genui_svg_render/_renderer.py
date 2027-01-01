"""Runs a template's tree into plain markup."""

import re
from collections.abc import Callable, Iterable

from genui_svg_render._budget import (
    Budget,
    charge_names,
    charge_places,
    charge_scan,
    spend,
)
from genui_svg_render._builtins import array_from
from genui_svg_render._containers import (
    Definition,
    EmptyPlaces,
    JSSet,
    ListIterator,
    Scope,
    share,
)
from genui_svg_render._definitions import LazyDefinition, WrittenDefinition
from genui_svg_render._errors import ExprError, RefusalCode
from genui_svg_render._evaluator import bind_item, evaluate, use_definitions
from genui_svg_render._numbers import number_to_text
from genui_svg_render._template import (
    MAX_MARKUP,
    EachBlock,
    Expression,
    IfBlock,
    Markup,
    TemplateNode,
    build_tree,
    tokenize_template,
)
from genui_svg_render._values import (
    UNDEFINED,
    JSArray,
    JSFunction,
    JSNamespace,
    JSObject,
    Value,
    is_true,
    logical_size,
)
from genui_svg_render._walk import Walk, run_walk

_CAPITAL = re.compile("[A-Z]")

# CSS properties whose plain numbers have no unit, as React leaves them; others get px.
_UNITLESS = frozenset(
    {
        "opacity",
        "fill-opacity",
        "stroke-opacity",
        "stop-opacity",
        "flood-opacity",
        "font-weight",
        "line-height",
        "z-index",
        "flex",
        "flex-grow",
        "flex-shrink",
        "order",
        "stroke-width",
        "stroke-miterlimit",
        "stroke-dashoffset",
        "stroke-dasharray",
        "animation-iteration-count",
        "aspect-ratio",
        "border-image-outset",
        "border-image-slice",
        "border-image-width",
        "column-count",
        "columns",
        "grid-area",
        "grid-column",
        "grid-column-end",
        "grid-column-start",
        "grid-row",
        "grid-row-end",
        "grid-row-start",
        "line-clamp",
        "orphans",
        "scale",
        "tab-size",
        "widows",
        "zoom",
    }
)

# What a browser puts before the name of a property that is only its own.
_BROWSER_PREFIX = re.compile("-(?:webkit|moz|ms|o)-")

# The attributes whose list needs commas, since a font's name can hold spaces.
_FONT_ATTRIBUTES = frozenset({"fontFamily", "font-family"})

_TEXT_ESCAPES = {ord("&"): "&amp;", ord("<"): "&lt;", ord(">"): "&gt;"}
ATTRIBUTE_ESCAPES = {**_TEXT_ESCAPES, ord('"'): "&quot;"}
# For an expression inside a quoted value, by the quotes around it.
_ESCAPES_IN_QUOTES = {
    None: _TEXT_ESCAPES,
    '"': ATTRIBUTE_ESCAPES,
    "'": {**ATTRIBUTE_ESCAPES, ord("'"): "&apos;"},
}

# What to put for each character that is not safe where a value goes.
type _Escapes = dict[int, str]


def kebab_case(name: str) -> str:
    """Write ``strokeWidth`` as ``stroke-width``.

    Args:
        name: A name.

    Returns:
        The name with a dash and the small letter for each capital from A to Z.

    """
    return _CAPITAL.sub(lambda match: f"-{match.group().lower()}", name)


def read_template(source: str) -> list[TemplateNode]:
    """Read a template, for ``run_template``.

    Args:
        source: The template, as UTF-16 units.

    Returns:
        Its tree.

    Raises:
        ExprError: If the template is broken or too large.

    """
    return build_tree(tokenize_template(source))


def run_template(
    nodes: list[TemplateNode],
    budget: Budget,
    scope: Scope,
    outside: Callable[[str], Definition | None] = lambda _name: None,
) -> str:
    """Run a template's blocks and expressions.

    The definitions around the drawing see each other and not the drawing's own, which
    are written inside it (``LazyDefinition``).

    Args:
        nodes: Its tree.
        budget: The drawing's budget, which every expression and loop round spends.
        scope: The names it can see.
        outside: Finds the definitions around the drawing. Its own come first.

    Returns:
        Markup that holds only literal values. An attribute whose value came out empty
        is gone, with the space before it.

    Raises:
        ExprError: If an expression in it is refused, or the drawing becomes too large
            or needs too much work.

    """
    # These are looked up and not put into the scope, which each function call copies:
    # an answer can have a hundred of them.
    own: dict[str, Definition] = {}

    def find(name: str) -> Definition | None:
        """Find what a name of the drawing stands for.

        Args:
            name: The name.

        Returns:
            The drawing's own definition, or else one around it, or None.

        """
        return own.get(name) or outside(name)

    # An answer can run the same drawing thousands of times, so its nodes and
    # definitions are charged as those of a block are.
    charge_places(budget, len(nodes))
    definitions = _definitions_in(nodes)
    charge_names(budget, _set_up_count(definitions))
    names = [name for written in definitions for name in written.names]
    scope = without_names(names, scope, budget)
    for written in definitions:
        definition = LazyDefinition(written, scope, budget, find)
        own.update(dict.fromkeys(written.names, definition))
    use_definitions(budget, find)
    writer = _Writer(budget)
    _render(nodes, scope, budget, writer)
    return writer.written()


def without_names(names: Iterable[str], scope: Scope, budget: Budget) -> Scope:
    """Leave out of a scope the names that definitions inside it give again.

    Those are looked up last, and would be hidden by the names from further out.

    Args:
        names: The names the definitions give.
        scope: The names from further out.
        budget: The drawing's budget, charged for a copy.

    Returns:
        A new scope, or the same one when no name is in both.

    """
    hidden = {name for name in names if name in scope}
    if not hidden:
        return scope
    charge_names(budget, len(scope))
    return {name: value for name, value in scope.items() if name not in hidden}


def list_items(values: Value, budget: Budget) -> list[Value]:
    """Give the items an ``{#each}`` repeats its body for.

    A list, a text, a set, an iterator and empty places count as one, and so does an
    object with a number as its ``length``. The copy means that the loop goes through
    what the list held when it started.

    Args:
        values: The value of its list.
        budget: The drawing's budget, charged for each item before the list is copied:
            loops inside each other keep one copy each.

    Returns:
        The items in a list of their own; none for null or undefined, as in Svelte.

    Raises:
        ExprError: If it is no list.

    """
    if values is None or values is UNDEFINED:
        return []
    # An object with a length counts as a list: {#each {length: 5} as _, i}. Empty
    # places have one.
    is_list_like = isinstance(
        values, JSArray | str | JSSet | ListIterator | EmptyPlaces
    ) or (isinstance(values, JSObject) and isinstance(values.get("length"), float))
    if not is_list_like:
        raise ExprError("{#each} needs a list", RefusalCode.BAD_TEMPLATE)
    return array_from(budget, values)


def define_in(
    definitions: list[WrittenDefinition], scope: Scope, budget: Budget
) -> Scope:
    """Give a block's scope the names its definitions give.

    Setting up a definition is charged like copying a name, whether it gives a name or
    not: a line that can't be read gives none, and a loop could hold thousands of those.

    Args:
        definitions: The definitions in the block, in order. When two give the same
            name, the last one counts.
        scope: The names around it.
        budget: The drawing's budget, charged for the names copied and the definitions.

    Returns:
        A new scope, or the same one when nothing is defined.

    Raises:
        ExprError: If the budget runs out.

    """
    if not definitions:
        return scope
    charge_names(budget, len(scope) + _set_up_count(definitions))
    inner = dict(scope)
    for written in definitions:
        definition = LazyDefinition(written, inner, budget)
        inner.update(dict.fromkeys(written.names, definition))
    return inner


def _set_up_count(definitions: list[WrittenDefinition]) -> int:
    """Say what setting up some definitions counts for, in names.

    Args:
        definitions: The definitions.

    Returns:
        One for each and one for each name it gives.

    """
    return len(definitions) + sum(len(written.names) for written in definitions)


def _definitions_in(nodes: list[TemplateNode]) -> list[WrittenDefinition]:
    """List the definitions among some nodes, without those in blocks inside.

    Args:
        nodes: The nodes.

    Returns:
        The definitions, in order.

    """
    return [node for node in nodes if isinstance(node, WrittenDefinition)]


def _too_large(budget: Budget) -> ExprError:
    """Make the refusal of a drawing that writes more than ``MAX_MARKUP``.

    It is charged like a drawing that was finished with that much. Writing it took as
    long, and a loop around a drawing can do it thousands of times: a text of ``<``
    alone is four times as long once it is escaped.

    Args:
        budget: The drawing's budget.

    Returns:
        The refusal.

    Raises:
        ExprError: If the budget has less left.

    """
    spend(budget, MAX_MARKUP)
    return ExprError("The drawing is too large", RefusalCode.TOO_LARGE)


class _Writer:
    """The markup a drawing builds, piece by piece.

    Each piece is checked against the largest size before it is added. Every value shown
    is a step of the budget, so an array shown many times costs each time.
    """

    def __init__(self, budget: Budget) -> None:
        """Start with nothing written.

        Args:
            budget: The drawing's budget.

        """
        self._budget = budget
        self._pieces: list[str] = []
        self._length = 0

    def add(self, text: str) -> None:
        """Add some markup.

        An empty text is not kept: a loop can show millions of them, which take memory
        and never reach the largest size.

        Args:
            text: The markup.

        Raises:
            ExprError: If the drawing would become too large.

        """
        self._length += len(text)
        if self._length > MAX_MARKUP:
            raise _too_large(self._budget)
        if text:
            self._pieces.append(text)

    def add_value(self, value: Value, escapes: _Escapes, separator: str = "") -> None:
        """Add a value as JSX shows it.

        An array is measured before its first item is shown, and a long text is charged
        before it is escaped. Both can come from a loop around the drawing, where
        thousands of drawings show the same value, and a drawing that is then refused
        would otherwise have paid for nothing.

        Args:
            value: The value. An array shows its items one after another; null,
                undefined, false and functions show nothing.
            escapes: What to put for characters that are not safe there.
            separator: What goes between the items of an array: nothing in text, and in
                an attribute's value a space, as for a list of classes, or a comma.

        Raises:
            ExprError: If it holds an object, which has no text in a drawing, or the
                drawing becomes too large or needs too much work.

        """
        if isinstance(value, JSArray):
            run_walk(self._add_items(value, escapes, separator))
        else:
            self._add_single(value, escapes)

    def _add_items(
        self, items: JSArray, escapes: _Escapes, separator: str
    ) -> Walk[None, None]:
        """Add an array's items, asking for each array among them (see ``_walk``).

        Args:
            items: The array.
            escapes: As in ``add_value``.
            separator: As in ``add_value``.

        """
        spend(self._budget)
        # Measuring it refuses an array that holds itself. Its size is not charged, so
        # the walk is.
        logical_size(items, self._budget, is_walk_paid=False)
        for index, item in enumerate(items):
            if index and separator:
                self.add(separator)
            if isinstance(item, JSArray):
                yield self._add_items(item, escapes, separator)
            else:
                self._add_single(item, escapes)

    def _add_single(self, value: Value, escapes: _Escapes) -> None:
        """Add a value that is not an array.

        Args:
            value: The value.
            escapes: As in ``add_value``.

        Raises:
            ExprError: As ``add_value`` does.

        """
        spend(self._budget)
        if isinstance(value, str):
            charge_scan(self._budget, len(value))
            self.add(value.translate(escapes))
        elif value is True:
            self.add("true")
        elif isinstance(value, float):
            self.add(number_to_text(value))
        elif isinstance(value, JSObject | JSNamespace):
            raise ExprError("An object cannot be shown as text", RefusalCode.BAD_TYPE)

    def written(self) -> str:
        """Give everything added so far.

        Returns:
            The markup, in the order it was added.

        """
        return "".join(self._pieces)


def _run_body(
    nodes: list[TemplateNode], scope: Scope, budget: Budget, writer: _Writer
) -> None:
    """Run the body of a block: its definitions are set up, and then its nodes run.

    Its nodes are charged each time, all at once. Text and definitions cost no step when
    they are passed, and a loop could go past any number of them.

    Args:
        nodes: What the block holds.
        scope: The names around it.
        budget: The drawing's budget.
        writer: Where the markup goes.

    """
    charge_places(budget, len(nodes))
    inner = define_in(_definitions_in(nodes), scope, budget)
    _render(nodes, inner, budget, writer)


def _render(
    nodes: list[TemplateNode],
    scope: Scope,
    budget: Budget,
    writer: _Writer,
) -> None:
    """Run part of a tree.

    It calls itself for a block's body, and blocks nest 64 deep at most.

    Args:
        nodes: The nodes.
        scope: The names its expressions can see. A definition's are there wherever in
            the block it stands.
        budget: The drawing's budget.
        writer: Where the markup goes.

    """
    for node in nodes:
        match node:
            case Markup(text):
                writer.add(text)
            case Expression():
                value = evaluate(node.source, scope, budget)
                _show(node, value, budget, writer)
            case EachBlock():
                _render_each(node, scope, budget, writer)
            case IfBlock(branches):
                for condition, body in branches:
                    if condition is None or is_true(evaluate(condition, scope, budget)):
                        _run_body(body, scope, budget, writer)
                        break


def _render_each(
    block: EachBlock, scope: Scope, budget: Budget, writer: _Writer
) -> None:
    """Run an ``{#each}``: its body once for each item of its list.

    Each round gets a copy of the names around it, with the item and its position added,
    and the definitions of the body worked out anew. The item is shared by everything in
    the body, so none of it may change the item: the next part of the picture would see
    the change.

    Args:
        block: The block.
        scope: The names around it.
        budget: The drawing's budget.
        writer: Where the markup goes.

    Raises:
        ExprError: If what it goes through is not a list.

    """
    tag = block.tag
    values = list_items(evaluate(tag.source, scope, budget), budget)
    # Each round copies the names around it, and its own, into its scope.
    names = len(scope) + len(tag.names) + 1
    for index, item in enumerate(values):
        spend(budget)
        charge_names(budget, names)
        inner = dict(scope)
        # Every part of the body sees the item, and none may change it for the next.
        share(item)
        bind_item(tag.item, item, inner, budget)
        for name in tag.names:
            share(inner[name])
        if tag.index is not None:
            inner[tag.index] = float(index)
        _run_body(block.body, inner, budget, writer)


def _show(node: Expression, value: Value, budget: Budget, writer: _Writer) -> None:
    """Write an expression's value where the expression stands.

    In text and inside quotes the value is only made safe for its place. A whole
    attribute was held back until now, with its name, because only the value says
    whether it is written at all. A ``style`` object becomes CSS, and a list of fonts is
    joined with commas, any other list with spaces.

    Args:
        node: The expression: in text, inside a quoted value, or a whole attribute's
            value. Such an attribute gets its quotes here, or is left out with its name
            when the value is null, undefined, false or a function.
        value: Its value.
        budget: The drawing's budget.
        writer: Where the markup goes.

    """
    if node.attribute is None:
        writer.add_value(value, _ESCAPES_IN_QUOTES[node.quote])
        return
    if value is None or value is UNDEFINED or value is False:
        return
    if isinstance(value, JSFunction):
        return
    writer.add(f'{node.attribute.text}"')
    if node.attribute.name == "style" and isinstance(value, JSObject | JSNamespace):
        style = _style(value, budget) if isinstance(value, JSObject) else ""
        writer.add(style.translate(ATTRIBUTE_ESCAPES))
    else:
        separator = "," if node.attribute.name in _FONT_ATTRIBUTES else " "
        writer.add_value(value, ATTRIBUTE_ESCAPES, separator)
    writer.add('"')


def _style(style: JSObject, budget: Budget) -> str:
    """Write a ``style`` object as CSS, as React does.

    Each name becomes CSS's, with a dash for every capital, and a browser's prefix gets
    its first dash.

    The object's own list of properties is charged before it is made, and the text has
    the limit of the whole markup while it grows. The same object can be the style of
    thousands of drawings, and one long text the value of each of its properties.

    Args:
        style: The object: each property's name, as in JSX, with its value.
        budget: The drawing's budget.

    Returns:
        The declarations. A number other than 0 gets ``px`` unless its property has no
        unit. A custom property, such as ``--myScale``, keeps its capitals and has none.
        An array's items are joined with commas. A property whose value means "not set"
        is left out: null, undefined, true, false, a function, or an empty text.

    Raises:
        ExprError: If the text becomes larger than a whole drawing may be, and as
            ``add_value`` does.

    """
    charge_places(budget, len(style))
    declarations: list[str] = []
    length = 0
    for name, value in style.listed_items():
        # Its name is read letter by letter, also when the value is not set and nothing
        # is written.
        spend(budget, len(name))
        is_custom = name.startswith("--")
        name_in_css = name if is_custom else kebab_case(name)
        # The one browser prefix that JSX writes without a capital lacks its first dash.
        if name_in_css.startswith("ms-"):
            name_in_css = f"-{name_in_css}"
        plain_name = _BROWSER_PREFIX.sub("", name_in_css, count=1)
        has_unit = not is_custom and plain_name not in _UNITLESS
        if isinstance(value, float) and value != 0 and has_unit:
            text = f"{number_to_text(value)}px"
        else:
            writer = _Writer(budget)
            writer.add_value(None if value is True else value, {}, ",")
            text = writer.written()
        if not text:
            continue
        declaration = f"{name_in_css}:{text}"
        length += len(declaration)
        if length > MAX_MARKUP:
            raise _too_large(budget)
        declarations.append(declaration)
    return ";".join(declarations)
