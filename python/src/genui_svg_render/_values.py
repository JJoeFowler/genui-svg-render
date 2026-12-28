"""JavaScript's values in Python, and the ways JavaScript converts and compares them.

========================  =======================================================
JavaScript                Here
========================  =======================================================
``null``                  ``None``
``undefined``             ``UNDEFINED``
a boolean                 ``bool``
a number                  ``float``, never ``int``
a string                  ``str``, as UTF-16 units (see ``_text``)
an array                  ``JSArray``
an object                 ``JSObject``
``Math``                  ``JSNamespace``
a function                ``JSFunction``
========================  =======================================================

Arrays and objects never change once an expression can see them. The values are told
apart by their exact type, because Python counts ``True`` as the number 1.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterable, Mapping
from enum import Enum
from typing import Final

from genui_svg_render._errors import ExprError, RefusalCode, native_error
from genui_svg_render._numbers import number_to_text, text_to_number
from genui_svg_render._walk import Walk, run_walk


class Undefined(Enum):
    """The type of JavaScript's ``undefined``, which has one value.

    An enumeration of one, so that a type checker can tell it from every other value.

    Attributes:
        UNDEFINED: The value.

    """

    UNDEFINED = "undefined"

    def __repr__(self) -> str:
        """Write it as the name to import.

        Returns:
            That name.

        """
        return self.value.upper()

    def __bool__(self) -> bool:
        """Count as false, as in JavaScript.

        Returns:
            False, always.

        """
        return False


UNDEFINED: Final = Undefined.UNDEFINED

type Value = (
    Undefined
    | bool
    | float
    | str
    | JSArray
    | JSObject
    | JSNamespace
    | JSFunction
    | None
)

# The arguments of a call, and what a function does with them.
type NativeCode = Callable[[Value, list[Value]], Value]

# A property name that is a position, such as "0" or "12" but not "012".
_ARRAY_INDEX = re.compile(r"0|[1-9][0-9]{0,9}")
_LARGEST_INDEX = 2**32 - 2

# What a function held in an array or object counts for: as text it is its source, which
# is hundreds of characters.
_FUNCTION_SIZE = 32


class JSArray(list["Value"]):
    """A JavaScript array: a list that remembers its logical size.

    Attributes:
        known_size: What ``logical_size`` found, or None before it was asked.
        holds_function: Whether ``logical_size`` found a function in it or in an array
            inside it. Its text would then hold the source of that function.

    """

    __slots__ = ("holds_function", "known_size")

    def __init__(self, items: Iterable[Value] = ()) -> None:
        """Make an array.

        Args:
            items: Its items.

        """
        super().__init__(items)
        self.known_size: int | None = None
        self.holds_function = False


class JSObject(dict[str, "Value"]):
    """A plain JavaScript object: its own properties by name.

    Attributes:
        known_size: What ``logical_size`` found, or None before it was asked.

    """

    __slots__ = ("known_size",)

    def __init__(self, properties: Mapping[str, Value] | None = None) -> None:
        """Make an object.

        Args:
            properties: Its properties; none when left out.

        """
        super().__init__(properties or {})
        self.known_size: int | None = None

    def ordered_keys(self) -> list[str]:
        """List the property names in JavaScript's order.

        Returns:
            Those that are positions first, as numbers go up, then the rest as they were
            added.

        """
        positions = [key for key in self if is_array_index(key)]
        if not positions:
            return list(self)
        positions.sort(key=int)
        return positions + [key for key in self if not is_array_index(key)]

    def listed_items(self) -> list[tuple[str, Value]]:
        """List the properties in JavaScript's order.

        Returns:
            Each name with its value, ordered as in ``ordered_keys``.

        """
        return [(key, self[key]) for key in self.ordered_keys()]


class JSNamespace:
    """``Math``: an object whose properties can be read but are not listed.

    Attributes:
        name: Its name, which its text form holds.
        properties: Its constants and functions, by name.

    """

    __slots__ = ("name", "properties")

    def __init__(self, name: str, properties: dict[str, Value]) -> None:
        """Make a namespace.

        Args:
            name: Its name.
            properties: Its constants and functions, by name.

        """
        self.name = name
        self.properties = properties


class JSFunction:
    """A function: a built-in one, or an arrow function of the drawing.

    Attributes:
        run: What it does, given ``this`` and the arguments.
        properties: Its own properties, among them ``name`` and ``length``.
        is_built_in: Whether an expression can name it and so hand it to a method such
            as ``map``, which then has to pay for what it does.
        is_variadic: Whether it uses every argument it is given.

    """

    __slots__ = ("is_built_in", "is_variadic", "properties", "run")

    def __init__(
        self,
        run: NativeCode,
        *,
        name: str = "",
        length: int = 0,
        properties: dict[str, Value] | None = None,
        is_built_in: bool = False,
        is_variadic: bool = False,
    ) -> None:
        """Make a function.

        Args:
            run: What it does, given ``this`` and the arguments.
            name: Its name; an arrow function has none.
            length: How many parameters it says it has.
            properties: Properties of its own beyond those two.
            is_built_in: Whether an expression can name it.
            is_variadic: Whether it uses every argument it is given.

        """
        self.run = run
        self.is_built_in = is_built_in
        self.is_variadic = is_variadic
        self.properties: dict[str, Value] = {
            "length": float(length),
            "name": name,
            **(properties or {}),
        }


def is_array_index(name: str) -> bool:
    """Say whether a property name is a position in an array.

    Args:
        name: The name.

    Returns:
        Whether it is a whole number written the only way JavaScript writes it.

    """
    return _ARRAY_INDEX.fullmatch(name) is not None and int(name) <= _LARGEST_INDEX


# ---------- size ----------


def logical_size(value: Value) -> int:
    """Count how many values an array or object stands for.

    That is one for itself and the size of everything it holds, counted once for each
    place it appears, so ``[a, a, a]`` stands for three times ``a``. Charging this when
    an array is made keeps shared arrays inside each other from standing for far more
    than was paid for.

    Args:
        value: Any value.

    Returns:
        The size: a text's length, 1 for a value that holds nothing. It is remembered in
        each array and object, so a new array costs only its own items.

    Raises:
        ExprError: If an array or object holds itself, which only a caller's scope can.

    """
    kind = type(value)
    if kind is str:
        return len(value)  # type: ignore[arg-type]  # type() does not narrow it
    if not isinstance(value, JSArray | JSObject):
        return 1
    if value.known_size is not None:
        return value.known_size

    # Work from the inside out without recursion. A container is looked at twice: first
    # to find those inside it, then, when they are done, to add them up.
    opened: set[int] = set()
    waiting: list[JSArray | JSObject] = [value]
    while waiting:
        container = waiting[-1]
        items = container if isinstance(container, JSArray) else container.values()
        if container.known_size is None and id(container) not in opened:
            opened.add(id(container))
            inner = [
                item
                for item in items
                if isinstance(item, JSArray | JSObject) and item.known_size is None
            ]
            if inner:
                waiting.extend(inner)
                continue
        waiting.pop()
        if container.known_size is None:
            container.known_size = 1 + sum(map(_size_of_item, items))
            if isinstance(container, JSArray):
                container.holds_function = any(map(is_text_of_function, container))
    size = value.known_size
    if size is None:  # pragma: no cover - the loop always reaches the first container
        raise AssertionError
    return size


def _size_of_item(item: Value) -> int:
    """Give the size of something held in an array or object.

    Args:
        item: The item; an array or object must have been counted already.

    Returns:
        Its size, where a function counts for its source.

    Raises:
        ExprError: If it was not counted, because it is holding itself.

    """
    if isinstance(item, JSArray | JSObject):
        if item.known_size is None:
            raise ExprError("A value holds itself", RefusalCode.TOO_DEEP)
        return item.known_size
    if isinstance(item, str):
        # An empty text takes a place too.
        return max(1, len(item))
    return _FUNCTION_SIZE if isinstance(item, JSFunction) else 1


def is_text_of_function(value: Value) -> bool:
    """Say whether turning a value into text would write a function's source.

    Args:
        value: Any value. An array must have been through ``logical_size``, which looks
            for functions in it.

    Returns:
        Whether it is a function, or an array that holds one. An object is always
        ``[object Object]``, whatever it holds.

    """
    return isinstance(value, JSFunction) or (
        isinstance(value, JSArray) and value.holds_function
    )


# ---------- conversions ----------


def type_name(value: Value) -> str:
    """Name a value's type, as ``typeof`` does.

    Args:
        value: Any value.

    Returns:
        The name; ``object`` for null and arrays too.

    """
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if value is UNDEFINED:
        return "undefined"
    return "function" if isinstance(value, JSFunction) else "object"


def is_true(value: Value) -> bool:
    """Say whether a value counts as true in a condition.

    Args:
        value: Any value.

    Returns:
        False for false, null, undefined, 0, NaN and empty text. An empty array or
        object is true, unlike in Python.

    """
    if isinstance(value, float):
        return value != 0 and not math.isnan(value)
    if isinstance(value, JSArray | JSObject):
        return True
    return bool(value)


def to_text(value: Value) -> str:
    """Turn a value into text, as ``String(value)`` does.

    Args:
        value: Any value.

    Returns:
        The text: an array's items joined with commas, all the way down.

    Raises:
        ExprError: If it is an object with data named ``toString``, which JavaScript
            cannot convert, or a function, whose source means nothing in a drawing.

    """
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return number_to_text(value)
    if value is None:
        return "null"
    if value is UNDEFINED:
        return "undefined"
    if isinstance(value, JSArray):
        return join_items(value, ",")
    if isinstance(value, JSFunction):
        raise ExprError("A function has no text or number", RefusalCode.BAD_TYPE)
    if isinstance(value, JSNamespace):
        return f"[object {value.name}]"
    # JavaScript calls toString, then valueOf. A drawing's object can hold only data
    # under those names; the inherited toString is used unless one hides it, and the
    # inherited valueOf never gives text.
    if "toString" in value:
        raise native_error("Cannot convert object to primitive value")
    return "[object Object]"


def join_items(items: JSArray, separator: str) -> str:
    """Join an array's items as text, as ``items.join(separator)`` does.

    Args:
        items: The array.
        separator: What goes between its items. Arrays inside it always use a comma.

    Returns:
        The text; null and undefined are written as nothing.

    """
    return run_walk(_join_walk(items, separator))


def _join_walk(items: JSArray, separator: str) -> Walk[str, str]:
    """Join one array, asking for each array inside it (see ``_walk``).

    Args:
        items: The array.
        separator: What goes between its items.

    Returns:
        The text.

    """
    parts: list[str] = []
    for item in items:
        if isinstance(item, JSArray):
            parts.append((yield _join_walk(item, ",")))
        elif item is None or item is UNDEFINED:
            parts.append("")
        else:
            parts.append(to_text(item))
    return separator.join(parts)


def to_number(value: Value) -> float:
    """Turn a value into a number, as an arithmetic operator does.

    Args:
        value: Any value.

    Returns:
        The number: an array's or object's text read as one, so ``[]`` is 0 and ``[5]``
        is 5; NaN when there is none, as for a function or an array that holds one.

    Raises:
        ExprError: As ``to_text`` does.

    """
    if isinstance(value, float):
        return value
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if value is None:
        return 0.0
    if value is UNDEFINED or is_text_of_function(value):
        return math.nan
    return text_to_number(to_text(value))


def to_primitive(value: Value) -> Value:
    """Turn an array, object or function into text, and leave the rest alone.

    Args:
        value: Any value.

    Returns:
        A value that is none of those.

    Raises:
        ExprError: As ``to_text`` does.

    """
    if isinstance(value, JSArray | JSObject | JSNamespace | JSFunction):
        return to_text(value)
    return value


# ---------- comparisons ----------


def is_strictly_equal(a: Value, b: Value) -> bool:
    """Compare with ``===``.

    Args:
        a: Any value.
        b: Any value.

    Returns:
        Whether they have the same type and value; for arrays, objects and functions,
        whether they are the same one. NaN equals nothing.

    """
    if isinstance(a, float | str):
        return type(a) is type(b) and a == b
    return a is b


def is_loosely_equal(a: Value, b: Value) -> bool:
    """Compare with ``==``, which converts values of different types.

    Args:
        a: Any value.
        b: Any value.

    Returns:
        Whether they are equal by JavaScript's rules.

    Raises:
        ExprError: As ``to_text`` does.

    """
    if a is None or a is UNDEFINED or b is None or b is UNDEFINED:
        # The two equal each other and themselves, and nothing else.
        return (a is None or a is UNDEFINED) and (b is None or b is UNDEFINED)
    a_kind, b_kind = _comparison_kind(a), _comparison_kind(b)
    if a_kind == b_kind:
        return is_strictly_equal(a, b)
    a, b = to_primitive(a), to_primitive(b)
    if isinstance(a, str) and isinstance(b, str):
        return a == b
    return to_number(a) == to_number(b)


def _comparison_kind(value: Value) -> str:
    """Name a value's type as ``==`` sees it, where a function is an object too.

    Args:
        value: Any value.

    Returns:
        The name.

    """
    kind = type_name(value)
    return "object" if kind == "function" else kind


def is_less(a: Value, b: Value, *, or_equal: bool = False) -> bool:
    """Compare with ``<`` or ``<=``.

    Args:
        a: The left value.
        b: The right value.
        or_equal: Whether equal values count too.

    Returns:
        The answer: two texts compared unit by unit, anything else as numbers, and false
        when either is NaN.

    Raises:
        ExprError: As ``to_text`` does.

    """
    a, b = to_primitive(a), to_primitive(b)
    if isinstance(a, str) and isinstance(b, str):
        return a <= b if or_equal else a < b
    left, right = to_number(a), to_number(b)
    return left <= right if or_equal else left < right


def add(a: Value, b: Value) -> Value:
    """Apply ``+``, which joins text and adds numbers.

    Args:
        a: The left value.
        b: The right value.

    Returns:
        Text when either is text once an array, object or function has become some;
        otherwise the sum.

    Raises:
        ExprError: As ``to_text`` does.

    """
    a, b = to_primitive(a), to_primitive(b)
    if isinstance(a, str) or isinstance(b, str):
        return to_text(a) + to_text(b)
    return to_number(a) + to_number(b)
