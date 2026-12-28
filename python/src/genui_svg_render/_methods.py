"""The methods an expression may call on an array, a string or a number.

They only read their value and make a new one. Nothing that changes a value in place
(``push``, ``sort``) and nothing that makes as much as a number says (``repeat``,
``fill``) is here. What a call may cost is charged by the evaluator before it runs.

Each function takes ``this`` and the list of arguments, as JavaScript would call it.
"""

import math
import re
from collections.abc import Callable, Iterable
from typing import cast

from genui_svg_render._errors import native_error
from genui_svg_render._numbers import (
    number_to_text,
    to_fixed,
    to_integer,
    to_precision,
    to_radix,
    to_uint32,
)
from genui_svg_render._text import WHITESPACE, from_units, to_units
from genui_svg_render._values import (
    UNDEFINED,
    JSArray,
    JSFunction,
    NativeCode,
    Value,
    is_strictly_equal,
    is_true,
    join_items,
    to_number,
    to_text,
)
from genui_svg_render._walk import Walk, run_walk

# ---------- arguments ----------


def argument(arguments: list[Value], index: int) -> Value:
    """Give one argument of a call.

    Args:
        arguments: The arguments.
        index: Which one, from 0.

    Returns:
        The argument, or undefined when the call has fewer.

    """
    return arguments[index] if index < len(arguments) else UNDEFINED


def _position(value: Value, length: int, default: int) -> int:
    """Read an argument that is a place in an array or text, where -1 is the last.

    Args:
        value: The argument.
        length: How long the array or text is.
        default: What undefined means.

    Returns:
        A place from 0 to ``length``.

    """
    if value is UNDEFINED:
        return default
    place = to_integer(to_number(value))
    if place < 0:
        place += length
    return int(min(max(place, 0), length))


def _clamped(value: Value, length: int, default: int) -> int:
    """Read an argument that is a place in a text, where anything below 0 is 0.

    Args:
        value: The argument.
        length: How long the text is.
        default: What undefined means.

    Returns:
        A place from 0 to ``length``.

    """
    if value is UNDEFINED:
        return default
    return int(min(max(to_integer(to_number(value)), 0), length))


def _callback(arguments: list[Value]) -> NativeCode:
    """Give the function a method was handed to call for each item.

    Args:
        arguments: The method's arguments.

    Returns:
        What the function does.

    Raises:
        ExprError: If the first argument is not a function.

    """
    callback = argument(arguments, 0)
    if not isinstance(callback, JSFunction):
        raise native_error("The callback is not a function")
    return callback.run


# ---------- arrays ----------


def _array_at(items: JSArray, arguments: list[Value]) -> Value:
    """``at``: the item at a place, counted from the end when it is negative."""
    place = to_integer(to_number(argument(arguments, 0)))
    if place < 0:
        place += len(items)
    return items[int(place)] if 0 <= place < len(items) else UNDEFINED


def _array_concat(items: JSArray, arguments: list[Value]) -> Value:
    """``concat``: the items, then each argument, or its items when it is an array."""
    result = JSArray(items)
    for value in arguments:
        if isinstance(value, JSArray):
            result.extend(value)
        else:
            result.append(value)
    return result


def _array_every(items: JSArray, arguments: list[Value]) -> Value:
    """``every``: whether the function is true for each item, up to the first false."""
    callback = _callback(arguments)
    for index, item in enumerate(items):
        if not is_true(callback(UNDEFINED, [item, float(index), items])):
            return False
    return True


def _array_filter(items: JSArray, arguments: list[Value]) -> Value:
    """``filter``: the items the function is true for."""
    callback = _callback(arguments)
    result = JSArray()
    for index, item in enumerate(items):
        if is_true(callback(UNDEFINED, [item, float(index), items])):
            result.append(item)
    return result


def _array_find(items: JSArray, arguments: list[Value]) -> Value:
    """``find``: the first item the function is true for, or undefined."""
    callback = _callback(arguments)
    for index, item in enumerate(items):
        if is_true(callback(UNDEFINED, [item, float(index), items])):
            return item
    return UNDEFINED


def _array_find_index(items: JSArray, arguments: list[Value]) -> Value:
    """``findIndex``: the place of the first item the function is true for, or -1."""
    callback = _callback(arguments)
    for index, item in enumerate(items):
        if is_true(callback(UNDEFINED, [item, float(index), items])):
            return float(index)
    return -1.0


def _array_flat(items: JSArray, arguments: list[Value]) -> Value:
    """``flat``: the items of arrays inside this one, as many levels down as asked."""
    depth = argument(arguments, 0)
    levels = 1.0 if depth is UNDEFINED else to_integer(to_number(depth))
    result = JSArray()
    run_walk(_flat_walk(items, levels, result))
    return result


def _flat_walk(items: JSArray, levels: float, result: JSArray) -> Walk[None, None]:
    """Add one array's items to a result, asking for each array inside (see ``_walk``).

    Args:
        items: The array.
        levels: How many more levels to open; may be infinite.
        result: Where the items go.

    """
    for item in items:
        if isinstance(item, JSArray) and levels >= 1:
            yield _flat_walk(item, levels - 1, result)
        else:
            result.append(item)


def _array_flat_map(items: JSArray, arguments: list[Value]) -> Value:
    """``flatMap``: what the function gives for each item, one level opened."""
    callback = _callback(arguments)
    result = JSArray()
    for index, item in enumerate(items):
        made = callback(UNDEFINED, [item, float(index), items])
        if isinstance(made, JSArray):
            result.extend(made)
        else:
            result.append(made)
    return result


def _array_includes(items: JSArray, arguments: list[Value]) -> Value:
    """``includes``: whether an item is this value, where NaN is NaN."""
    if not items:
        return False  # before the place is converted, which can fail
    wanted = argument(arguments, 0)
    start = _position(argument(arguments, 1), len(items), 0)
    if isinstance(wanted, float) and math.isnan(wanted):
        return any(
            isinstance(item, float) and math.isnan(item) for item in items[start:]
        )
    return _find_equal(items, wanted, range(start, len(items))) >= 0


def _array_index_of(items: JSArray, arguments: list[Value]) -> Value:
    """``indexOf``: the place of the first item ``===`` to this value, or -1."""
    if not items:
        return -1.0  # before the place is converted, which can fail
    start = _position(argument(arguments, 1), len(items), 0)
    return _find_equal(items, argument(arguments, 0), range(start, len(items)))


def _array_last_index_of(items: JSArray, arguments: list[Value]) -> Value:
    """``lastIndexOf``: the place of the last item ``===`` to this value, or -1."""
    if not items:
        return -1.0  # before the place is converted, which can fail
    last = float(len(items) - 1)
    # Undefined counts as 0 when it is given, unlike everywhere else.
    if len(arguments) > 1:
        start = to_integer(to_number(arguments[1]))
        last = min(start, last) if start >= 0 else len(items) + start
    if last < 0:
        return -1.0
    return _find_equal(items, argument(arguments, 0), range(int(last), -1, -1))


def _find_equal(items: JSArray, wanted: Value, places: Iterable[int]) -> float:
    """Look for an item by ``===``.

    Args:
        items: The array.
        wanted: The value to find.
        places: The places to look, in order.

    Returns:
        The first place that has it, or -1.

    """
    for place in places:
        if is_strictly_equal(items[place], wanted):
            return float(place)
    return -1.0


def _array_join(items: JSArray, arguments: list[Value]) -> Value:
    """``join``: the items as text, with commas or this text between them."""
    separator = argument(arguments, 0)
    return join_items(items, "," if separator is UNDEFINED else to_text(separator))


def _array_map(items: JSArray, arguments: list[Value]) -> Value:
    """``map``: what the function gives for each item."""
    callback = _callback(arguments)
    result = JSArray()
    for index, item in enumerate(items):
        result.append(callback(UNDEFINED, [item, float(index), items]))
    return result


def _array_reduce(items: JSArray, arguments: list[Value]) -> Value:
    """``reduce``: the function applied to a running result and each item in turn."""
    callback = _callback(arguments)
    if len(arguments) > 1:
        result = arguments[1]
        first = 0
    elif items:
        result = items[0]
        first = 1
    else:
        raise native_error("Reduce of empty array with no initial value")
    for index in range(first, len(items)):
        result = callback(UNDEFINED, [result, items[index], float(index), items])
    return result


def _array_slice(items: JSArray, arguments: list[Value]) -> Value:
    """``slice``: the items from one place up to another."""
    start = _position(argument(arguments, 0), len(items), 0)
    end = _position(argument(arguments, 1), len(items), len(items))
    return JSArray(items[start:end])


def _array_some(items: JSArray, arguments: list[Value]) -> Value:
    """``some``: whether the function is true for an item, up to the first."""
    callback = _callback(arguments)
    for index, item in enumerate(items):
        if is_true(callback(UNDEFINED, [item, float(index), items])):
            return True
    return False


def _array_to_string(items: JSArray, _arguments: list[Value]) -> Value:
    """``toString``: the items joined with commas."""
    return join_items(items, ",")


# ---------- strings ----------


def _string_at(text: str, arguments: list[Value]) -> Value:
    """``at``: the unit at a place, counted from the end when it is negative."""
    place = to_integer(to_number(argument(arguments, 0)))
    if place < 0:
        place += len(text)
    return text[int(place)] if 0 <= place < len(text) else UNDEFINED


def _string_char_at(text: str, arguments: list[Value]) -> Value:
    """``charAt``: the unit at a place, or no text when there is none."""
    place = to_integer(to_number(argument(arguments, 0)))
    return text[int(place)] if 0 <= place < len(text) else ""


def _string_char_code_at(text: str, arguments: list[Value]) -> Value:
    """``charCodeAt``: the unit's number at a place, or NaN when there is none."""
    place = to_integer(to_number(argument(arguments, 0)))
    return float(ord(text[int(place)])) if 0 <= place < len(text) else math.nan


def _string_ends_with(text: str, arguments: list[Value]) -> Value:
    """``endsWith``: whether the text up to a place ends with another."""
    wanted = to_text(argument(arguments, 0))
    end = _clamped(argument(arguments, 1), len(text), len(text))
    return text[:end].endswith(wanted)


def _string_includes(text: str, arguments: list[Value]) -> Value:
    """``includes``: whether another text is in this one, from a place on."""
    wanted = to_text(argument(arguments, 0))
    return text.find(wanted, _clamped(argument(arguments, 1), len(text), 0)) >= 0


def _string_index_of(text: str, arguments: list[Value]) -> Value:
    """``indexOf``: where another text first is, from a place on, or -1."""
    wanted = to_text(argument(arguments, 0))
    return float(text.find(wanted, _clamped(argument(arguments, 1), len(text), 0)))


def _string_last_index_of(text: str, arguments: list[Value]) -> Value:
    """``lastIndexOf``: where another text last starts, up to a place, or -1."""
    wanted = to_text(argument(arguments, 0))
    place = to_number(argument(arguments, 1))
    # Not a number means anywhere, not 0 as in the other methods.
    limit = len(text) if math.isnan(place) else _clamped(place, len(text), 0)
    return float(text.rfind(wanted, 0, limit + len(wanted)))


def _string_slice(text: str, arguments: list[Value]) -> Value:
    """``slice``: the text from one place up to another, from the end if negative."""
    start = _position(argument(arguments, 0), len(text), 0)
    end = _position(argument(arguments, 1), len(text), len(text))
    return text[start:end]


def _string_split(text: str, arguments: list[Value]) -> Value:
    """``split``: the pieces between a separator, or every unit for an empty one."""
    separator, limit = argument(arguments, 0), argument(arguments, 1)
    most = 2**32 - 1 if limit is UNDEFINED else to_uint32(to_number(limit))
    if separator is UNDEFINED:
        pieces = [text]
    else:
        between = to_text(separator)
        # Python's split() refuses an empty separator.
        pieces = text.split(between) if between else list(text)
    return JSArray(pieces[:most])


def _string_starts_with(text: str, arguments: list[Value]) -> Value:
    """``startsWith``: whether the text from a place on starts with another."""
    wanted = to_text(argument(arguments, 0))
    return text.startswith(wanted, _clamped(argument(arguments, 1), len(text), 0))


def _string_substring(text: str, arguments: list[Value]) -> Value:
    """``substring``: the text between two places, in either order."""
    start = _clamped(argument(arguments, 0), len(text), 0)
    end = _clamped(argument(arguments, 1), len(text), len(text))
    return text[min(start, end) : max(start, end)]


def _string_to_lower_case(text: str, _arguments: list[Value]) -> Value:
    """``toLowerCase``, on whole characters."""
    return to_units(from_units(text).lower())


def _string_to_upper_case(text: str, _arguments: list[Value]) -> Value:
    """``toUpperCase``, on whole characters."""
    return to_units(from_units(text).upper())


def _string_to_string(text: str, _arguments: list[Value]) -> Value:
    """``toString``: the text itself."""
    return text


def _string_trim(text: str, _arguments: list[Value]) -> Value:
    """``trim``: the text without the space around it."""
    return text.strip(WHITESPACE)


def _string_trim_end(text: str, _arguments: list[Value]) -> Value:
    """``trimEnd``: the text without the space after it."""
    return text.rstrip(WHITESPACE)


def _string_trim_start(text: str, _arguments: list[Value]) -> Value:
    """``trimStart``: the text without the space before it."""
    return text.lstrip(WHITESPACE)


# ---------- numbers ----------


def _number_to_fixed(x: float, arguments: list[Value]) -> Value:
    """``toFixed``: the number with this many decimals."""
    return to_fixed(x, to_integer(to_number(argument(arguments, 0))))


def _number_to_precision(x: float, arguments: list[Value]) -> Value:
    """``toPrecision``: the number with this many digits, or as it is without."""
    precision = argument(arguments, 0)
    if precision is UNDEFINED:
        return number_to_text(x)
    return to_precision(x, to_integer(to_number(precision)))


def _number_to_string(x: float, arguments: list[Value]) -> Value:
    """``toString``: the number as text, in base 10 or another."""
    radix = argument(arguments, 0)
    if radix is UNDEFINED:
        return number_to_text(x)
    wanted = to_integer(to_number(radix))
    # No infinity can become an int; 0 is refused as an infinity would be.
    return to_radix(x, int(wanted) if math.isfinite(wanted) else 0)


# ---------- the lists ----------


def _named_methods[Receiver](
    receiver: type[Receiver],
    methods: Iterable[Callable[[Receiver, list[Value]], Value]],
) -> dict[str, JSFunction]:
    """Make the functions an expression can call on one kind of value.

    Args:
        receiver: The kind of value; only a type checker needs it.
        methods: What each one does, given the value and the arguments. Its name here
            becomes its JavaScript name: ``_array_find_index`` is ``findIndex``.

    Returns:
        The functions by their JavaScript name.

    """

    def make(method: Callable[[Receiver, list[Value]], Value], name: str) -> JSFunction:
        """Make one function.

        Args:
            method: What it does.
            name: Its JavaScript name.

        Returns:
            The function. The evaluator finds it by its value's type, so ``this`` always
            is of that type.

        """
        return JSFunction(
            lambda this, arguments: method(cast(Receiver, this), arguments), name=name
        )

    functions: dict[str, JSFunction] = {}
    for method in methods:
        _, _, words = method.__name__.lstrip("_").partition("_")
        name = re.sub("_(.)", lambda match: match[1].upper(), words)
        functions[name] = make(method, name)
    return functions


ARRAY_METHODS = _named_methods(
    JSArray,
    (
        _array_at,
        _array_concat,
        _array_every,
        _array_filter,
        _array_find,
        _array_find_index,
        _array_flat,
        _array_flat_map,
        _array_includes,
        _array_index_of,
        _array_join,
        _array_last_index_of,
        _array_map,
        _array_reduce,
        _array_slice,
        _array_some,
        _array_to_string,
    ),
)

STRING_METHODS = _named_methods(
    str,
    (
        _string_at,
        _string_char_at,
        _string_char_code_at,
        _string_ends_with,
        _string_includes,
        _string_index_of,
        _string_last_index_of,
        _string_slice,
        _string_split,
        _string_starts_with,
        _string_substring,
        _string_to_lower_case,
        _string_to_string,
        _string_to_upper_case,
        _string_trim,
        _string_trim_end,
        _string_trim_start,
    ),
)

NUMBER_METHODS = _named_methods(
    float, (_number_to_fixed, _number_to_precision, _number_to_string)
)
