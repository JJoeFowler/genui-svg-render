"""``**`` and ``Math.pow``, worked out with nothing but ``+``, ``-``, ``*`` and ``/``.

JavaScript leaves the last digit of a power to the engine, and V8 leaves it to the
computer's C library, so the same drawing could differ between two computers and between
this package and the TypeScript one. The four basic operations give the same double
everywhere, and so does what is built from them. Both packages take exactly the steps
below, in the same order.

A number here is a pair of doubles, a high part and a low part that holds what the high
one had no room for: about 30 decimal digits together. A power worked out in pairs is
rounded once, at the end, so it is nearly always the double closest to the true value.
"""

import math

# A number as the exact sum of two doubles, the larger one first.
type _Pair = tuple[float, float]

# Splits a double into two halves of 26 bits when it is multiplied by this.
_SPLITTER = 134_217_729.0

# The natural logarithm of 2.
_LN2: _Pair = (0.6931471805599453, 2.3190468138462996e-17)

# Whole powers up to this are worked out by multiplying.
_LARGEST_MULTIPLIED = 64

# A power whose natural logarithm is past this is past the largest double, and one whose
# logarithm is below minus this is below the smallest one. Both are so from about 745
# on, so nothing that a double can hold is lost.
_LARGEST_EXPONENT = 1100

# Past this power of two, ``_scale`` gives infinity or 0 without working anything out. A
# double goes from 2 ** -1075, which rounds to 0, to 2 ** 1024. The number that is
# scaled can itself be as large as 2 ** 32 or as small as 2 ** -32, for
# ``_LARGEST_MULTIPLIED`` factors of up to the square root of 2, so the power alone is
# out of range only beyond 1107.
_LARGEST_SCALE = 1120

# The smallest double above 0, and the smallest one that still has all its digits.
_SMALLEST = 5e-324
_SMALLEST_WHOLE = 2.2250738585072014e-308

# How many terms each series has. The next one would change nothing in the first 80
# bits.
_LOG_TERMS = 17
_EXP_TERMS = 13

# How often the argument of an exponential is halved to make it small.
_HALVINGS = 4

# An exponent times a logarithm this small leaves 1.
_NOTHING = 1e-20


def _exact_sum(a: float, b: float) -> _Pair:
    """Add two doubles exactly.

    Args:
        a: Any finite double.
        b: Another.

    Returns:
        The sum.

    """
    total = a + b
    part = total - a
    return total, a - (total - part) + (b - part)


def _exact_product(a: float, b: float) -> _Pair:
    """Multiply two doubles exactly.

    A product of two doubles needs up to twice their digits. Each factor is split into
    two halves (Dekker's method), whose products are exact, and what the rounded product
    leaves out is worked out from those. Python 3.12 has no function for it, and the
    TypeScript package has to do the same steps.

    Args:
        a: A double whose product with ``_SPLITTER`` is finite.
        b: Another.

    Returns:
        The product.

    """
    product = a * b
    wide_a = _SPLITTER * a
    wide_b = _SPLITTER * b
    high_a = wide_a - (wide_a - a)
    high_b = wide_b - (wide_b - b)
    low_a = a - high_a
    low_b = b - high_b
    low = low_a * low_b - (product - high_a * high_b - low_a * high_b - high_a * low_b)
    return product, low


def _add(a: _Pair, b: _Pair) -> _Pair:
    """Add two pairs.

    Args:
        a: A pair.
        b: Another.

    Returns:
        Their sum, rounded to a pair.

    """
    high, low = _exact_sum(a[0], b[0])
    return _exact_sum(high, low + a[1] + b[1])


def _multiply(a: _Pair, b: _Pair) -> _Pair:
    """Multiply two pairs.

    Args:
        a: A pair.
        b: Another.

    Returns:
        Their product, rounded to a pair.

    """
    high, low = _exact_product(a[0], b[0])
    return _exact_sum(high, low + (a[0] * b[1] + a[1] * b[0]))


def _divide(a: _Pair, b: _Pair) -> _Pair:
    """Divide two pairs.

    Args:
        a: A pair.
        b: A pair that is not zero.

    Returns:
        Their quotient, rounded to a pair.

    """
    first = a[0] / b[0]
    taken = _multiply(b, (first, 0.0))
    rest = _add(a, (-taken[0], -taken[1]))
    return _exact_sum(first, rest[0] / b[0])


def _scale(x: _Pair, exponent: int) -> float:
    """Multiply a pair by a power of two, rounded to one double as if only once.

    What is out of range is decided by the product and not by the power alone: a
    fraction to the power of 58 can be a hundred million, and then a product with
    2 ** -1102 is still a number above 0.

    The high part of a pair is the pair rounded to a double. Below ``_SMALLEST_WHOLE`` a
    double has fewer digits, so there it is rounded again. That goes wrong only when the
    high part lies exactly in the middle between two of those: then the multiplication
    picks the even one, although the low part says on which side of the middle the
    number is. So that case is looked for, and the result moved to the other neighbor
    when the low part points there.

    Args:
        x: A positive pair from 2 ** -32 to 2 ** 32.
        exponent: The power.

    Returns:
        The product; infinity or 0 when it is out of a double's range.

    """
    if exponent > _LARGEST_SCALE:
        return math.inf
    if exponent < -_LARGEST_SCALE:
        return 0.0
    # Two steps, as the power alone may be out of range. The first is exact: it stays
    # above 2 ** -953, where a double still has all its digits.
    half = -200 if exponent < 0 else 200
    high, low = x
    exact = high * 2.0 ** (exponent - half)
    result = exact * 2.0**half
    if result >= _SMALLEST_WHOLE:
        return result

    # Exact as well: what the last multiplication rounded off, still without the second
    # step. Half of _SMALLEST is no double, but 2 ** 200 times that is one.
    rest = exact - result * 2.0**-half
    is_middle = abs(rest) == _SMALLEST * 2.0 ** (-half - 1)
    if is_middle and low != 0 and (rest > 0) == (low > 0):
        return result + math.copysign(_SMALLEST, rest)
    return result


def _normalize(x: float) -> tuple[float, int]:
    """Write a number as a fraction near 1 and a power of two.

    Args:
        x: A positive, finite double.

    Returns:
        The fraction, from about 0.7 to 1.4, and the exponent.

    """
    half, exponent = math.frexp(x)
    fraction = 2 * half
    return (half, exponent) if fraction > math.sqrt(2) else (fraction, exponent - 1)


def _multiplied(base: _Pair, exponent: int) -> _Pair:
    """Raise a pair to a whole power by multiplying.

    Args:
        base: A number near 1.
        exponent: A whole number from 1 to ``_LARGEST_MULTIPLIED``.

    Returns:
        The power.

    """
    result: _Pair = (1.0, 0.0)
    factor = base
    while exponent > 0:
        if exponent % 2 == 1:
            result = _multiply(result, factor)
        factor = _multiply(factor, factor)
        exponent //= 2
    return result


# 1/35, 1/33, … 1/3, 1, which the series of a logarithm multiplies by.
_LOG_FACTORS = tuple(
    _divide((1.0, 0.0), (2.0 * term + 1, 0.0)) for term in range(_LOG_TERMS, -1, -1)
)

# 1/13!, 1/12!, … 1, 1, which the series of an exponential multiplies by.
_EXP_FACTORS = tuple(
    _divide((1.0, 0.0), (float(math.factorial(term)), 0.0))
    for term in range(_EXP_TERMS, -1, -1)
)


def _series(factors: tuple[_Pair, ...], x: _Pair) -> _Pair:
    """Add up powers: ``factors[0] * x**n + … + factors[n - 1] * x + factors[n]``.

    Horner's method: start with the first factor, multiply by ``x``, add the next one,
    and so on. Every step is done with pairs, so the sum has about twice the digits of a
    double.

    Args:
        factors: The factors, that of the highest power first.
        x: A small number.

    Returns:
        The sum.

    """
    x_high, x_low = x
    wide = _SPLITTER * x_high
    x_upper = wide - (wide - x_high)
    x_lower = x_high - x_upper
    high = low = 0.0
    for factor_high, factor_low in factors:
        # This is _add(_multiply((high, low), x), factor), written out: nearly all the
        # time of a power goes into this loop, and the calls would take most of it.
        product = high * x_high
        wide = _SPLITTER * high
        upper = wide - (wide - high)
        lower = high - upper
        rest = lower * x_lower - (
            product - upper * x_upper - lower * x_upper - upper * x_lower
        )
        rest += high * x_low + low * x_high
        high = product + rest
        part = high - product
        low = product - (high - part) + (rest - part)
        total = high + factor_high
        part = total - high
        rest = high - (total - part) + (factor_high - part) + low + factor_low
        high = total + rest
        part = high - total
        low = total - (high - part) + (rest - part)
    return high, low


def _logarithm(x: float) -> _Pair:
    """Take the natural logarithm.

    Args:
        x: A positive, finite double.

    Returns:
        The logarithm.

    """
    fraction, exponent = _normalize(x)
    # log(f) is 2 * (s + s^3/3 + s^5/5 + …) with s = (f - 1) / (f + 1).
    s = _divide(_exact_sum(fraction, -1.0), _exact_sum(fraction, 1.0))
    total = _series(_LOG_FACTORS, _multiply(s, s))
    log_of_fraction = _multiply(_multiply(total, s), (2.0, 0.0))
    return _add(_multiply(_LN2, (float(exponent), 0.0)), log_of_fraction)


def _exponential(x: _Pair) -> float:
    """Raise e to a power.

    Args:
        x: The power, whose size is below ``_LARGEST_EXPONENT``.

    Returns:
        The result.

    """
    twos = math.floor(x[0] / _LN2[0] + 0.5)
    rest = _add(x, _multiply(_LN2, (float(-twos), 0.0)))
    small = 2.0**-_HALVINGS
    # exp(x) is 1 + x + x^2/2! + x^3/3! + …
    total = _series(_EXP_FACTORS, (rest[0] * small, rest[1] * small))
    for _ in range(_HALVINGS):
        total = _multiply(total, total)
    return _scale(total, twos)


def is_multiplied(exponent: float) -> bool:
    """Say whether a power is only multiplied out, which takes a few products.

    Args:
        exponent: The exponent.

    Returns:
        True for a whole number up to ``_LARGEST_MULTIPLIED``, and for a negative one
        down to the same size.

    """
    return exponent.is_integer() and abs(exponent) <= _LARGEST_MULTIPLIED


def _positive_power(base: float, exponent: float) -> float:
    """Raise a positive, finite number to a power.

    A small whole power is multiplied out, which is quick and nearly exact. Any other is
    ``e`` to the power of ``exponent * log(base)``, worked out with pairs because an
    error in the logarithm grows with the exponent. A result far out of range is told
    from the logarithm alone. A negative whole power is one divided by the positive one.

    Args:
        base: The number.
        exponent: Any finite number but 0.

    Returns:
        The power.

    """
    if is_multiplied(exponent):
        count = int(abs(exponent))
        fraction, twos = _normalize(base)
        result = _multiplied((fraction, 0.0), count)
        if exponent > 0:
            return _scale(result, twos * count)
        return _scale(_divide((1.0, 0.0), result), -twos * count)
    log = _logarithm(base)
    # Far out of range, and perhaps too large to be split into halves.
    reach = log[0] * exponent
    if reach > _LARGEST_EXPONENT:
        return math.inf
    if reach < -_LARGEST_EXPONENT:
        return 0.0
    # Its product may lose its low part.
    if abs(reach) < _NOTHING:
        return 1.0
    return _exponential(_multiply(log, (exponent, 0.0)))


def power(base: float, exponent: float) -> float:
    """Raise a number to a power, as ``**`` and ``Math.pow`` do.

    JavaScript leaves the last digit to the computer's own C library, so the same
    drawing could come out differently on two computers. Here both packages do the same
    steps with plain arithmetic, whose result is fixed everywhere.

    The special cases come first, in V8's order: a power of 0, NaN, the powers 2, 0.5
    and 1, then infinite and zero values. A negative base has a result only for a whole
    exponent, and an odd one keeps the sign.

    Args:
        base: Any number.
        exponent: Any number.

    Returns:
        The power; NaN where there is none, never an error. Unlike in Python, a base of
        1 or -1 with an infinite exponent gives NaN.

    """
    if exponent == 0:
        return 1.0
    if math.isnan(base) or math.isnan(exponent):
        return math.nan
    # V8 takes these without its power function, too.
    if exponent == 2:
        return base * base
    if exponent == 0.5:
        if base < 0:
            return math.inf if math.isinf(base) else math.nan
        return math.sqrt(base + 0.0)
    if exponent == 1:
        return base

    size = abs(base)
    if math.isinf(exponent):
        if size == 1:
            return math.nan
        return math.inf if (size > 1) == (exponent > 0) else 0.0
    is_negative = math.copysign(1.0, base) < 0
    is_odd = abs(math.fmod(exponent, 2.0)) == 1.0
    if size == 0 or math.isinf(size):
        result = math.inf if (size == 0) == (exponent < 0) else 0.0
    elif is_negative and not exponent.is_integer():
        return math.nan
    else:
        result = _positive_power(size, exponent)
    return -result if is_negative and is_odd else result
