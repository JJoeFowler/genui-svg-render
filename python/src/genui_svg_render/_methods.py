"""The methods an expression may call on an array, a string or a number.

Those here only read their value and make a new one. What a call may cost is charged by
the evaluator before it runs. Those that change a value in place (``push``, ``sort``) or
make as much as a number says (``repeat``, ``fill``) are in ``_own_methods``.

Each function takes ``this`` and the list of arguments, as JavaScript would call it.
"""

import math
import re
from collections.abc import Callable, Iterable
from itertools import compress
from typing import cast

from genui_svg_render._errors import native_error
from genui_svg_render._numbers import (
    number_to_text,
    to_exponential,
    to_fixed,
    to_integer,
    to_precision,
    to_radix,
    to_uint32,
)
from genui_svg_render._own_methods import (
    OWN_ARRAY_METHODS,
    OWN_NUMBER_METHODS,
    OWN_STRING_METHODS,
    argument,
    place_in,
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
    """``at``: the item at a place, counted from the end when it is negative.

    Args:
        items: The array the method is called on.
        arguments: The place; 0 when left out.

    Returns:
        The item, or undefined when there is none.

    Raises:
        ExprError: As ``to_text`` does, for an argument that has to become a number.

    """
    place = to_integer(to_number(argument(arguments, 0)))
    if place < 0:
        place += len(items)
    return items[int(place)] if 0 <= place < len(items) else UNDEFINED


def _array_concat(items: JSArray, arguments: list[Value]) -> Value:
    """``concat``: the items, then each argument, or its items when it is an array.

    Args:
        items: The array the method is called on.
        arguments: What to add.

    Returns:
        A new array.

    """
    result = JSArray(items)
    for value in arguments:
        if isinstance(value, JSArray):
            result.extend(value)
        else:
            result.append(value)
    return result


def _array_every(items: JSArray, arguments: list[Value]) -> Value:
    """``every``: whether the function is true for each item, up to the first false.

    Args:
        items: The array the method is called on.
        arguments: The function. It gets the item, its place and the array.

    Returns:
        True or false; true for an empty array.

    Raises:
        ExprError: If the first argument is no function, and as that function does.

    """
    callback = _callback(arguments)
    for index, item in enumerate(items):
        if not is_true(callback(UNDEFINED, [item, float(index), items])):
            return False
    return True


def _array_filter(items: JSArray, arguments: list[Value]) -> Value:
    """``filter``: the items the function is true for.

    Args:
        items: The array the method is called on.
        arguments: The function. It gets the item, its place and the array.

    Returns:
        A new array, in the same order.

    Raises:
        ExprError: If the first argument is no function, and as that function does.

    """
    callback = _callback(arguments)
    result = JSArray()
    for index, item in enumerate(items):
        if is_true(callback(UNDEFINED, [item, float(index), items])):
            result.append(item)
    return result


def _array_find(items: JSArray, arguments: list[Value]) -> Value:
    """``find``: the first item the function is true for, or undefined.

    Args:
        items: The array the method is called on.
        arguments: The function. It gets the item, its place and the array.

    Returns:
        That item.

    Raises:
        ExprError: If the first argument is no function, and as that function does.

    """
    callback = _callback(arguments)
    for index, item in enumerate(items):
        if is_true(callback(UNDEFINED, [item, float(index), items])):
            return item
    return UNDEFINED


def _array_find_index(items: JSArray, arguments: list[Value]) -> Value:
    """``findIndex``: the place of the first item the function is true for, or -1.

    Args:
        items: The array the method is called on.
        arguments: The function. It gets the item, its place and the array.

    Returns:
        That place.

    Raises:
        ExprError: If the first argument is no function, and as that function does.

    """
    callback = _callback(arguments)
    for index, item in enumerate(items):
        if is_true(callback(UNDEFINED, [item, float(index), items])):
            return float(index)
    return -1.0


def _array_flat(items: JSArray, arguments: list[Value]) -> Value:
    """``flat``: the items of arrays inside this one, as many levels down as asked.

    Args:
        items: The array the method is called on.
        arguments: How many levels, which may be infinite; 1 when left out.

    Returns:
        A new array.

    Raises:
        ExprError: As ``to_text`` does, for an argument that has to become a number.

    """
    depth = argument(arguments, 0)
    levels = 1.0 if depth is UNDEFINED else to_integer(to_number(depth))
    result = JSArray()
    run_walk(_flat_walk(items, levels, result))
    return result


def _without_empty_places(items: JSArray) -> Iterable[Value]:
    """Give an array's items as ``flat`` and ``flatMap`` see them.

    They are the only two methods of a list that look into an ``Array(n)`` in it, and
    JavaScript makes them pass over each place that is empty.

    Args:
        items: The array.

    Returns:
        The array itself, or for an ``Array(n)`` only what was filled.

    """
    return items if items.filled is None else compress(items, items.filled.marks)


def _flat_walk(items: JSArray, levels: float, result: JSArray) -> Walk[None, None]:
    """Add one array's items to a result, asking for each array inside (see ``_walk``).

    Args:
        items: The array.
        levels: How many more levels to open; may be infinite.
        result: Where the items go.

    """
    for item in _without_empty_places(items):
        if isinstance(item, JSArray) and levels >= 1:
            yield _flat_walk(item, levels - 1, result)
        else:
            result.append(item)


def _array_flat_map(items: JSArray, arguments: list[Value]) -> Value:
    """``flatMap``: what the function gives for each item, one level opened.

    Args:
        items: The array the method is called on.
        arguments: The function. It gets the item, its place and the array.

    Returns:
        A new array.

    Raises:
        ExprError: If the first argument is no function, and as that function does.

    """
    callback = _callback(arguments)
    result = JSArray()
    for index, item in enumerate(items):
        made = callback(UNDEFINED, [item, float(index), items])
        if isinstance(made, JSArray):
            result.extend(_without_empty_places(made))
        else:
            result.append(made)
    return result


def _array_for_each(items: JSArray, arguments: list[Value]) -> Value:
    """``forEach``: calls the function for each item.

    Args:
        items: The array the method is called on.
        arguments: The function. It gets the item, its place and the array.

    Returns:
        Undefined.

    Raises:
        ExprError: If the first argument is no function, and as that function does.

    """
    callback = _callback(arguments)
    for index, item in enumerate(items):
        callback(UNDEFINED, [item, float(index), items])
    return UNDEFINED


def _array_includes(items: JSArray, arguments: list[Value]) -> Value:
    """``includes``: whether an item is this value, where NaN is NaN.

    This is where ``includes`` differs from ``indexOf``, which never finds NaN.

    Args:
        items: The array the method is called on.
        arguments: The value, and the place to start from.

    Returns:
        True or false.

    Raises:
        ExprError: As ``to_text`` does, for an argument that has to become a number.

    """
    if not items:
        return False  # before the place is converted, which can fail
    wanted = argument(arguments, 0)
    start = place_in(argument(arguments, 1), len(items), 0)
    if isinstance(wanted, float) and math.isnan(wanted):
        return any(
            isinstance(item, float) and math.isnan(item) for item in items[start:]
        )
    return _find_equal(items, wanted, range(start, len(items))) >= 0


def _array_index_of(items: JSArray, arguments: list[Value]) -> Value:
    """``indexOf``: the place of the first item ``===`` to this value, or -1.

    Args:
        items: The array the method is called on.
        arguments: The value, and the place to start from.

    Returns:
        The place. NaN is never found.

    Raises:
        ExprError: As ``to_text`` does, for an argument that has to become a number.

    """
    if not items:
        return -1.0  # before the place is converted, which can fail
    start = place_in(argument(arguments, 1), len(items), 0)
    return _find_equal(items, argument(arguments, 0), range(start, len(items)))


def _array_last_index_of(items: JSArray, arguments: list[Value]) -> Value:
    """``lastIndexOf``: the place of the last item ``===`` to this value, or -1.

    Args:
        items: The array the method is called on.
        arguments: The value, and the place to start from, going back.

    Returns:
        The place. NaN is never found.

    Raises:
        ExprError: As ``to_text`` does, for an argument that has to become a number.

    """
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
    """``join``: the items as text, with commas or this text between them.

    Args:
        items: The array the method is called on.
        arguments: The text; undefined counts as left out.

    Returns:
        The text. Null and undefined are written as nothing.

    Raises:
        ExprError: As ``to_text`` does, for the argument or an item.

    """
    separator = argument(arguments, 0)
    return join_items(items, "," if separator is UNDEFINED else to_text(separator))


def _array_map(items: JSArray, arguments: list[Value]) -> Value:
    """``map``: what the function gives for each item.

    Args:
        items: The array the method is called on.
        arguments: The function. It gets the item, its place and the array.

    Returns:
        A new array of the same length.

    Raises:
        ExprError: If the first argument is no function, and as that function does.

    """
    callback = _callback(arguments)
    result = JSArray()
    for index, item in enumerate(items):
        result.append(callback(UNDEFINED, [item, float(index), items]))
    return result


def _array_reduce(items: JSArray, arguments: list[Value]) -> Value:
    """``reduce``: the function applied to a running result and each item in turn.

    Args:
        items: The array the method is called on.
        arguments: The function, and what to start with; without that, the first item.
            The function gets the result so far, the item, its place and the array.

    Returns:
        What the last call gave, or the start when there was no call.

    Raises:
        ExprError: If the first argument is no function, if there is neither an item nor
            a start, and as the function does.

    """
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
    """``slice``: the items from one place up to another.

    Args:
        items: The array the method is called on.
        arguments: The two places, the second one not included; the start and the end
            when left out.

    Returns:
        A new array, empty when the places are not in order.

    Raises:
        ExprError: As ``to_text`` does, for an argument that has to become a number.

    """
    start = place_in(argument(arguments, 0), len(items), 0)
    end = place_in(argument(arguments, 1), len(items), len(items))
    return JSArray(items[start:end])


def _array_some(items: JSArray, arguments: list[Value]) -> Value:
    """``some``: whether the function is true for an item, up to the first.

    Args:
        items: The array the method is called on.
        arguments: The function. It gets the item, its place and the array.

    Returns:
        True or false; false for an empty array.

    Raises:
        ExprError: If the first argument is no function, and as that function does.

    """
    callback = _callback(arguments)
    for index, item in enumerate(items):
        if is_true(callback(UNDEFINED, [item, float(index), items])):
            return True
    return False


def _array_to_string(items: JSArray, _arguments: list[Value]) -> Value:
    """``toString``: the items joined with commas.

    Args:
        items: The array the method is called on.

    Returns:
        The text. Null and undefined are written as nothing.

    Raises:
        ExprError: As ``to_text`` does, for an item.

    """
    return join_items(items, ",")


# ---------- strings ----------


def _string_at(text: str, arguments: list[Value]) -> Value:
    """``at``: the unit at a place, counted from the end when it is negative.

    Args:
        text: The text the method is called on.
        arguments: The place; 0 when left out.

    Returns:
        The unit, or undefined when there is none.

    Raises:
        ExprError: As ``to_text`` does, for an argument that has to become a number.

    """
    place = to_integer(to_number(argument(arguments, 0)))
    if place < 0:
        place += len(text)
    return text[int(place)] if 0 <= place < len(text) else UNDEFINED


def _string_char_at(text: str, arguments: list[Value]) -> Value:
    """``charAt``: the unit at a place, or no text when there is none.

    Args:
        text: The text the method is called on.
        arguments: The place; 0 when left out.

    Returns:
        The unit. A negative place has none.

    Raises:
        ExprError: As ``to_text`` does, for an argument that has to become a number.

    """
    place = to_integer(to_number(argument(arguments, 0)))
    return text[int(place)] if 0 <= place < len(text) else ""


def _string_char_code_at(text: str, arguments: list[Value]) -> Value:
    """``charCodeAt``: the unit's number at a place, or NaN when there is none.

    Args:
        text: The text the method is called on.
        arguments: The place; 0 when left out.

    Returns:
        The number, from 0 to 65535. A negative place has none.

    Raises:
        ExprError: As ``to_text`` does, for an argument that has to become a number.

    """
    place = to_integer(to_number(argument(arguments, 0)))
    return float(ord(text[int(place)])) if 0 <= place < len(text) else math.nan


def _string_ends_with(text: str, arguments: list[Value]) -> Value:
    """``endsWith``: whether the text up to a place ends with another.

    Args:
        text: The text the method is called on.
        arguments: The other text, and the place, which is not included; the end when
            left out.

    Returns:
        True or false.

    Raises:
        ExprError: As ``to_text`` does, for an argument.

    """
    wanted = to_text(argument(arguments, 0))
    end = _clamped(argument(arguments, 1), len(text), len(text))
    return text[:end].endswith(wanted)


def _string_includes(text: str, arguments: list[Value]) -> Value:
    """``includes``: whether another text is in this one, from a place on.

    Args:
        text: The text the method is called on.
        arguments: The other text, and the place; 0 when left out.

    Returns:
        True or false; true for an empty text.

    Raises:
        ExprError: As ``to_text`` does, for an argument.

    """
    wanted = to_text(argument(arguments, 0))
    return text.find(wanted, _clamped(argument(arguments, 1), len(text), 0)) >= 0


def _string_index_of(text: str, arguments: list[Value]) -> Value:
    """``indexOf``: where another text first is, from a place on, or -1.

    Args:
        text: The text the method is called on.
        arguments: The other text, and the place; 0 when left out.

    Returns:
        The place it starts at.

    Raises:
        ExprError: As ``to_text`` does, for an argument.

    """
    wanted = to_text(argument(arguments, 0))
    return float(text.find(wanted, _clamped(argument(arguments, 1), len(text), 0)))


def _string_last_index_of(text: str, arguments: list[Value]) -> Value:
    """``lastIndexOf``: where another text last starts, up to a place, or -1.

    Args:
        text: The text the method is called on.
        arguments: The other text, and the last place it may start at; anywhere when
            left out.

    Returns:
        The place it starts at.

    Raises:
        ExprError: As ``to_text`` does, for an argument.

    """
    wanted = to_text(argument(arguments, 0))
    place = to_number(argument(arguments, 1))
    # Not a number means anywhere, not 0 as in the other methods.
    limit = len(text) if math.isnan(place) else _clamped(place, len(text), 0)
    return float(text.rfind(wanted, 0, limit + len(wanted)))


def _string_slice(text: str, arguments: list[Value]) -> Value:
    """``slice``: the text from one place up to another, from the end if negative.

    Args:
        text: The text the method is called on.
        arguments: The two places, the second one not included; the start and the end
            when left out.

    Returns:
        The text, empty when the places are not in order.

    Raises:
        ExprError: As ``to_text`` does, for an argument that has to become a number.

    """
    start = place_in(argument(arguments, 0), len(text), 0)
    end = place_in(argument(arguments, 1), len(text), len(text))
    return text[start:end]


def _string_split(text: str, arguments: list[Value]) -> Value:
    """``split``: the pieces between a separator, or every unit for an empty one.

    Args:
        text: The text the method is called on.
        arguments: The separator, and the most pieces to give. Without a separator the
            whole text is the one piece.

    Returns:
        A new array of texts.

    Raises:
        ExprError: As ``to_text`` does, for an argument.

    """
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
    """``startsWith``: whether the text from a place on starts with another.

    Args:
        text: The text the method is called on.
        arguments: The other text, and the place; 0 when left out.

    Returns:
        True or false.

    Raises:
        ExprError: As ``to_text`` does, for an argument.

    """
    wanted = to_text(argument(arguments, 0))
    return text.startswith(wanted, _clamped(argument(arguments, 1), len(text), 0))


def _string_substring(text: str, arguments: list[Value]) -> Value:
    """``substring``: the text between two places, in either order.

    Args:
        text: The text the method is called on.
        arguments: The two places, the larger one not included. A negative one counts as
            0.

    Returns:
        The text.

    Raises:
        ExprError: As ``to_text`` does, for an argument that has to become a number.

    """
    start = _clamped(argument(arguments, 0), len(text), 0)
    end = _clamped(argument(arguments, 1), len(text), len(text))
    return text[min(start, end) : max(start, end)]


def _string_to_lower_case(text: str, _arguments: list[Value]) -> Value:
    """``toLowerCase``, on whole characters.

    Args:
        text: The text the method is called on.

    Returns:
        The text, which may have another length.

    """
    return to_units(from_units(text).lower())


def _string_to_upper_case(text: str, _arguments: list[Value]) -> Value:
    """``toUpperCase``, on whole characters.

    Args:
        text: The text the method is called on.

    Returns:
        The text, which may be longer: ``ß`` becomes ``SS``.

    """
    return to_units(from_units(text).upper())


def _string_to_string(text: str, _arguments: list[Value]) -> Value:
    """``toString``: the text itself.

    Args:
        text: The text the method is called on.

    Returns:
        The same text.

    """
    return text


def _string_trim(text: str, _arguments: list[Value]) -> Value:
    """``trim``: the text without the space around it.

    Args:
        text: The text the method is called on.

    Returns:
        The text. Space is what JavaScript counts as space.

    """
    return text.strip(WHITESPACE)


def _string_trim_end(text: str, _arguments: list[Value]) -> Value:
    """``trimEnd``: the text without the space after it.

    Args:
        text: The text the method is called on.

    Returns:
        The text. Space is what JavaScript counts as space.

    """
    return text.rstrip(WHITESPACE)


def _string_trim_start(text: str, _arguments: list[Value]) -> Value:
    """``trimStart``: the text without the space before it.

    Args:
        text: The text the method is called on.

    Returns:
        The text. Space is what JavaScript counts as space.

    """
    return text.lstrip(WHITESPACE)


# ---------- numbers ----------


def _number_to_exponential(x: float, arguments: list[Value]) -> Value:
    """``toExponential``: the number with an exponent and this many decimals.

    Args:
        x: The number the method is called on.
        arguments: How many decimals; as many as it takes when left out.

    Returns:
        The text, rounded as ``to_exponential`` says.

    Raises:
        ExprError: If there would be more than 100 decimals or fewer than 0, or as
            ``to_text`` does for the argument.

    """
    digits = argument(arguments, 0)
    if digits is UNDEFINED:
        return to_exponential(x, None)
    return to_exponential(x, to_integer(to_number(digits)))


def _number_to_fixed(x: float, arguments: list[Value]) -> Value:
    """``toFixed``: the number with this many decimals.

    Args:
        x: The number the method is called on.
        arguments: How many decimals; 0 when left out.

    Returns:
        The text, rounded as ``to_fixed`` says.

    Raises:
        ExprError: If there would be more than 100 decimals or fewer than 0, or as
            ``to_text`` does for the argument.

    """
    return to_fixed(x, to_integer(to_number(argument(arguments, 0))))


def _number_to_precision(x: float, arguments: list[Value]) -> Value:
    """``toPrecision``: the number with this many digits, or as it is without.

    Args:
        x: The number the method is called on.
        arguments: How many digits.

    Returns:
        The text, rounded as ``to_precision`` says.

    Raises:
        ExprError: If a finite number would have more than 100 digits or fewer than 1,
            or as ``to_text`` does for the argument.

    """
    precision = argument(arguments, 0)
    if precision is UNDEFINED:
        return number_to_text(x)
    return to_precision(x, to_integer(to_number(precision)))


def _number_to_string(x: float, arguments: list[Value]) -> Value:
    """``toString``: the number as text, in base 10 or another.

    Args:
        x: The number the method is called on.
        arguments: The base, 10 when left out.

    Returns:
        The text.

    Raises:
        ExprError: If the base is not from 2 to 36, or as ``to_text`` does for the
            argument.

    """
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
        _array_for_each,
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
    float,
    (
        _number_to_exponential,
        _number_to_fixed,
        _number_to_precision,
        _number_to_string,
    ),
)

ARRAY_METHODS.update(OWN_ARRAY_METHODS)
STRING_METHODS.update(OWN_STRING_METHODS)
NUMBER_METHODS.update(OWN_NUMBER_METHODS)
