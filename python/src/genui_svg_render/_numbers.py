"""Numbers to text and text to numbers, as JavaScript does both.

Every number in a drawing is a double, a Python ``float``. Python and JavaScript agree
on the shortest digits that stand for one, but not on how to lay them out, on rounding a
half, or on which texts are numbers.
"""

import math
import re

from genui_svg_render._errors import native_error
from genui_svg_render._text import WHITESPACE

_DIGITS = "0123456789abcdefghijklmnopqrstuvwxyz"

# Past this, JavaScript writes a number with an exponent.
_FIXED_LIMIT = 1e21
# Whole numbers up to here have one double each, so their exact digits are the shortest.
_SAFE_INTEGER = 2.0**53

_MAX_FRACTION_DIGITS = 100
_MAX_RADIX = 36

# A decimal number: "12", "1.5", "1.", ".5", "3e-2". No underscores, "nan" or digits of
# other scripts, all of which Python's float() accepts.
_DECIMAL = r"(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
_WHOLE_NUMBER_TEXT = re.compile(rf"[+-]?(?:Infinity|{_DECIMAL})")
_PREFIXED_INTEGER = re.compile(r"0(?:[xX]([0-9a-fA-F]+)|[oO]([0-7]+)|[bB]([01]+))")


def number_to_text(x: float) -> str:
    """Write a number as JavaScript's ``String(x)`` does.

    Args:
        x: Any double.

    Returns:
        The shortest digits that read back as the same number: without a point when it
        is whole, with an exponent from 1e21 up and below 1e-6, and ``0`` for -0.

    """
    if math.isnan(x):
        return "NaN"
    if math.isinf(x):
        return "Infinity" if x > 0 else "-Infinity"
    if x.is_integer() and -_SAFE_INTEGER < x < _SAFE_INTEGER:
        return str(int(x))
    text = repr(x)
    if "e" not in text and not text.endswith(".0"):
        # Python writes a plain fraction from 1e-4 up, just as JavaScript does.
        return text
    sign = "-" if x < 0 else ""
    digits, point = _shortest_digits(abs(x))
    if point > 21 or point <= -6:
        fraction = f".{digits[1:]}" if len(digits) > 1 else ""
        return f"{sign}{digits[0]}{fraction}e{point - 1:+d}"
    if point <= 0:
        return f"{sign}0.{'0' * -point}{digits}"
    if len(digits) <= point:
        return f"{sign}{digits}{'0' * (point - len(digits))}"
    return f"{sign}{digits[:point]}.{digits[point:]}"


def _shortest_digits(x: float) -> tuple[str, int]:
    """Find the fewest digits that stand for a number.

    Args:
        x: A positive, finite number.

    Returns:
        The digits, with no zero at either end, and where the point goes: after that
        many of them, so 1.5 gives ``("15", 1)`` and 0.05 gives ``("5", -1)``.

    """
    mantissa, _, exponent = repr(x).partition("e")
    whole, _, fraction = mantissa.partition(".")
    point = len(whole) + (int(exponent) if exponent else 0)
    digits = whole + fraction
    stripped = digits.lstrip("0")
    return stripped.rstrip("0"), point - (len(digits) - len(stripped))


def to_fixed(x: float, digits: float) -> str:
    """Write a number with a fixed count of decimals: ``x.toFixed(digits)``.

    Args:
        x: Any double.
        digits: How many decimals, a whole number.

    Returns:
        The number rounded from its exact value, a true half away from zero, so 1.005
        gives ``1.00`` because its double is just below. From 1e21 up it is written as
        ``number_to_text`` does.

    Raises:
        ExprError: If ``digits`` is not from 0 to 100.

    """
    if not 0 <= digits <= _MAX_FRACTION_DIGITS:
        raise native_error("toFixed() digits argument must be between 0 and 100")
    if not abs(x) < _FIXED_LIMIT:
        return number_to_text(x)
    places = int(digits)
    numerator, denominator = abs(x).as_integer_ratio()
    scaled = _divide_half_up(numerator * 10**places, denominator)
    text = str(scaled).rjust(places + 1, "0")
    if places:
        text = f"{text[:-places]}.{text[-places:]}"
    return f"-{text}" if x < 0 else text


def _divide_half_up(numerator: int, denominator: int) -> int:
    """Divide two whole numbers, rounding to the nearest and a half up.

    Args:
        numerator: Zero or more.
        denominator: More than zero.

    Returns:
        The rounded quotient.

    """
    return (2 * numerator + denominator) // (2 * denominator)


def to_precision(x: float, precision: float) -> str:
    """Write a number with a count of significant digits: ``x.toPrecision(precision)``.

    Args:
        x: Any double.
        precision: How many digits, a whole number.

    Returns:
        The number rounded as in ``to_fixed``, with an exponent when that is below -6 or
        not below the precision.

    Raises:
        ExprError: If ``precision`` is not from 1 to 100, for a finite number.

    """
    if not math.isfinite(x):
        return number_to_text(x)
    if not 1 <= precision <= _MAX_FRACTION_DIGITS:
        raise native_error("toPrecision() argument must be between 1 and 100")
    count = int(precision)
    sign = "-" if x < 0 else ""
    if x == 0:
        digits, exponent = "0" * count, 0
    else:
        digits, exponent = _round_to_digits(abs(x), count)
    if exponent < -6 or exponent >= count:
        fraction = f".{digits[1:]}" if count > 1 else ""
        return f"{sign}{digits[0]}{fraction}e{exponent:+d}"
    if exponent == count - 1:
        return sign + digits
    if exponent >= 0:
        return f"{sign}{digits[: exponent + 1]}.{digits[exponent + 1 :]}"
    return f"{sign}0.{'0' * (-exponent - 1)}{digits}"


def to_exponential(x: float, digits: float | None) -> str:
    """Write a number with an exponent: ``x.toExponential(digits)``.

    With no count given, the digits are the fewest that still mean this number. The sign
    of the exponent is always written, as in ``1.5e+3``.

    Args:
        x: Any double.
        digits: How many digits after the point, a whole number, or None for as many as
            it takes.

    Returns:
        The number rounded as in ``to_fixed``.

    Raises:
        ExprError: If ``digits`` is not from 0 to 100, for a finite number.

    """
    if not math.isfinite(x):
        return number_to_text(x)
    if digits is not None and not 0 <= digits <= _MAX_FRACTION_DIGITS:
        raise native_error("toExponential() argument must be between 0 and 100")
    if x == 0:
        written, exponent = "0" * (int(digits or 0) + 1), 0
    elif digits is None:
        written, point = _shortest_digits(abs(x))
        exponent = point - 1
    else:
        written, exponent = _round_to_digits(abs(x), int(digits) + 1)
    sign = "-" if x < 0 else ""
    fraction = f".{written[1:]}" if len(written) > 1 else ""
    return f"{sign}{written[0]}{fraction}e{exponent:+d}"


# How many decimals ``toLocaleString`` shows at most.
_LOCAL_DECIMALS = 3


def to_english(x: float) -> str:
    """Write a number the way English does, as ``x.toLocaleString("en-US")``.

    It works on the shortest digits that mean the number, as text and whole numbers, and
    not by multiplying it: ``1.0005 * 1000`` is a little less than it should be and
    would round down.

    Args:
        x: Any double.

    Returns:
        It with a comma between thousands and at most three decimals, a half rounded
        away from zero.

    """
    if math.isnan(x):
        return "NaN"
    sign = "-" if math.copysign(1.0, x) < 0 else ""
    if math.isinf(x):
        return f"{sign}∞"
    # From the shortest digits that mean this number, as JavaScript rounds them.
    digits, point = _shortest_digits(abs(x)) if x else ("0", 1)
    whole = int(digits.ljust(max(point, 0), "0")[: max(point, 0)] or "0")
    decimals = ("0" * -point + digits[max(point, 0) :]).ljust(_LOCAL_DECIMALS + 1, "0")
    thousandths = whole * 10**_LOCAL_DECIMALS + int(decimals[:_LOCAL_DECIMALS])
    if decimals[_LOCAL_DECIMALS] >= "5":
        thousandths += 1
    whole, fraction = divmod(thousandths, 10**_LOCAL_DECIMALS)
    shown = f"{fraction:0{_LOCAL_DECIMALS}d}".rstrip("0")
    return f"{sign}{whole:,}" + (f".{shown}" if shown else "")


def _round_to_digits(x: float, count: int) -> tuple[str, int]:
    """Round a number to a count of significant digits.

    Args:
        x: A positive, finite number.
        count: How many digits, at least 1.

    Returns:
        Exactly that many digits, and the exponent of the first of them.

    """
    _, point = _shortest_digits(x)
    exponent = point - 1
    numerator, denominator = x.as_integer_ratio()
    # The shortest digits of a number just below 1e-7 can be "1e-7" itself, so the
    # exponent they suggest may be one too high.
    if _is_below_power_of_ten(numerator, denominator, exponent):
        exponent -= 1
    shift = count - 1 - exponent
    if shift >= 0:
        rounded = _divide_half_up(numerator * 10**shift, denominator)
    else:
        rounded = _divide_half_up(numerator, denominator * 10**-shift)
    digits = str(rounded)
    if len(digits) > count:  # 9.99 rounded up to 10.0
        return digits[:count], exponent + 1
    return digits, exponent


def _is_below_power_of_ten(numerator: int, denominator: int, exponent: int) -> bool:
    """Say whether a fraction is less than a power of ten.

    Args:
        numerator: The fraction's upper part, more than zero.
        denominator: Its lower part, more than zero.
        exponent: The power, which may be negative.

    Returns:
        Whether it is, worked out exactly.

    """
    if exponent >= 0:
        denominator *= 10**exponent
    else:
        numerator *= 10**-exponent
    return numerator < denominator


def to_radix(x: float, radix: int) -> str:
    """Write a number in another base: ``x.toString(radix)``.

    JavaScript leaves the digits of a fraction to each engine. These are V8's, as in
    ``DoubleToRadixStringView`` in Node.js v26.15.0: as many as it takes to tell the
    number from its neighbors.

    Args:
        x: Any double.
        radix: The base.

    Returns:
        The number, with lowercase letters for the digits past 9.

    Raises:
        ExprError: If the base is not from 2 to 36.

    """
    if not 2 <= radix <= _MAX_RADIX:
        raise native_error("toString() radix must be between 2 and 36")
    if radix == 10 or not math.isfinite(x):
        return number_to_text(x)
    size = abs(x)
    whole = math.floor(size)
    fraction = size - whole

    # Half the distance to the next double: a digit worth less than it says nothing.
    delta = max(0.5 * (math.nextafter(size, math.inf) - size), math.ulp(0.0))
    digits: list[int] = []
    if fraction >= delta:
        while True:
            fraction *= radix
            delta *= radix
            digit = int(fraction)
            digits.append(digit)
            fraction -= digit
            is_past_half = fraction > 0.5 or (fraction == 0.5 and digit & 1 == 1)
            if is_past_half and fraction + delta > 1:
                whole += _round_up(digits, radix)
                break
            if fraction < delta:
                break

    text = _whole_to_radix(whole, radix)
    if digits:
        text += "." + "".join(_DIGITS[digit] for digit in digits)
    return f"-{text}" if x < 0 else text


def _round_up(digits: list[int], radix: int) -> int:
    """Add one to the last digit of a fraction, carrying as far as needed.

    Args:
        digits: The fraction's digits, changed in place; those that wrapped to zero are
            dropped.
        radix: The base.

    Returns:
        What carries into the whole part, 0 or 1.

    """
    while digits:
        digit = digits.pop() + 1
        if digit < radix:
            digits.append(digit)
            return 0
    return 1


def _whole_to_radix(whole: int, radix: int) -> str:
    """Write a whole number in a base, with V8's digits for a large one.

    Args:
        whole: Zero or more.
        radix: The base.

    Returns:
        The digits. Past 2**53 V8 divides as doubles do and writes a zero for each digit
        it drops, so those are not the number's exact digits.

    """
    digits: list[str] = []
    value = float(whole)
    while value / radix >= _SAFE_INTEGER:
        value /= radix
        digits.append("0")
    while True:
        remainder = math.fmod(value, radix)
        digits.append(_DIGITS[int(remainder)])
        value = (value - remainder) / radix
        if value <= 0:
            return "".join(reversed(digits))


def text_to_number(text: str) -> float:
    """Read a whole text as a number: ``Number(text)``.

    Args:
        text: The text; space around it does not matter.

    Returns:
        The number, 0 for no text at all, or NaN when any of it is not part of a number.

    """
    trimmed = text.strip(WHITESPACE)
    if not trimmed:
        return 0.0
    if _WHOLE_NUMBER_TEXT.fullmatch(trimmed):
        return float(trimmed)
    prefixed = _PREFIXED_INTEGER.fullmatch(trimmed)
    if prefixed is None:
        return math.nan
    hexadecimal, octal, binary = prefixed.groups()
    if hexadecimal:
        return _whole_to_double(int(hexadecimal, 16))
    if octal:
        return _whole_to_double(int(octal, 8))
    return _whole_to_double(int(binary, 2))


def _whole_to_double(whole: int) -> float:
    """Give the double nearest a whole number.

    Args:
        whole: Zero or more, of any size.

    Returns:
        The double; Infinity when it is too large, where ``float`` would raise.

    """
    try:
        return float(whole)
    except OverflowError:
        return math.inf


def parse_float(text: str) -> float:
    """Read the number a text starts with: ``parseFloat(text)``.

    Args:
        text: The text; space before the number does not matter.

    Returns:
        The number, or NaN when it does not start with one.

    """
    match = _WHOLE_NUMBER_TEXT.match(text.lstrip(WHITESPACE))
    return float(match.group()) if match else math.nan


def parse_int(text: str, radix: int) -> float:
    """Read the whole number a text starts with: ``parseInt(text, radix)``.

    Args:
        text: The text; space before the number does not matter.
        radix: The base; 0 means 16 after ``0x`` and otherwise 10.

    Returns:
        The number, or NaN when there is no digit or no such base.

    """
    rest = text.lstrip(WHITESPACE)
    is_negative = rest.startswith("-")
    if rest.startswith(("+", "-")):
        rest = rest[1:]
    if radix in (0, 16) and rest[:2] in ("0x", "0X"):
        rest = rest[2:]
        radix = 16
    radix = radix or 10
    if not 2 <= radix <= _MAX_RADIX:
        return math.nan

    allowed = _DIGITS[:radix] + _DIGITS[10:radix].upper()
    digits = rest[: len(rest) - len(rest.lstrip(allowed))]
    if not digits:
        return math.nan
    if radix == 10:
        value = float(digits)
    elif radix & (radix - 1) == 0:
        # A base that is a power of two: exact, and with no limit on the length.
        value = _whole_to_double(int(digits, radix))
    else:
        value = _read_in_parts(digits, radix)
    return -value if is_negative else value


def _read_in_parts(digits: str, radix: int) -> float:
    """Read digits in a base that is neither 10 nor a power of two, as V8 does.

    V8 reads as many digits as fit in 32 bits at a time and adds the parts up as
    doubles, so a long number is rounded more than once.

    Args:
        digits: The digits, at least one.
        radix: The base.

    Returns:
        The number.

    """
    # Zeros at the front would move where the parts begin, and with it the rounding.
    digits = digits.lstrip("0")
    value = 0.0
    limit = 0xFFFFFFFF // 36
    position = 0
    while position < len(digits):
        part, multiplier = 0, 1
        while position < len(digits) and multiplier * radix <= limit:
            part = part * radix + int(digits[position], radix)
            multiplier *= radix
            position += 1
        value = value * multiplier + part
    return value


def to_integer(x: float) -> float:
    """Drop a number's fraction, for a position or a count.

    Args:
        x: Any number.

    Returns:
        The whole number toward zero; 0 for NaN; an infinity as it is.

    """
    if math.isnan(x):
        return 0.0
    return x if math.isinf(x) else float(math.trunc(x))


def to_uint32(x: float) -> int:
    """Wrap a number into 32 unsigned bits, as JavaScript's bit functions do.

    Args:
        x: Any number.

    Returns:
        Its whole part modulo 2**32; 0 for NaN and the infinities.

    """
    return math.trunc(x) % 0x100000000 if math.isfinite(x) else 0


def to_int32(x: float) -> int:
    """Wrap a number into 32 signed bits.

    Args:
        x: Any number.

    Returns:
        As ``to_uint32``, with the upper half as negative numbers.

    """
    value = to_uint32(x)
    return value - 0x100000000 if value >= 0x80000000 else value
