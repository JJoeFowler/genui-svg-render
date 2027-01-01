"""What the binary operators do, and what each use of one costs."""

from __future__ import annotations

import math
import operator
from collections.abc import Callable

from genui_svg_render._budget import (
    Budget,
    charge_scan,
    spend,
)
from genui_svg_render._errors import ExprError, RefusalCode
from genui_svg_render._numbers import to_int32
from genui_svg_render._power import power
from genui_svg_render._values import (
    JSArray,
    JSNamespace,
    JSObject,
    Value,
    add,
    is_less,
    is_loosely_equal,
    is_strictly_equal,
    is_text_of_function,
    logical_size,
    to_number,
)


def _divide(a: float, b: float) -> float:
    """Divide as JavaScript does, where zero is no error.

    Args:
        a: The number to divide.
        b: The number to divide by.

    Returns:
        The result: an infinity for a number divided by zero, with the sign the two give
        together, and NaN for zero by zero.

    """
    if b != 0:
        return a / b
    if a == 0 or math.isnan(a):
        return math.nan
    return math.copysign(math.inf, a) * math.copysign(1.0, b)


def _remainder(a: float, b: float) -> float:
    """Give the remainder of a division, with the sign of ``a``.

    Args:
        a: The number to divide.
        b: The number to divide by.

    Returns:
        The remainder, -0 included; NaN when ``b`` is zero or ``a`` is infinite.

    """
    if b == 0 or math.isinf(a):
        return math.nan
    return math.fmod(a, b)


# What each operator that only takes numbers does with them.
_ARITHMETIC: dict[str, Callable[[float, float], float]] = {
    "-": operator.sub,
    "*": operator.mul,
    "/": _divide,
    "%": _remainder,
    "**": power,
    "&": lambda a, b: float(to_int32(a) & to_int32(b)),
    "|": lambda a, b: float(to_int32(a) | to_int32(b)),
    "^": lambda a, b: float(to_int32(a) ^ to_int32(b)),
}

_COMPARISONS: dict[str, Callable[[Value, Value], bool]] = {
    "<": is_less,
    ">": lambda a, b: is_less(b, a),
    "<=": lambda a, b: is_less(a, b, or_equal=True),
    ">=": lambda a, b: is_less(b, a, or_equal=True),
    "==": is_loosely_equal,
    "!=": lambda a, b: not is_loosely_equal(a, b),
    "===": is_strictly_equal,
    "!==": lambda a, b: not is_strictly_equal(a, b),
}

# What each operator does when both operands are numbers already, which is nearly
# always. Nothing is converted and no text is read, so there is nothing to charge.
ON_NUMBERS: dict[str, Callable[[float, float], Value]] = {
    "+": operator.add,
    **_ARITHMETIC,
    "<": operator.lt,
    ">": operator.gt,
    "<=": operator.le,
    ">=": operator.ge,
    "==": operator.eq,
    "!=": operator.ne,
    "===": operator.eq,
    "!==": operator.ne,
}


def apply_operator(name: str, a: Value, b: Value) -> Value:
    """Apply a binary operator to any two values.

    Args:
        name: The operator; not ``&&``, ``||`` or ``??``, which may leave out ``b``.
        a: The left operand.
        b: The right operand.

    Returns:
        The result.

    """
    if name == "+":
        return add(a, b)
    compare = _COMPARISONS.get(name)
    if compare is not None:
        return compare(a, b)
    return _ARITHMETIC[name](to_number(a), to_number(b))


def is_object(value: Value) -> bool:
    """Say whether a value is an array or object, which costs its size to convert.

    Args:
        value: Any value.

    Returns:
        Whether it is; false for a function and for null.

    """
    return isinstance(value, JSArray | JSObject | JSNamespace)


def charge_conversion(budget: Budget, value: Value) -> None:
    """Charge for turning a value into text or a number, before it happens.

    Args:
        budget: The drawing's budget.
        value: The value: an array becomes text by joining all it holds, so it costs
            its logical size. The rest costs nothing here.

    Raises:
        ExprError: If the budget runs out, or the value is a function or an array that
            holds one. Its text would be that function's source, which means nothing in
            a drawing.

    """
    if is_object(value):
        spend(budget, logical_size(value, budget))
    if is_text_of_function(value):
        raise ExprError("A function has no text or number", RefusalCode.BAD_TYPE)


def charge_operands(budget: Budget, name: str, a: Value, b: Value) -> None:
    """Charge for what an operator does to its operands, before it does.

    Args:
        budget: The drawing's budget.
        name: The operator. ``===`` converts nothing, and ``+`` is charged for the text
            it makes instead of the text it reads.
        a: The left operand.
        b: The right operand.

    Raises:
        ExprError: If the budget runs out.

    """
    if name not in ("===", "!=="):
        charge_conversion(budget, a)
        charge_conversion(budget, b)
    if name == "+":
        return
    if isinstance(a, str) and isinstance(b, str) and name in _COMPARISONS:
        # Compared as text, up to the end of the shorter one.
        charge_scan(budget, min(len(a), len(b)))
        return
    for value in (a, b):
        if isinstance(value, str):
            charge_scan(budget, len(value))
