"""JavaScript's values in Python, and the ways JavaScript converts and compares them.

========================  =======================================================
JavaScript                Here
========================  =======================================================
``null``                  ``None``
``undefined``             ``UNDEFINED``
a boolean                 ``bool``
a number                  ``float``, never ``int``
a string                  ``str``, as UTF-16 units (see ``_text``)
an array                  ``JSArray``, and ``EmptyPlaces`` for ``Array(5)``
an object                 ``JSObject``
``Math``                  ``JSNamespace``, as are a set and an iterator
a function                ``JSFunction``
========================  =======================================================

Only the code that made an array or object can change it (see ``_containers``). The
values are told apart by their exact type, because Python counts ``True`` as the
number 1.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterable, Mapping
from enum import Enum
from typing import ClassVar, Final

from genui_svg_render._budget import PAST_ANY_BUDGET, Budget, charge_places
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

# The same for a function that charges for what it makes, which it needs the budget for.
# What gives the steps a call costs besides one, from its arguments.
type Price = Callable[[list[Value]], int]

type ChargedCode = Callable[[Value, list[Value], Budget], Value]

# A property name that is a position, such as "0" or "12" but not "012".
_ARRAY_INDEX = re.compile(r"0|[1-9][0-9]{0,9}")
_LARGEST_INDEX = 2**32 - 2

# What a function held in an array or object counts for: as text it is its source, which
# is hundreds of characters.
_FUNCTION_SIZE = 32


class JSArray(list["Value"]):
    """A JavaScript array: a list that remembers its logical size.

    Attributes:
        is_shared: Whether other code can see it by now, so that it must not change.
        stamp: That of the budget when ``known_size`` was worked out.
        known_size: What ``logical_size`` found.
        holds_function: Whether ``logical_size`` found a function in it or in an array
            inside it. Its text would then hold the source of that function.
        filled: For ``EmptyPlaces`` which places were filled; None for any other array.

    """

    __slots__ = ("filled", "holds_function", "is_shared", "known_size", "stamp")

    def __init__(self, items: Iterable[Value] = ()) -> None:
        """Make an array.

        Args:
            items: Its items.

        """
        super().__init__(items)
        self.is_shared = False
        self.stamp: object = None
        self.known_size = 1
        self.holds_function = False
        self.filled: FilledPlaces | None = None


class FilledPlaces:
    """Which places of an ``Array(n)`` were filled.

    The number of empty ones is kept beside the marks. Counting the marks each time
    would take time that grows with the array, and that nobody pays when only one place
    is filled.

    Attributes:
        marks: A 1 for each place that was filled and a 0 for each that is empty.
        empty: How many are empty.

    """

    __slots__ = ("empty", "marks")

    def __init__(self, length: int) -> None:
        """Start with all of them empty.

        Args:
            length: How many there are.

        """
        self.marks = bytearray(length)
        self.empty = length


class EmptyPlaces(JSArray):
    """What ``Array(5)`` gives before it is filled: five places with nothing in them.

    In JavaScript its ``map`` calls nothing, which surprises people. Here it has only
    the uses that make sense: filling it, spreading it, joining it, looping over it and
    asking for its keys or length. Any other use is refused, so code that takes an array
    has to ask first whether it is one of these.

    It is a kind of array, because filling it has to change the array that the drawing
    already holds and not give another one: after ``const a = Array(2); const b = a;
    a.fill(7)`` both names see the sevens. Once no place is empty any more,
    ``fill_places`` turns this same object into an ordinary ``JSArray``. While only a
    part is filled, the rest can still be filled, and spreading or looping gives
    undefined for what is empty.
    """

    # None of its own: an object can only change its class when both keep the same.
    __slots__ = ()

    def __init__(self, length: int) -> None:
        """Make the places. An empty one holds undefined, for whoever reads it.

        Args:
            length: How many, already charged for.

        """
        super().__init__([UNDEFINED] * length)
        self.filled = FilledPlaces(length)

    @property
    def is_untouched(self) -> bool:
        """Whether nothing was filled so far."""
        return self.filled is not None and self.filled.empty == len(self)

    def fill_places(self, value: Value, start: int, end: int) -> None:
        """Put one value in every place from one to another.

        Filling a place again leaves the number of empty ones as it is. When none is
        empty any more, the object becomes an ordinary array, also for whoever had it
        before. ``Array(0)`` has no empty place from the start, so any filling turns it
        into ``[]``.

        Args:
            value: The value.
            start: The first place.
            end: The place after the last one, not before ``start``.

        """
        count = end - start
        self[start:end] = [value] * count
        filled = self.filled
        if filled is not None:
            filled.empty -= filled.marks.count(0, start, end)
            filled.marks[start:end] = b"\x01" * count
            if filled.empty == 0:
                self.filled = None
                self.__class__ = JSArray  # type: ignore[assignment]  # as planned


def refused_places() -> ExprError:
    """Make the refusal of an ``Array(5)`` used before it is filled.

    Returns:
        The error, to be raised.

    """
    return ExprError("Array(n) must be filled before it is used", RefusalCode.BAD_TYPE)


class JSObject(dict[str, "Value"]):
    """A plain JavaScript object: its own properties by name.

    Attributes:
        tag: What its text form calls it.
        is_shared: Whether other code can see it by now, so that it must not change.
        stamp: That of the budget when ``known_size`` was worked out.
        known_size: What ``logical_size`` found.

    """

    __slots__ = ("is_shared", "known_size", "stamp")

    tag: ClassVar[str] = "Object"

    def __init__(self, properties: Mapping[str, Value] | None = None) -> None:
        """Make an object.

        Args:
            properties: Its properties; none when left out.

        """
        super().__init__(properties or {})
        self.is_shared = False
        self.stamp: object = None
        self.known_size = 1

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

    def to_text(self) -> str:
        """Write it as JavaScript does.

        Returns:
            The text, such as ``[object Math]``.

        """
        return f"[object {self.name}]"


class JSFunction:
    """A function: a built-in one, or one of the drawing.

    Attributes:
        run: What it does, given ``this`` and the arguments.
        properties: Its own properties, among them ``name`` and ``length``.
        is_built_in: Whether an expression can name it and so hand it to a method such
            as ``map``, which then has to pay for what it does.
        is_variadic: Whether it uses every argument it is given.
        charged_run: What to run instead of ``run`` when it needs the budget, or None.
        price: For a slow built-in, what gives the steps of a call besides one, from
            its arguments; None for the others.
        scope: The names a function of the drawing can see, or None.
        is_shared: Whether other code can see it by now, so that what it sees must not
            change.

    """

    __slots__ = (
        "charged_run",
        "is_built_in",
        "is_shared",
        "is_variadic",
        "price",
        "properties",
        "run",
        "scope",
    )

    def __init__(
        self,
        run: NativeCode,
        *,
        name: str = "",
        length: int = 0,
        properties: dict[str, Value] | None = None,
        is_built_in: bool = False,
        is_variadic: bool = False,
        charged_run: ChargedCode | None = None,
        price: Price | None = None,
        scope: Mapping[str, object] | None = None,
    ) -> None:
        """Make a function.

        Args:
            run: What it does, given ``this`` and the arguments.
            name: Its name; a function of the drawing has none.
            length: How many parameters it says it has.
            properties: Properties of its own beyond those two.
            is_built_in: Whether an expression can name it.
            is_variadic: Whether it uses every argument it is given.
            charged_run: What to run instead when it needs the budget.
            price: For a slow built-in, what gives the steps of a call besides one.
            scope: The names a function of the drawing can see.

        """
        self.run = run
        self.charged_run = charged_run
        self.price = price
        self.scope = scope
        self.is_shared = False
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


def is_small(value: Value) -> bool:
    """Say whether a value takes one place and holds nothing.

    Putting another such value in its place leaves every size as it was.

    Args:
        value: Any value.

    Returns:
        True for numbers, booleans, null and undefined.

    """
    return isinstance(value, float | bool) or value is None or value is UNDEFINED


def logical_size(value: Value, budget: Budget, *, is_walk_paid: bool = True) -> int:
    """Count how many values an array or object stands for.

    That is one for itself and the size of everything it holds, counted once for each
    place it appears, so ``[a, a, a]`` stands for three times ``a``. Charging this when
    an array is made keeps shared arrays inside each other from standing for far more
    than was paid for.

    A drawing that changes its arrays makes the remembered sizes wrong, and they are
    worked out again. From then on that is charged too: otherwise a loop that changes
    one array and measures a long one on each round would work for free.

    Measuring can also be all that happens to a value, as when an array is shown: nobody
    charges its size then. A list around a drawing is seen by thousands of drawings, and
    each measures it anew, so for such a value the walk is charged in any case. So is a
    walk that ends in a refusal, because the next drawing may do the same again.

    What a walk that ends in a refusal has measured until then depends on the order it
    goes in, and so does its charge. So the order is fixed: an object's properties come
    in JavaScript's order, which is numbers first, and of several containers not
    measured yet the last one is done first. Each is looked at twice, once to find the
    containers in it and once to add them up. A container that is found inside another
    one while that one is being added up can only be one that holds it.

    Args:
        value: Any value.
        budget: The drawing's budget.
        is_walk_paid: Whether the caller charges the size this returns, or has charged
            it, which pays for the walk as well.

    Returns:
        The size: a text's length, 1 for a value that holds nothing, and at most
        ``PAST_ANY_BUDGET``. It is remembered in each array and object, so a new array
        costs only its own items.

    Raises:
        ExprError: If an array or object holds itself, or the budget runs out.

    """
    kind = type(value)
    if kind is str:
        return len(value)  # type: ignore[arg-type]  # type() does not narrow it
    if not isinstance(value, JSArray | JSObject):
        return 1
    stamp = budget._stamp
    if value.stamp is stamp:
        return value.known_size

    # Work from the inside out without recursion. A container is looked at twice: first
    # to find those inside it, then, when they are done, to add them up.
    opened: set[int] = set()
    waiting: list[JSArray | JSObject] = [value]
    # How many places the containers measured here have, for the charge, and how many
    # were looked at in those that were not measured at once.
    places = 0
    open_places = 0
    while waiting:
        container = waiting[-1]
        items = container if isinstance(container, JSArray) else container.values()
        if container.stamp is not stamp and id(container) not in opened:
            opened.add(id(container))
            inner = [
                item
                for item in items
                if isinstance(item, JSArray | JSObject) and item.stamp is not stamp
            ]
            if len(inner) > 1 and isinstance(container, JSObject):
                # Python keeps the order in which they were added. Putting them in
                # JavaScript's takes time, and with a single one there is no order.
                inner = [
                    item
                    for _, item in container.listed_items()
                    if isinstance(item, JSArray | JSObject) and item.stamp is not stamp
                ]
            if inner:
                open_places += 1 + len(container)
                waiting.extend(inner)
                continue
        waiting.pop()
        if container.stamp is not stamp:
            try:
                size = 1 + sum(_size_of_item(item, stamp) for item in items)
            except ExprError:  # it holds itself
                charge_places(budget, places + open_places)
                raise
            # A caller's value can hold the same list so often that JavaScript could no
            # longer count it.
            container.known_size = min(size, PAST_ANY_BUDGET)
            if isinstance(container, JSArray):
                container.holds_function = any(map(is_text_of_function, container))
            container.stamp = stamp
            places += 1 + len(container)
    if budget._has_changed or not is_walk_paid:
        charge_places(budget, places)
    return value.known_size


def _size_of_item(item: Value, stamp: object) -> int:
    """Give the size of something held in an array or object.

    Args:
        item: The item; an array or object must have been counted already.
        stamp: The one that shows it was.

    Returns:
        Its size, where a function counts for its source.

    Raises:
        ExprError: If it was not counted, because it is holding itself.

    """
    if isinstance(item, JSArray | JSObject):
        if item.stamp is not stamp:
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

    An object is ``[object Object]``, except for the few that JavaScript gives a name of
    their own, such as ``[object Math]`` and ``[object JSON]``.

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
        return value.to_text()
    # JavaScript calls toString, then valueOf. A drawing's object can hold only data
    # under those names; the inherited toString is used unless one hides it, and the
    # inherited valueOf never gives text.
    if "toString" in value:
        raise native_error("Cannot convert object to primitive value")
    return f"[object {value.tag}]"


def join_items(items: JSArray, separator: str) -> str:
    """Join an array's items as text, as ``items.join(separator)`` does.

    Args:
        items: The array.
        separator: What goes between its items. Arrays inside it always use a comma.

    Returns:
        The text; null and undefined are written as nothing.

    """
    return run_walk(_join_walk(items, separator))


def _join_walk(
    items: JSArray, separator: str, *, leaves_out_functions: bool = False
) -> Walk[str, str]:
    """Join one array, asking for each array inside it (see ``_walk``).

    Null, undefined and an empty array give an empty text, but still get their
    separator, as in JavaScript.

    Args:
        items: The array.
        separator: What goes between its items.
        leaves_out_functions: Whether to write nothing for a function instead of
            refusing it.

    Returns:
        The text.

    Raises:
        ExprError: If the array, or one inside it, is an ``Array(n)`` that is not
            filled, and as ``to_text`` does.

    """
    if isinstance(items, EmptyPlaces):
        raise refused_places()
    parts: list[str] = []
    for item in items:
        if isinstance(item, JSArray):
            inner = _join_walk(item, ",", leaves_out_functions=leaves_out_functions)
            parts.append((yield inner))
        elif (
            item is None
            or item is UNDEFINED
            or (leaves_out_functions and isinstance(item, JSFunction))
        ):
            parts.append("")
        else:
            parts.append(to_text(item))
    return separator.join(parts)


def to_number(value: Value) -> float:
    """Turn a value into a number, as an arithmetic operator does.

    True is 1 and false is 0, null is 0, and undefined is NaN. A text is read as
    JavaScript's ``Number()`` reads it.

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
    if value is UNDEFINED or isinstance(value, JSFunction):
        return math.nan
    if isinstance(value, JSArray) and value.holds_function:
        # A function's source is never a number, but something beside it may have no
        # text at all, which JavaScript finds out on the way.
        run_walk(_join_walk(value, ",", leaves_out_functions=True))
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
