"""What the slow calculations cost in steps, besides the step of each call or operator.

Steps stand for time, so what takes as long as several steps has to cost several. A
power takes the library about eight times as long as a product, since it is worked out
with plain arithmetic to give the same last digit everywhere, and the same goes for most
functions of ``Math`` in this package. The prices are fixed, the same in both packages,
and the larger of what the two measured: a drawing has to cost the same in both,
whichever of them is the slower one.

They are charged before the calculation runs, and also when a method such as ``map`` or
``sort`` is given the function itself and calls it for each item.
"""

from __future__ import annotations

from genui_svg_render._power import is_multiplied
from genui_svg_render._values import Value

# For a power that is worked out with a logarithm, and for the sine, cosine or tangent
# of an angle past _LARGEST_QUICK_ANGLE.
SLOWEST_COST = 8

# For reading a number from a text, as ``parseFloat`` does, and for writing one as JSON.
NUMBER_TEXT_COST = 3

# For the functions of ``Math`` that add up a series.
_SERIES_COST = 1

# Up to here an angle is brought into the first quarter of a turn by subtraction. Past
# about 2**19 quarter turns that takes hundreds of digits of pi, which is ten times the
# work.
_LARGEST_QUICK_ANGLE = 823_549.0


def power_steps(exponent: Value) -> int:
    """Say what a power costs in steps besides that of its operator or call.

    A square, a root and the other small whole powers are only a few products, as real
    drawings have them by the thousand, and cost nothing more.

    Args:
        exponent: The exponent as the drawing gave it. Anything but a number is
            converted later, and until then counts as slow.

    Returns:
        ``SLOWEST_COST``, or 0 for a power that is quick.

    """
    is_quick = isinstance(exponent, float) and (
        exponent == 0.5 or is_multiplied(exponent)
    )
    return 0 if is_quick else SLOWEST_COST


def price_of_power(arguments: list[Value]) -> int:
    """Say what ``Math.pow`` costs in steps besides its call.

    Args:
        arguments: The base and the exponent, not yet converted.

    Returns:
        As ``power_steps``. Without an exponent it counts as slow.

    """
    return power_steps(arguments[1]) if len(arguments) > 1 else SLOWEST_COST


def price_of_angle(arguments: list[Value]) -> int:
    """Say what a sine, cosine or tangent costs in steps besides its call.

    Args:
        arguments: The angle, not yet converted. One that is missing or no number counts
            as a large one.

    Returns:
        The steps.

    """
    angle = arguments[0] if arguments else None
    is_quick = isinstance(angle, float) and abs(angle) <= _LARGEST_QUICK_ANGLE
    return _SERIES_COST if is_quick else SLOWEST_COST


def price_of_series(_arguments: list[Value]) -> int:
    """Say what the other functions that add up a series cost besides the call.

    Returns:
        The steps, the same for any number.

    """
    return _SERIES_COST


def price_of_reading(_arguments: list[Value]) -> int:
    """Say what ``parseInt`` and ``parseFloat`` cost in steps besides the call.

    Returns:
        The steps. The length of a long text is charged as its size.

    """
    return NUMBER_TEXT_COST
