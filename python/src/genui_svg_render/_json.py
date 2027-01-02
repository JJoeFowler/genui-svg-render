"""``JSON.stringify`` for one drawing, charging what it writes before writing it."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from genui_svg_render._budget import (
    EVERYTHING,
    Budget,
    charge_places,
    spend,
    while_walking,
)
from genui_svg_render._containers import (
    JSSet,
    ListIterator,
)
from genui_svg_render._errors import ExprError, RefusalCode, native_error
from genui_svg_render._numbers import number_to_text
from genui_svg_render._prices import NUMBER_TEXT_COST
from genui_svg_render._properties import BLOCKED_NAMES
from genui_svg_render._values import (
    UNDEFINED,
    EmptyPlaces,
    JSArray,
    JSFunction,
    JSNamespace,
    JSObject,
    Value,
    refused_places,
)
from genui_svg_render._walk import Walk, run_walk

# The most spaces or characters it indents by, whatever it is asked for.
_MAX_INDENT = 10

# How deep JSON may be nested when a function replaces its values. One that wraps every
# value would go on in the TypeScript package until the call stack is full.
_MAX_DEPTH = 500

# What JSON writes as an escape: quotes, backslashes, control characters, and half of a
# surrogate pair on its own.
_ESCAPED = re.compile(
    '["\\\\\\x00-\\x1f]'
    "|[\ud800-\udbff](?![\udc00-\udfff])"
    "|(?<![\ud800-\udbff])[\udc00-\udfff]"
)
_SHORT_ESCAPES = {
    '"': '\\"',
    "\\": "\\\\",
    "\b": "\\b",
    "\f": "\\f",
    "\n": "\\n",
    "\r": "\\r",
    "\t": "\\t",
}

# The most characters one constant of Math takes with its name, a colon and a comma.
_MATH_ITEM_LENGTH = 32

# The most characters the size of a set takes with its name: "size":10000000,
_SET_SIZE_LENGTH = 16


def stringify(budget: Budget, value: Value, replacer: Value, space: Value) -> Value:
    """Write a value as JSON, exactly as ``JSON.stringify(value, replacer, space)``.

    Four things can make the text far longer than the value, or far slower to write: a
    replacer that returns the same long text for every item, a long key on an object
    that appears many times, indentation, which grows with the depth, and a long list of
    keys, each looked up in every object. So each piece is charged just before it is
    written. Each call costs ``NUMBER_TEXT_COST`` steps as well, since a method can call
    it for every item of a list.

    Args:
        budget: The drawing's budget.
        value: The value.
        replacer: A function that gives each value to write, a list of the keys to
            write, or anything else for neither.
        space: What to indent by: a count of spaces, or a text.

    Returns:
        The JSON text; undefined for undefined and for a function.

    Raises:
        ExprError: If the budget runs out, a value holds itself or is nested too deeply,
            or the list of keys has one that an expression may never read.

    """
    spend(budget, steps=NUMBER_TEXT_COST)
    if isinstance(space, float):
        # NaN counts as 0.
        width = 0 if math.isnan(space) else min(_MAX_INDENT, max(0.0, space))
        # Node.js and Chrome start new lines even for a width such as 0.5, whose whole
        # part is 0. The standard keeps those on one line.
        indent = " " * int(width) if width > 0 else None
    else:
        indent = (space[:_MAX_INDENT] or None) if isinstance(space, str) else None

    if isinstance(replacer, JSArray):
        names = _listed_names(replacer)
        for name in names:
            if name in BLOCKED_NAMES:
                raise ExprError(f"Blocked property {name}", RefusalCode.BLOCKED)
        # Leaving keys out only makes the text shorter than the one charged first.
        _Writer(indent, budget=budget, listed_keys=len(replacer)).text(value)
        text = _Writer(indent, keys=names).text(value)
    elif isinstance(replacer, JSFunction):
        with while_walking(budget, EVERYTHING):
            text = _Writer(indent, budget=budget, replacer=replacer).text(value)
    else:
        text = _Writer(indent, budget=budget).text(value)
    return UNDEFINED if text is None else text


def _listed_names(replacer: JSArray) -> list[str]:
    """Read a list of keys.

    Args:
        replacer: The list.

    Returns:
        Its texts, and its numbers as text, each once.

    """
    names = [
        number_to_text(item) if isinstance(item, float) else item
        for item in replacer
        if isinstance(item, float | str)
    ]
    return list(dict.fromkeys(names))


@dataclass(frozen=True)
class _Writer:
    """Writes one value and everything in it.

    Attributes:
        indent: What each level is indented by, which may be no text at all, or None to
            put everything on one line.
        budget: The budget to charge, or None when the text was paid for already.
        replacer: The drawing's function that gives each value to write, if any.
        keys: The only keys to write, or None for all.
        listed_keys: How many keys a list of keys holds, to charge for looking each of
            them up in every object.

    """

    indent: str | None
    budget: Budget | None = None
    replacer: JSFunction | None = None
    keys: list[str] | None = None
    listed_keys: int = 0
    _open: set[int] = field(default_factory=set)

    def text(self, value: Value) -> str | None:
        """Write a value.

        Args:
            value: The value.

        Returns:
            The text, or None when JSON has no way to write the value.

        Raises:
            ExprError: If the budget runs out, or a value holds itself or is nested too
                deeply.

        """
        return run_walk(self._write("", value, depth=0, key_length=0))

    def _write(
        self, key: str, value: Value, *, depth: int, key_length: int
    ) -> Walk[str | None, str | None]:
        """Write one value, asking for each value inside it (see ``_walk``).

        The replacer comes first, as in JavaScript, and what it gives is written in
        place of the value. It gets a set, an iterator or empty places as they are, so
        that it can write their items or their number. Only what is written in the end
        counts: nothing of a set or an iterator but the size of a set that a list of
        keys names, and empty places are refused. It can
        wrap every value in another one without end, so with
        a replacer there is a limit on the depth. Without one, only the value's own
        depth counts, and that has an end. Each value is charged before its text is
        made. A value inside itself is refused, as in JavaScript.

        Args:
            key: The key or position the value is held under, for the replacer.
            value: The value.
            depth: How many arrays and objects it is inside.
            key_length: How many characters its key takes; none in an array.

        Returns:
            The text, or None when JSON has no way to write the value.

        Raises:
            ExprError: If the budget runs out, a value holds itself or is nested too
                deeply, or empty places would be written.

        """
        if self.replacer is not None:
            value = self.replacer.run(UNDEFINED, [key, value])
        if isinstance(value, EmptyPlaces):
            raise refused_places()
        if self.replacer is not None and depth > _MAX_DEPTH:
            raise ExprError("JSON nested too deeply", RefusalCode.TOO_DEEP)
        if self.budget is not None:
            self._charge(value, depth, key_length, self.budget)
        if isinstance(value, JSSet | ListIterator):
            # JSON shows nothing of these, except a set's size when a list names it.
            shown = JSObject()
            if isinstance(value, JSSet) and self.keys is not None:
                shown["size"] = float(len(value.items))
            value = shown

        if not isinstance(value, JSArray | JSObject | JSNamespace):
            return _scalar(value)
        if id(value) in self._open:
            raise native_error("Converting circular structure to JSON")
        self._open.add(id(value))
        pieces: list[str] = []
        if isinstance(value, JSArray):
            for index, item in enumerate(value):
                text = yield self._write(
                    str(index), item, depth=depth + 1, key_length=0
                )
                pieces.append("null" if text is None else text)
        else:
            colon = ":" if self.indent is None else ": "
            for name, item in self._properties(value):
                text = yield self._write(
                    name, item, depth=depth + 1, key_length=len(name)
                )
                if text is not None:
                    pieces.append(_quoted(name) + colon + text)
        self._open.remove(id(value))

        opening, closing = "[]" if isinstance(value, JSArray) else "{}"
        if not pieces or self.indent is None:
            return opening + ",".join(pieces) + closing
        # V8 ends the indent at a null character, which only an odd drawing has in one.
        shown_indent = self.indent.partition("\0")[0]
        margin = "\n" + shown_indent * depth
        inner_margin = margin + shown_indent
        lines = f",{inner_margin}".join(pieces)
        return f"{opening}{inner_margin}{lines}{margin}{closing}"

    def _charge(
        self, value: Value, depth: int, key_length: int, budget: Budget
    ) -> None:
        """Charge for a value before it is written.

        JSON repeats what is inside a value, its key and the space before it, so all of
        it is counted before the text is made.

        Args:
            value: The value, as the replacer gave it.
            depth: How many arrays and objects it is inside.
            key_length: How many characters its key takes.
            budget: The budget.

        Raises:
            ExprError: If the budget runs out.

        """
        text_length = len(value) if isinstance(value, str) else 0
        # An array or object is indented twice: where it opens and where it closes.
        indent_length = 2 * len(self.indent or "") * depth
        spend(budget, key_length + text_length + indent_length)
        if isinstance(value, JSArray | JSObject | JSNamespace | JSSet | ListIterator):
            charge_places(budget, self.listed_keys)
        if isinstance(value, JSNamespace) and value.name == "Math" and self.listed_keys:
            # Its constants are written only when they are listed.
            spend(budget, _MATH_ITEM_LENGTH * self.listed_keys)
        if isinstance(value, JSSet) and self.listed_keys:
            # So is its size, on a line of its own when there is an indent.
            line_indent = len(self.indent or "") * (depth + 1)
            spend(budget, _SET_SIZE_LENGTH + line_indent)

    def _properties(self, value: JSObject | JSNamespace) -> list[tuple[str, Value]]:
        """List the properties of an object that are to be written.

        Args:
            value: The object.

        Returns:
            Their names and values, in order.

        """
        properties = value if isinstance(value, JSObject) else value.properties
        if self.keys is None:
            # The properties of Math are there to be read but not listed.
            return value.listed_items() if isinstance(value, JSObject) else []
        return [(name, properties[name]) for name in self.keys if name in properties]


def _scalar(value: Value) -> str | None:
    """Write a value that holds no others.

    Args:
        value: The value.

    Returns:
        The text, or None for undefined and for a function.

    """
    if isinstance(value, str):
        return _quoted(value)
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return number_to_text(value) if math.isfinite(value) else "null"
    return None


def _quoted(text: str) -> str:
    """Write text as a JSON string.

    Args:
        text: The text, as UTF-16 units.

    Returns:
        The text in quotes, with what JSON cannot hold as it is escaped.

    """
    return f'"{_ESCAPED.sub(_escape, text)}"'


def _escape(match: re.Match[str]) -> str:
    """Write one character as an escape.

    Args:
        match: The match of ``_ESCAPED``.

    Returns:
        The escape: the short one when there is one.

    """
    character = match.group()
    return _SHORT_ESCAPES.get(character) or f"\\u{ord(character):04x}"
