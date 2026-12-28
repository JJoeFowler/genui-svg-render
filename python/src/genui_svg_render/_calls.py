"""Calls functions for an expression and charges for what they may walk or make."""

from __future__ import annotations

from genui_svg_render._budget import (
    CHARACTERS_PER_UNIT,
    Budget,
    spend,
)
from genui_svg_render._errors import ExprError, RefusalCode
from genui_svg_render._methods import (
    ARRAY_METHODS,
    STRING_METHODS,
)
from genui_svg_render._operators import charge_conversion, is_object
from genui_svg_render._text import split_code_points
from genui_svg_render._values import (
    UNDEFINED,
    JSArray,
    JSFunction,
    Value,
    logical_size,
    to_number,
)

_JOIN = ARRAY_METHODS["join"]
_FLAT_MAP = ARRAY_METHODS["flatMap"]

# The string methods that look for one text inside another.
_TEXT_SEARCHES = frozenset(
    STRING_METHODS[name] for name in ("includes", "indexOf", "lastIndexOf", "split")
)

# The methods that take one item or a part, at places they are given. Picking from a
# list walks none of it, so only what is picked is charged, after the call.
_PICKS = frozenset(
    [ARRAY_METHODS[name] for name in ("at", "slice")]
    + [
        STRING_METHODS[name]
        for name in ("at", "charAt", "charCodeAt", "slice", "substring")
    ]
)

# The array methods that call a function they are given, once per item.
_CALLS_BACK = frozenset(
    ARRAY_METHODS[name]
    for name in (
        "every",
        "filter",
        "find",
        "findIndex",
        "flatMap",
        "map",
        "reduce",
        "some",
    )
)

# At most how long a value that is not text can be as text, for each value it stands
# for.
_LONGEST_NUMBER = 24


def _call_cost(function: Value, this: Value, arguments: list[Value]) -> int:
    """Work out what a call may walk or build.

    Args:
        function: The function.
        this: What it is called on.
        arguments: What it is given.

    Returns:
        The size of everything it can reach. ``join`` can also write its separator after
        every item, and a text search can compare what it looks for at every place,
        which is counted at the rate of ``charge_scan``.

    """
    size = 1 if function in _PICKS else logical_size(this)
    size += sum(map(logical_size, arguments))
    first = arguments[0] if arguments else UNDEFINED
    if isinstance(first, str):
        first_length = len(first)
    else:
        first_length = _LONGEST_NUMBER * logical_size(first)
    if function is _JOIN and isinstance(this, JSArray):
        size += len(this) * (1 if first is UNDEFINED else first_length)
    if isinstance(this, str) and function in _TEXT_SEARCHES:
        size += len(this) * first_length // CHARACTERS_PER_UNIT
    return size


def call_function(
    budget: Budget, function: Value, this: Value, arguments: list[Value]
) -> Value:
    """Call a function that an expression reached.

    Args:
        budget: The drawing's budget, charged for what the call may walk before it runs
            and for what it returns after.
        function: The function.
        this: What it is called on.
        arguments: What it is given.

    Returns:
        What it returns.

    Raises:
        ExprError: If it is not a function, or whatever it raises.

    """
    if not isinstance(function, JSFunction):
        raise ExprError("Not a function", RefusalCode.BAD_TYPE)
    if arguments and function.properties.get("name") in ("Number", "String"):
        charge_conversion(budget, arguments[0])
    spend(budget, _call_cost(function, this, arguments))
    if function in _CALLS_BACK:
        arguments = _with_charged_callback(budget, function, arguments)
    result = function.run(this, arguments)
    if isinstance(result, str) or is_object(result):
        spend(budget, logical_size(result))
    return result


def charged_function(budget: Budget, function: JSFunction) -> JSFunction:
    """Make a function that a built-in calls for each item pay for each call.

    An arrow function already pays, step by step, and refuses what it must. A built-in
    does not: ``items.map(Math.max)`` also hands over ``items`` itself every time.

    Args:
        budget: The drawing's budget.
        function: The function the drawing gave.

    Returns:
        The same function, or one around it when it is a built-in.

    """
    if not function.is_built_in:
        return function
    # A built-in that is not variadic ignores what is past its own parameters.
    length = to_number(function.properties["length"])
    used = None if function.is_variadic else int(length)

    def run(_this: Value, given: list[Value]) -> Value:
        """Call the function as the drawing itself would.

        Args:
            _this: What the method calls the function on, which a built-in here never
                gets.
            given: What the method hands over: an item, its place and perhaps the array.

        Returns:
            What the function returned.

        """
        return call_function(budget, function, UNDEFINED, given[:used])

    return JSFunction(run)


def _with_charged_callback(
    budget: Budget, method: JSFunction, arguments: list[Value]
) -> list[Value]:
    """Make the function that a method calls for each item pay for each call.

    ``flatMap`` also copies every array it is given back, which is charged here.

    Args:
        budget: The drawing's budget.
        method: The array method.
        arguments: What it is given, the function first.

    Returns:
        The arguments to give it instead.

    """
    callback = arguments[0] if arguments else UNDEFINED
    if not isinstance(callback, JSFunction):
        return arguments
    paying = charged_function(budget, callback)
    if method is not _FLAT_MAP:
        return [paying, *arguments[1:]]

    def run(this: Value, given: list[Value]) -> Value:
        """Call the function and charge for the array it gives back.

        Args:
            this: What the method calls the function on.
            given: What the method hands over: an item, its place and the array.

        Returns:
            What the function returned.

        """
        result = paying.run(this, given)
        if isinstance(result, JSArray):
            spend(budget, len(result))
        return result

    return [JSFunction(run), *arguments[1:]]


def spread_items(budget: Budget, value: Value) -> list[Value]:
    """Give the items that ``...value`` stands for.

    Args:
        budget: The drawing's budget, charged for each.
        value: An array, or a text, whose items are its whole characters.

    Returns:
        The items.

    Raises:
        ExprError: If it is anything else, or the budget runs out.

    """
    if isinstance(value, JSArray):
        spend(budget, len(value))
        return list(value)
    if isinstance(value, str):
        spend(budget, len(value))
        return list(split_code_points(value))
    raise ExprError("Only arrays and strings can be spread", RefusalCode.BAD_TYPE)
