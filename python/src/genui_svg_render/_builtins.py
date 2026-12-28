"""The names an expression can use without being given them.

``Array``, ``Object`` and ``JSON`` are cut down to the harmless functions drawings use.
Anything else of JavaScript's, such as ``window`` or ``fetch``, is absent.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from random import Random
from typing import Final

from genui_svg_render import _math
from genui_svg_render._budget import Budget, out_of_budget, spend
from genui_svg_render._calls import charged_function
from genui_svg_render._errors import ExprError, RefusalCode, native_error
from genui_svg_render._json import stringify
from genui_svg_render._methods import argument
from genui_svg_render._numbers import (
    parse_float,
    parse_int,
    to_int32,
    to_integer,
    to_uint32,
)
from genui_svg_render._text import split_code_points, to_units
from genui_svg_render._values import (
    UNDEFINED,
    JSArray,
    JSFunction,
    JSNamespace,
    JSObject,
    NativeCode,
    Value,
    is_true,
    to_number,
    to_text,
)

_MAX_SAFE_INTEGER = 2.0**53 - 1

# For Math.random, which isn't for secrets in JavaScript either. It is separate from
# Python's shared one, so a drawing doesn't change the numbers of a caller who set a
# seed.
_RANDOM = Random()  # noqa: S311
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
) -> JSFunction:
    """Make a function that an expression can name.

    Args:
        name: Its name.
        length: How many parameters JavaScript says it has.
        run: What it does, given ``this`` and the arguments.
        properties: Its own properties beyond ``name`` and ``length``.
        is_variadic: Whether it uses every argument it is given.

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
    )


# ---------- Math ----------


def _of_one_number(name: str, function: _NumberFunction) -> JSFunction:
    """Make a ``Math`` function that takes one number.

    Args:
        name: Its name.
        function: What it does.

    Returns:
        The function, which turns its argument into a number first.

    """
    return _built_in(
        name,
        1,
        lambda _this, arguments: function(to_number(argument(arguments, 0))),
    )


def _of_two_numbers(name: str, function: Callable[[float, float], float]) -> JSFunction:
    """Make a ``Math`` function that takes two numbers.

    Args:
        name: Its name.
        function: What it does.

    Returns:
        The function, which turns its arguments into numbers first.

    """
    return _built_in(
        name,
        2,
        lambda _this, arguments: function(
            to_number(argument(arguments, 0)), to_number(argument(arguments, 1))
        ),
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
            ("acos", _math.acos),
            ("acosh", _math.acosh),
            ("asin", _math.asin),
            ("asinh", _math.asinh),
            ("atan", _math.atan),
            ("atanh", _math.atanh),
            ("cbrt", _math.cbrt),
            ("ceil", _math.ceil),
            ("clz32", lambda x: _math.count_leading_zeros(to_uint32(x))),
            ("cos", _math.cos),
            ("cosh", _math.cosh),
            ("exp", _math.exp),
            ("expm1", _math.expm1),
            ("floor", _math.floor),
            ("fround", _math.to_single),
            ("log", _math.log),
            ("log10", _math.log10),
            ("log1p", _math.log1p),
            ("log2", _math.log2),
            ("round", _math.round_half_up),
            ("sign", _math.sign),
            ("sin", _math.sin),
            ("sinh", _math.sinh),
            ("sqrt", _math.sqrt),
            ("tan", _math.tan),
            ("tanh", _math.tanh),
            ("trunc", _math.trunc),
        )
    ),
    _of_two_numbers("atan2", _math.atan2),
    _of_two_numbers(
        "imul", lambda a, b: _math.multiply_int32(to_int32(a), to_int32(b))
    ),
    _of_two_numbers("pow", _math.power),
    _of_many_numbers("hypot", _math.hypot),
    _of_many_numbers("max", _largest),
    _of_many_numbers("min", _smallest),
    _built_in(
        "random",
        0,
        lambda _this, _arguments: _RANDOM.random(),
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


_PARSE_INT = _built_in("parseInt", 2, _parse_int)
_PARSE_FLOAT = _of_any_value("parseFloat", lambda value: parse_float(to_text(value)))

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
            raise native_error(f"Invalid code point {to_text(value)}")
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
        ExprError: If the value is null or undefined.

    """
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

_IS_ARRAY = _of_any_value("isArray", lambda value: isinstance(value, JSArray))
_ARRAY_OF = _built_in(
    "of", 0, lambda _this, arguments: JSArray(arguments), is_variadic=True
)


def array_from(budget: Budget, value: Value, function: Value = UNDEFINED) -> JSArray:
    """Make an array as ``Array.from(value, function)`` does.

    The length is charged before anything is made, so ``Array.from({length: 1e9})`` is
    refused at once.

    Args:
        budget: The drawing's budget.
        value: An array, a text, or an object with a ``length`` and items by position.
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
    # JavaScript rounds a length down, and takes NaN or a negative one as 0.
    length = max(0.0, to_integer(_length_of(value)))
    if math.isinf(length):
        raise out_of_budget()
    spend(budget, int(length))
    if isinstance(value, JSArray):
        items = JSArray(value)
    elif isinstance(value, str):
        items = JSArray(split_code_points(value))
    else:
        # Only an object of the drawing's can have items; the rest have a length at
        # most.
        properties = value if isinstance(value, JSObject) else {}
        items = JSArray(
            properties.get(str(index), UNDEFINED) for index in range(int(length))
        )
    if function is UNDEFINED:
        return items
    if not isinstance(function, JSFunction):
        raise ExprError("Array.from needs a function", RefusalCode.BAD_TYPE)
    paying = charged_function(budget, function)
    return JSArray(
        paying.run(UNDEFINED, [item, float(index)]) for index, item in enumerate(items)
    )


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
    "Object": _OBJECT,
}


def make_globals(budget: Budget) -> dict[str, Value]:
    """Give the global names of one drawing.

    Args:
        budget: The drawing's budget, which its ``Array.from`` and ``JSON.stringify``
            charge as they go.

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
    return {
        **_SHARED,
        "Array": JSObject({"from": make_array, "isArray": _IS_ARRAY, "of": _ARRAY_OF}),
        "JSON": JSObject({"stringify": write_json}),
    }
