"""The names an expression can use without being given them.

``Array``, ``Object`` and ``JSON`` are cut down to the harmless functions drawings use.
Anything else of JavaScript's, such as ``window`` or ``fetch``, is absent.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterator
from typing import Final

from genui_svg_render import _math, _power
from genui_svg_render._budget import PAST_ANY_BUDGET, Budget, spend
from genui_svg_render._calls import charged_function
from genui_svg_render._containers import (
    ArrayNamespace,
    JSONNamespace,
    JSSet,
    ListIterator,
    items_of,
    spread_items,
)
from genui_svg_render._errors import ExprError, RefusalCode, native_error
from genui_svg_render._json import stringify
from genui_svg_render._numbers import (
    parse_float,
    parse_int,
    to_int32,
    to_integer,
    to_uint32,
)
from genui_svg_render._own_methods import argument, object_from
from genui_svg_render._prices import (
    price_of_angle,
    price_of_power,
    price_of_reading,
    price_of_series,
)
from genui_svg_render._properties import refuse_key
from genui_svg_render._randomness import next_random
from genui_svg_render._text import to_units
from genui_svg_render._values import (
    UNDEFINED,
    EmptyPlaces,
    JSArray,
    JSFunction,
    JSNamespace,
    JSObject,
    NativeCode,
    Price,
    Value,
    is_true,
    refused_places,
    to_number,
    to_text,
)

_MAX_SAFE_INTEGER = 2.0**53 - 1

_LAST_CODE_POINT = 0x10FFFF

# The array methods' and a drawing's own code hand over up to this many arguments.
type _NumberFunction = Callable[[float], float]


def _built_in(
    name: str,
    length: int,
    run: NativeCode,
    *,
    properties: dict[str, Value] | None = None,
    is_variadic: bool = False,
    price: Price | None = None,
) -> JSFunction:
    """Make a function that an expression can name.

    Args:
        name: Its name.
        length: How many parameters JavaScript says it has.
        run: What it does, given ``this`` and the arguments.
        properties: Its own properties beyond ``name`` and ``length``.
        is_variadic: Whether it uses every argument it is given.
        price: For a slow one, what gives the steps of a call besides one.

    Returns:
        The function.

    """
    return JSFunction(
        run,
        name=name,
        length=length,
        properties=properties,
        is_built_in=True,
        is_variadic=is_variadic,
        price=price,
    )


# ---------- Math ----------


def _of_one_number(
    name: str, function: _NumberFunction, price: Price | None = None
) -> JSFunction:
    """Make a ``Math`` function that takes one number.

    Args:
        name: Its name.
        function: What it does.
        price: For a slow one, what gives the steps of a call besides one.

    Returns:
        The function, which turns its argument into a number first.

    """
    return _built_in(
        name,
        1,
        lambda _this, arguments: function(to_number(argument(arguments, 0))),
        price=price,
    )


def _of_two_numbers(
    name: str, function: Callable[[float, float], float], price: Price | None = None
) -> JSFunction:
    """Make a ``Math`` function that takes two numbers.

    Args:
        name: Its name.
        function: What it does.
        price: For a slow one, what gives the steps of a call besides one.

    Returns:
        The function, which turns its arguments into numbers first.

    """
    return _built_in(
        name,
        2,
        lambda _this, arguments: function(
            to_number(argument(arguments, 0)), to_number(argument(arguments, 1))
        ),
        price=price,
    )


def _of_many_numbers(name: str, function: Callable[..., float]) -> JSFunction:
    """Make a ``Math`` function that takes any count of numbers.

    Args:
        name: Its name.
        function: What it does.

    Returns:
        The function, which turns every argument into a number first.

    """
    return _built_in(
        name,
        2,
        lambda _this, arguments: function(*map(to_number, arguments)),
        is_variadic=True,
    )


def _largest(*numbers: float) -> float:
    """``Math.max``: NaN when any is, and 0 is larger than -0.

    Returns:
        The largest, or minus infinity without a number.

    """
    if any(map(math.isnan, numbers)):
        return math.nan
    # Among equal numbers only zeros can differ, by their sign.
    return max(numbers, key=lambda x: (x, math.copysign(1.0, x)), default=-math.inf)


def _smallest(*numbers: float) -> float:
    """``Math.min``: NaN when any is, and -0 is smaller than 0.

    Returns:
        The smallest, or infinity without a number.

    """
    if any(map(math.isnan, numbers)):
        return math.nan
    return min(numbers, key=lambda x: (x, math.copysign(1.0, x)), default=math.inf)


_MATH_FUNCTIONS = (
    *(
        _of_one_number(name, function)
        for name, function in (
            ("abs", abs),
            ("ceil", _math.ceil),
            ("clz32", lambda x: _math.count_leading_zeros(to_uint32(x))),
            ("floor", _math.floor),
            ("fround", _math.to_single),
            ("round", _math.round_half_up),
            ("sign", _math.sign),
            ("sqrt", _math.sqrt),
            ("trunc", _math.trunc),
        )
    ),
    *(
        _of_one_number(name, function, price_of_series)
        for name, function in (
            ("acos", _math.acos),
            ("acosh", _math.acosh),
            ("asin", _math.asin),
            ("asinh", _math.asinh),
            ("atan", _math.atan),
            ("atanh", _math.atanh),
            ("cbrt", _math.cbrt),
            ("cosh", _math.cosh),
            ("exp", _math.exp),
            ("expm1", _math.expm1),
            ("log", _math.log),
            ("log10", _math.log10),
            ("log1p", _math.log1p),
            ("log2", _math.log2),
            ("sinh", _math.sinh),
            ("tanh", _math.tanh),
        )
    ),
    _of_one_number("cos", _math.cos, price_of_angle),
    _of_one_number("sin", _math.sin, price_of_angle),
    _of_one_number("tan", _math.tan, price_of_angle),
    _of_two_numbers("atan2", _math.atan2, price_of_series),
    _of_two_numbers(
        "imul", lambda a, b: _math.multiply_int32(to_int32(a), to_int32(b))
    ),
    _of_two_numbers("pow", _power.power, price_of_power),
    _of_many_numbers("hypot", _math.hypot),
    _of_many_numbers("max", _largest),
    _of_many_numbers("min", _smallest),
    _built_in(
        "random",
        0,
        lambda _this, _arguments: next_random(),
    ),
)

_MATH = JSNamespace(
    "Math",
    {
        "E": math.e,
        "LN10": 2.302585092994046,
        "LN2": 0.6931471805599453,
        "LOG10E": 0.4342944819032518,
        "LOG2E": 1.4426950408889634,
        "PI": math.pi,
        "SQRT1_2": 0.7071067811865476,
        "SQRT2": 1.4142135623730951,
        **{str(function.properties["name"]): function for function in _MATH_FUNCTIONS},
    },
)


# ---------- Number, String and Boolean ----------


def _is_finite_number(value: Value) -> bool:
    """``Number.isFinite``: whether a value is a number other than NaN and infinity.

    Args:
        value: Any value. A text is not read as a number.

    Returns:
        Whether it is.

    """
    return isinstance(value, float) and math.isfinite(value)


def _is_whole_number(value: Value) -> bool:
    """``Number.isInteger``: whether a value is a whole number.

    Args:
        value: Any value. A text is not read as a number.

    Returns:
        Whether it is; false for NaN and infinity.

    """
    return isinstance(value, float) and value.is_integer()


def _of_any_value(name: str, function: Callable[[Value], Value]) -> JSFunction:
    """Make a function that takes one value of any kind.

    Args:
        name: Its name.
        function: What it does.

    Returns:
        The function.

    """
    return _built_in(name, 1, lambda _this, arguments: function(argument(arguments, 0)))


def _parse_int(_this: Value, arguments: list[Value]) -> Value:
    """``parseInt``: the whole number a text starts with, in a base.

    Args:
        arguments: The text, and a base from 2 to 36; without one it is 10, or 16 after
            ``0x``.

    Returns:
        The number, or NaN when the text does not start with one.

    """
    text = to_text(argument(arguments, 0))
    return parse_int(text, to_int32(to_number(argument(arguments, 1))))


_PARSE_INT = _built_in("parseInt", 2, _parse_int, price=price_of_reading)
_PARSE_FLOAT = _built_in(
    "parseFloat",
    1,
    lambda _this, arguments: parse_float(to_text(argument(arguments, 0))),
    price=price_of_reading,
)

_NUMBER = _built_in(
    "Number",
    1,
    # With no argument at all it is 0, not NaN.
    lambda _this, arguments: to_number(arguments[0]) if arguments else 0.0,
    properties={
        "isFinite": _of_any_value("isFinite", _is_finite_number),
        "isInteger": _of_any_value("isInteger", _is_whole_number),
        "isNaN": _of_any_value(
            "isNaN", lambda value: isinstance(value, float) and math.isnan(value)
        ),
        "isSafeInteger": _of_any_value(
            "isSafeInteger",
            lambda value: (
                isinstance(value, float)
                and value.is_integer()
                and abs(value) <= _MAX_SAFE_INTEGER
            ),
        ),
        "parseFloat": _PARSE_FLOAT,
        "parseInt": _PARSE_INT,
        "MAX_VALUE": 1.7976931348623157e308,
        "MIN_VALUE": 5e-324,
        "NaN": math.nan,
        "NEGATIVE_INFINITY": -math.inf,
        "POSITIVE_INFINITY": math.inf,
        "MAX_SAFE_INTEGER": _MAX_SAFE_INTEGER,
        "MIN_SAFE_INTEGER": -_MAX_SAFE_INTEGER,
        "EPSILON": 2.0**-52,
    },
)


def _from_char_code(_this: Value, arguments: list[Value]) -> Value:
    """``String.fromCharCode``: the text of these UTF-16 units.

    Args:
        arguments: The numbers of the units. Each is cut to 16 bits, as in JavaScript.

    Returns:
        The text.

    """
    return "".join(chr(to_uint32(to_number(code)) & 0xFFFF) for code in arguments)


def _from_code_point(_this: Value, arguments: list[Value]) -> Value:
    """``String.fromCodePoint``: the text of these whole characters.

    Args:
        arguments: The numbers of the characters.

    Returns:
        The text, as UTF-16 units.

    Raises:
        ExprError: With JavaScript's own message, if a number is no character's.

    """
    characters: list[str] = []
    for value in arguments:
        code = to_number(value)
        if not (code.is_integer() and 0 <= code <= _LAST_CODE_POINT):
            raise native_error(f"Invalid code point {to_text(code)}")
        characters.append(chr(int(code)))
    return to_units("".join(characters))


_STRING = _built_in(
    "String",
    1,
    # With no argument at all it is no text, not "undefined".
    lambda _this, arguments: to_text(arguments[0]) if arguments else "",
    properties={
        "fromCharCode": _built_in("fromCharCode", 1, _from_char_code, is_variadic=True),
        "fromCodePoint": _built_in(
            "fromCodePoint", 1, _from_code_point, is_variadic=True
        ),
    },
)


# ---------- Object and Array ----------


def _own_properties(value: Value) -> list[tuple[str, Value]]:
    """List what ``Object.keys``, ``values`` and ``entries`` see of a value.

    Args:
        value: Any value.

    Returns:
        The names and values: an array's or text's positions, an object's properties,
        and none for a number, a boolean, a function or ``Math``.

    Raises:
        ExprError: If the value is null or undefined, or empty places.

    """
    if isinstance(value, EmptyPlaces):
        raise refused_places()
    if value is None or value is UNDEFINED:
        raise native_error("Cannot convert undefined or null to object")
    if isinstance(value, JSObject):
        return value.listed_items()
    if isinstance(value, JSArray | str):
        return [(str(index), item) for index, item in enumerate(value)]
    return []


_OBJECT = JSObject(
    {
        "keys": _of_any_value(
            "keys", lambda value: JSArray(name for name, _ in _own_properties(value))
        ),
        "values": _of_any_value(
            "values", lambda value: JSArray(item for _, item in _own_properties(value))
        ),
        "entries": _of_any_value(
            "entries",
            lambda value: JSArray(
                JSArray((name, item)) for name, item in _own_properties(value)
            ),
        ),
    }
)


def _is_array(value: Value) -> bool:
    """``Array.isArray``: whether a value is an array.

    Args:
        value: Any value.

    Returns:
        Whether it is.

    Raises:
        ExprError: If it is an ``Array(n)``, which is one in JavaScript and not here.

    """
    if isinstance(value, EmptyPlaces):
        raise refused_places()
    return isinstance(value, JSArray)


_IS_ARRAY = _of_any_value("isArray", _is_array)
_ARRAY_OF = _built_in(
    "of", 0, lambda _this, arguments: JSArray(arguments), is_variadic=True
)


def array_from(budget: Budget, value: Value, function: Value = UNDEFINED) -> JSArray:
    """Make an array as ``Array.from(value, function)`` does.

    The length is charged before anything is made, so ``Array.from({length: 1e9})`` is
    refused at once.

    With a function, each item is read right before the function gets it, as in
    JavaScript. The function can change the array or object it is made from, and the
    calls after that see the change. Only the length of an object stays what it was; an
    array that grows gives its new items, too.

    Args:
        budget: The drawing's budget.
        value: An array, a set, a text, or an object with a ``length`` and items by
            position.
        function: Called with each item and its position to give the item to hold;
            undefined for none.

    Returns:
        The array: a text's whole characters, or the object's items, undefined where it
        has none.

    Raises:
        ExprError: If the budget runs out, as an endless length always does, ``value``
            is null, undefined or a function, or ``function`` is not one.

    """
    # A function has a length, but one that says nothing about the drawing's own.
    if value is None or value is UNDEFINED or isinstance(value, JSFunction):
        raise ExprError("Array.from needs a list", RefusalCode.BAD_TYPE)
    if isinstance(value, str | JSArray | JSSet | ListIterator):
        if function is UNDEFINED:
            return JSArray(spread_items(budget, value))
        iterator = items_of(budget, value)
        # What the function adds meanwhile is paid for where it is added.
        spend(budget, iterator.left)
        items = _items_left(iterator, budget)
    else:
        # JavaScript rounds a length down, and takes NaN or a negative one as 0.
        given = max(0.0, to_integer(_length_of(value)))
        # An endless one has to be a whole number to be charged, which refuses it.
        length = int(min(given, PAST_ANY_BUDGET))
        spend(budget, length)
        # Only an object of the drawing's can have items; the rest have a length at
        # most.
        properties = value if isinstance(value, JSObject) else {}
        # Each is read only when the loop below, or the array, asks for it.
        items = (properties.get(str(index), UNDEFINED) for index in range(length))
        if function is UNDEFINED:
            return JSArray(items)
    if not isinstance(function, JSFunction):
        raise ExprError("Array.from needs a function", RefusalCode.BAD_TYPE)
    paying = charged_function(budget, function)
    results = JSArray()
    for item in items:
        results.append(paying.run(UNDEFINED, [item, float(len(results))]))
    return results


def _items_left(iterator: ListIterator, budget: Budget) -> Iterator[Value]:
    """Give what is left of an iterator, each item only when it is asked for.

    Args:
        iterator: The iterator.
        budget: The drawing's budget, charged as ``ListIterator.next`` does.

    Yields:
        The items.

    Raises:
        ExprError: If the budget runs out.

    """
    while (item := iterator.next(budget)) is not None:
        yield item[0]


def _length_of(value: Value) -> float:
    """Read a value's ``length`` as ``Array.from`` does.

    Args:
        value: Any value but null and undefined.

    Returns:
        The length as a number; 0 when it has none.

    """
    if isinstance(value, JSArray | str):
        return float(len(value))
    if isinstance(value, JSObject):
        length = value.get("length")
    elif isinstance(value, JSFunction):
        length = value.properties["length"]
    else:
        return 0.0
    return 0.0 if length is None or length is UNDEFINED else to_number(length)


# ---------- the state of a page ----------


def _use_state(_this: Value, arguments: list[Value]) -> Value:
    """``useState``: a state and the function that changes it.

    A picture has no reader who could choose something, so it shows the first state.

    Args:
        arguments: The first value, or a function that gives it.

    Returns:
        The first value, and a function that does nothing.

    """
    initial = argument(arguments, 0)
    if isinstance(initial, JSFunction):
        initial = initial.run(UNDEFINED, [])
    return JSArray((initial, _IGNORE_CHANGE))


_IGNORE_CHANGE = JSFunction(lambda _this, _arguments: UNDEFINED)


def _use_memo(_this: Value, arguments: list[Value]) -> Value:
    """``useMemo``: a value the page works out again only when something else changes.

    Args:
        arguments: The function that gives the value, and what it depends on.

    Returns:
        The value.

    Raises:
        ExprError: If there is no function.

    """
    make = argument(arguments, 0)
    if not isinstance(make, JSFunction):
        raise ExprError("useMemo needs a function", RefusalCode.BAD_TYPE)
    return make.run(UNDEFINED, [])


_PAGE_STATE = JSObject(
    {
        "useState": _built_in("useState", 1, _use_state),
        "useMemo": _built_in("useMemo", 1, _use_memo),
    }
)

# ---------- all of them ----------

_SHARED: Final[dict[str, Value]] = {
    "Math": _MATH,
    "Number": _NUMBER,
    "String": _STRING,
    "Boolean": _of_any_value("Boolean", is_true),
    "parseInt": _PARSE_INT,
    "parseFloat": _PARSE_FLOAT,
    "isNaN": _of_any_value("isNaN", lambda value: math.isnan(to_number(value))),
    "isFinite": _of_any_value(
        "isFinite", lambda value: math.isfinite(to_number(value))
    ),
    "Infinity": math.inf,
    "NaN": math.nan,
    "undefined": UNDEFINED,
    "DIL": _PAGE_STATE,
}
_PAGE_STATE.is_shared = True


def make_globals(budget: Budget) -> dict[str, Value]:
    """Give the global names of one drawing.

    Most are the same for every drawing and are made once. The three that charge a
    budget need that of the drawing, so they and the objects that hold them are made
    anew. All are marked as shared, so a drawing can't change them.

    Args:
        budget: The drawing's budget, which its ``Array.from``, ``Object.fromEntries``
            and ``JSON.stringify`` charge as they go.

    Returns:
        Each name with its value.

    """
    make_array = JSFunction(
        lambda _this, arguments: array_from(
            budget, argument(arguments, 0), argument(arguments, 1)
        ),
        length=2,
    )
    write_json = JSFunction(
        lambda _this, arguments: stringify(
            budget,
            argument(arguments, 0),
            argument(arguments, 1),
            argument(arguments, 2),
        ),
        length=3,
    )
    make_object = JSFunction(
        lambda _this, arguments: object_from(argument(arguments, 0), budget, refuse_key)
    )
    objects = JSObject({**_OBJECT, "fromEntries": make_object})
    arrays = ArrayNamespace({"from": make_array, "isArray": _IS_ARRAY, "of": _ARRAY_OF})
    json = JSONNamespace({"stringify": write_json})
    arrays.is_shared = objects.is_shared = json.is_shared = True
    return {**_SHARED, "Array": arrays, "Object": objects, "JSON": json}
