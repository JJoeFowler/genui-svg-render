"""Runs a template's tree into plain markup."""

import re

from genui_svg_render._budget import Budget, charge_names, spend
from genui_svg_render._builtins import array_from
from genui_svg_render._errors import ExprError, RefusalCode
from genui_svg_render._evaluator import evaluate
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
    JSNamespace,
    JSObject,
    Value,
    is_true,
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
    }
)

_TEXT_ESCAPES = {ord("&"): "&amp;", ord("<"): "&lt;", ord(">"): "&gt;"}
ATTRIBUTE_ESCAPES = {**_TEXT_ESCAPES, ord('"'): "&quot;"}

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


def render_template(source: str, budget: Budget) -> str:
    """Run a template's blocks and expressions.

    Args:
        source: The template, as UTF-16 units.
        budget: The drawing's budget, which every expression and loop round spends.

    Returns:
        Markup that holds only literal values. An attribute whose value came out empty
        is gone, with the space before it.

    Raises:
        ExprError: If the template is broken, an expression in it is refused, or the
            drawing is too large or needs too much work.

    """
    writer = _Writer(budget)
    _render(build_tree(tokenize_template(source)), {}, budget, writer)
    return writer.written()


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

        Args:
            text: The markup.

        Raises:
            ExprError: If the drawing would become too large.

        """
        self._length += len(text)
        if self._length > MAX_MARKUP:
            raise ExprError("The drawing is too large", RefusalCode.TOO_LARGE)
        self._pieces.append(text)

    def add_value(self, value: Value, escapes: _Escapes, separator: str = "") -> None:
        """Add a value as JSX shows it.

        Args:
            value: The value. An array shows its items one after another; null,
                undefined, false and functions show nothing.
            escapes: What to put for characters that are not safe there.
            separator: What goes between the items of an array: a space in an
                attribute's value, as for a list of classes.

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

        """
        spend(self._budget)
        if isinstance(value, str):
            self.add(value.translate(escapes))
        elif value is True:
            self.add("true")
        elif isinstance(value, float):
            self.add(number_to_text(value))
        elif isinstance(value, JSObject | JSNamespace):
            raise ExprError("An object cannot be shown as text", RefusalCode.BAD_TYPE)

    def written(self) -> str:
        """Give everything added so far."""
        return "".join(self._pieces)


def _render(
    nodes: list[TemplateNode],
    scope: dict[str, Value],
    budget: Budget,
    writer: _Writer,
) -> None:
    """Run part of a tree.

    It calls itself for a block's body, and blocks nest 64 deep at most.

    Args:
        nodes: The nodes.
        scope: The names its expressions can see: those of the ``{#each}`` blocks around
            it.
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
                        _render(body, scope, budget, writer)
                        break


def _render_each(
    block: EachBlock, scope: dict[str, Value], budget: Budget, writer: _Writer
) -> None:
    """Run an ``{#each}``: its body once for each item of its list.

    Args:
        block: The block.
        scope: The names around it.
        budget: The drawing's budget.
        writer: Where the markup goes.

    Raises:
        ExprError: If what it goes through is not a list.

    """
    tag = block.tag
    values = evaluate(tag.source, scope, budget)
    if values is None or values is UNDEFINED:
        return  # nothing to show, as in Svelte
    # An object with a length counts as a list: {#each {length: 5} as _, i}.
    if not isinstance(values, JSArray):
        is_list_like = isinstance(values, str) or (
            isinstance(values, JSObject) and isinstance(values.get("length"), float)
        )
        if not is_list_like:
            raise ExprError("{#each} needs a list", RefusalCode.BAD_TEMPLATE)
        values = array_from(budget, values)
    names = len(scope) + 2
    for index, item in enumerate(values):
        spend(budget)
        charge_names(budget, names)
        inner = {**scope, tag.item: item}
        if tag.index is not None:
            inner[tag.index] = float(index)
        _render(block.body, inner, budget, writer)


def _show(node: Expression, value: Value, budget: Budget, writer: _Writer) -> None:
    """Write an expression's value where the expression stands.

    Args:
        node: The expression: in text, inside a quoted value, or a whole attribute's
            value. Such an attribute gets its quotes here, or is left out with its name
            when the value is empty.
        value: Its value.
        budget: The drawing's budget.
        writer: Where the markup goes.

    """
    if node.attribute is None:
        escapes = ATTRIBUTE_ESCAPES if node.is_quoted else _TEXT_ESCAPES
        writer.add_value(value, escapes)
        return
    if value is None or value is UNDEFINED or value is False:
        return
    writer.add(f'{node.attribute.text}"')
    if node.attribute.name == "style" and isinstance(value, JSObject | JSNamespace):
        style = _style(value, budget) if isinstance(value, JSObject) else ""
        writer.add(style.translate(ATTRIBUTE_ESCAPES))
    else:
        writer.add_value(value, ATTRIBUTE_ESCAPES, separator=" ")
    writer.add('"')


def _style(style: JSObject, budget: Budget) -> str:
    """Write a ``style`` object as CSS, as React does.

    Args:
        style: The object: each property's name, as in JSX, with its value.
        budget: The drawing's budget.

    Returns:
        The declarations. A number other than 0 gets ``px`` unless its property has no
        unit.

    """
    declarations: list[str] = []
    for name, value in style.listed_items():
        spend(budget)
        name_in_css = kebab_case(name)
        if isinstance(value, float) and value != 0 and name_in_css not in _UNITLESS:
            text = f"{number_to_text(value)}px"
        else:
            writer = _Writer(budget)
            writer.add_value(value, {})
            text = writer.written()
        declarations.append(f"{name_in_css}:{text}")
    return ";".join(declarations)
