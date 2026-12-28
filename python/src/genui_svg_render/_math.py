"""JavaScript's ``Math`` functions, giving the same last digit as V8.

Python's ``math`` uses whatever the computer's C library does, and its last digit often
differs from V8's: for ``sinh`` in about one value in four. A drawing writes those
digits into its SVG, so the functions here follow V8's own formulas instead, step by
step, because in floating point the order of the steps decides the last digit.

They are ported from ``deps/v8/src/base/ieee754.cc`` in Node.js v26.15.0 (V8
14.6.202.34), which is adapted from Sun's fdlibm::

    Copyright (C) 1993 by Sun Microsystems, Inc. All rights reserved.
    Developed at SunSoft, a Sun Microsystems, Inc. business.
    Permission to use, copy, modify, and distribute this
    software is freely granted, provided that this notice
    is preserved.

The names ``hx``, ``ix``, ``hi``, ``lo``, ``k`` and the like are the original's, so the
two can be read side by side. "High word" is the upper 32 bits of a double: its sign,
exponent and first 20 bits of the fraction.

One thing differs from the original on purpose: where it takes a number apart into
pieces of 24 bits to work out a large angle's remainder, these use Python's whole
numbers of any size. The pieces come out the same.

``power`` uses the computer's C library, because V8 does too. Its last digit can differ
between computers, in about one value in ten thousand.

Chrome is built with another ``sin`` and ``cos`` than Node.js, so those two can differ
in the last digit between JavaScript programs as well. These match Node.js.
"""

import math
import struct

_DOUBLE = struct.Struct(">d")
_WORDS = struct.Struct(">II")
_INTEGER = struct.Struct(">Q")
_SINGLE = struct.Struct(">f")

_NAN = math.nan
_INFINITY = math.inf
_SMALLEST_NORMAL = 2.0**-1022

_PI_OVER_4 = 7.85398163397448278999e-01
_PI_OVER_4_TAIL = 3.06161699786838301793e-17
_PI_OVER_2 = 1.57079632679489655800e00
_PI_OVER_2_TAIL = 6.12323399573676603587e-17
_PI_TAIL = 1.2246467991473531772e-16

_LN2 = 6.93147180559945286227e-01
_LN2_HIGH = 6.93147180369123816490e-01
_LN2_LOW = 1.90821492927058770002e-10
_INVERSE_LN2 = 1.44269504088896338700e00


def _words(x: float) -> tuple[int, int]:
    """Split a double into its high and low 32-bit words.

    Args:
        x: Any double.

    Returns:
        Both words, unsigned.

    """
    high, low = _WORDS.unpack(_DOUBLE.pack(x))
    return high, low


def _from_words(high: int, low: int) -> float:
    """Build a double from its two words, the opposite of ``_words``.

    Args:
        high: The upper 32 bits, unsigned.
        low: The lower 32 bits, unsigned.

    Returns:
        The double.

    """
    (value,) = _DOUBLE.unpack(_WORDS.pack(high, low))
    return float(value)


def _magnitude_word(x: float) -> int:
    """Give the high word of ``|x|``, the original's ``ix``.

    Args:
        x: Any double.

    Returns:
        The high word without its sign bit, which orders doubles by size.

    """
    return _words(x)[0] & 0x7FFFFFFF


def _truncated(x: float) -> float:
    """Clear the low word, leaving a double that can be multiplied exactly.

    Args:
        x: Any double.

    Returns:
        ``x`` with its lower 32 bits zero.

    """
    return _from_words(_words(x)[0], 0)


# ---------- sin, cos and tan ----------

# pi/2 in three pieces of 33 bits, each with what is left after it.
_PIO2_1 = 1.57079632673412561417e00
_PIO2_1T = 6.07710050650619224932e-11
_PIO2_2 = 6.07710050630396597660e-11
_PIO2_2T = 2.02226624879595063154e-21
_PIO2_3 = 2.02226624871116645580e-21
_PIO2_3T = 8.47842766036889956997e-32
_TWO_OVER_PI = 6.36619772367581382433e-01

# The first 1,584 bits of 2/pi after its point.
_TWO_OVER_PI_BITS = int(
    "A2F9836E4E441529FC2757D1F534DDC0DB6295993C439041FE5163ABDEBBC561B7246E3A"
    "424DD2E006492EEA09D1921CFE1DEB1CB129A73EE88235F52EBB4484E99C7026B45F7E41"
    "3991D639835339F49C845F8BBDF9283B1FF897FFDE05980FEF2F118B5A0A6D1F6D367ECF"
    "27CB09B74F463F669E5FEA2D7527BAC7EBE5F17B3D0739F78A5292EA6BFB5FB11F8D5D08"
    "56033046FC7B6BABF0CFBC209AF4361DA9E391615EE61B086599855F14A068408DFFD880"
    "4D73273106061556CA73A8C960E27BC08C6B",
    16,
)
_TWO_OVER_PI_PIECES = 66

# pi/2 in five pieces of 24 bits.
_PIO2_PIECES = (
    1.57079625129699707031e00,
    7.54978941586159635335e-08,
    5.39030252995776476554e-15,
    3.28200341580791294123e-22,
    1.27065575308067607349e-29,
)
_PIECE = 0xFFFFFF


def _reduce_large_angle(size: float) -> tuple[int, float, float]:
    """Take away the multiples of pi/2 from a large angle: ``__kernel_rem_pio2``.

    Multiplying by 2/pi gives the count of quarter turns before the point and what is
    left after it. Only the bits of 2/pi that can matter are used: the ones before them
    make whole turns, and the ones after are too small.

    Args:
        size: An angle of more than 2**19 * pi/2.

    Returns:
        As ``_reduce_angle``.

    """
    fraction, exponent = math.frexp(size)
    e0 = exponent - 24
    digits = int(fraction * 2.0**53) << 19
    x = [digits >> 48, digits >> 24 & _PIECE, digits & _PIECE]
    while x[-1] == 0:
        x.pop()
    jv = max(int((e0 - 3) / 24), 0)
    first = jv - len(x) + 1

    def two_over_pi(j: int) -> int:
        """Give one 24-bit piece of 2/pi, or 0 before its first.

        Args:
            j: Which piece, from 0 for the first one needed.

        Returns:
            The piece, 24 bits of it.

        """
        if first + j < 0:
            return 0
        place = _TWO_OVER_PI_PIECES - 1 - first - j
        return _TWO_OVER_PI_BITS >> (24 * place) & _PIECE

    jk = len(_PIO2_PIECES) - 1
    jz = jk
    while True:
        product = 0
        for i in range(jz + 1):
            terms = (x[j] * two_over_pi(len(x) - 1 + i - j) for j in range(len(x)))
            product = (product << 24) + sum(terms)
        point = 24 * jz - (e0 - 24 * (jv + 1))
        n = product >> point
        left = product & ((1 << point) - 1)
        is_past_half = left >> (point - 1) == 1
        if is_past_half:
            n += 1
            left = (1 << point) - left
        if left >> (24 * jk):
            break
        # So close to a multiple of pi/2 that the first bits cancelled: use more of
        # them.
        k = 1
        while left >> (24 * (jk - k)) & _PIECE == 0:
            k += 1
        jz += k

    # Multiply what is left by pi/2, piece by piece, and add up from the smallest.
    q: list[float] = []
    while left:
        q.append(math.ldexp(left & _PIECE, 24 * len(q) - point))
        left >>= 24
    products: list[float] = []
    for i in reversed(range(len(q))):
        total = 0.0
        for piece, part in zip(_PIO2_PIECES, q[i:], strict=False):
            total += piece * part
        products.append(total)
    y0 = 0.0
    for part in reversed(products):
        y0 += part
    y1 = products[0] - y0
    for part in products[1:]:
        y1 += part
    if is_past_half:
        return n, -y0, -y1
    return n, y0, y1


def _reduce_angle(x: float) -> tuple[int, float, float]:
    """Take away the multiples of pi/2 from an angle: ``__ieee754_rem_pio2``.

    Args:
        x: A finite angle of more than pi/4 either way.

    Returns:
        How many quarter turns were taken away (only its last two bits mean anything),
        and what is left, between -pi/4 and pi/4, as a double and its tail.

    """
    size = abs(x)
    ix = _magnitude_word(x)
    if ix <= 0x413921FB:  # |x| <= 2**19 * pi/2
        n = 1 if ix < 0x4002D97C else int(size * _TWO_OVER_PI + 0.5)
        r = size - n * _PIO2_1
        w = n * _PIO2_1T
        exponent = ix >> 20
        y0 = r - w
        # When most bits cancelled, subtract the next piece of pi/2 as well.
        if exponent - ((_words(y0)[0] >> 20) & 0x7FF) > 16:
            t = r
            w = n * _PIO2_2
            r = t - w
            w = n * _PIO2_2T - ((t - r) - w)
            y0 = r - w
            if exponent - ((_words(y0)[0] >> 20) & 0x7FF) > 49:
                t = r
                w = n * _PIO2_3
                r = t - w
                w = n * _PIO2_3T - ((t - r) - w)
                y0 = r - w
        y1 = (r - y0) - w
    else:
        n, y0, y1 = _reduce_large_angle(size)
    if x < 0:
        return -n, -y0, -y1
    return n, y0, y1


def _kernel_sin(x: float, y: float = 0.0, *, has_tail: bool = False) -> float:
    """Take the sine of a small angle: ``__kernel_sin``.

    Args:
        x: The angle, between -pi/4 and pi/4.
        y: Its tail, which is only used with ``has_tail``.
        has_tail: Whether there is a tail; a tail of zero would round differently.

    Returns:
        The sine of ``x + y``.

    """
    if _magnitude_word(x) < 0x3E400000:  # |x| < 2**-27
        return x
    z = x * x
    v = z * x
    r = 8.33333333332248946124e-03 + z * (
        -1.98412698298579493134e-04
        + z
        * (
            2.75573137070700676789e-06
            + z * (-2.50507602534068634195e-08 + z * 1.58969099521155010221e-10)
        )
    )
    s1 = -1.66666666666666324348e-01
    if not has_tail:
        return x + v * (s1 + z * r)
    return x - ((z * (0.5 * y - v * r) - y) - v * s1)


def _kernel_cos(x: float, y: float = 0.0) -> float:
    """Take the cosine of a small angle: ``__kernel_cos``.

    Args:
        x: The angle, between -pi/4 and pi/4.
        y: Its tail, or zero.

    Returns:
        The cosine of ``x + y``.

    """
    ix = _magnitude_word(x)
    if ix < 0x3E400000:  # |x| < 2**-27
        return 1.0
    z = x * x
    r = z * (
        4.16666666666666019037e-02
        + z
        * (
            -1.38888888888741095749e-03
            + z
            * (
                2.48015872894767294178e-05
                + z
                * (
                    -2.75573143513906633035e-07
                    + z * (2.08757232129817482790e-09 + z * -1.13596475577881948265e-11)
                )
            )
        )
    )
    if ix < 0x3FD33333:  # |x| < 0.3
        return 1.0 - (0.5 * z - (z * r - x * y))
    qx = 0.28125 if ix > 0x3FE90000 else _from_words(ix - 0x00200000, 0)
    iz = 0.5 * z - qx
    a = 1.0 - qx
    return a - (iz - (z * r - x * y))


def _kernel_tan(x: float, y: float, *, is_inverted: bool) -> float:
    """Take the tangent of a small angle: ``__kernel_tan``.

    Args:
        x: The angle, between -pi/4 and pi/4.
        y: Its tail, or zero.
        is_inverted: Whether to give ``-1/tan`` instead, the tangent a quarter turn on.

    Returns:
        The tangent of ``x + y``, or its negative inverse.

    """
    ix = _magnitude_word(x)
    if ix < 0x3E300000:  # |x| < 2**-28
        if not is_inverted:
            return x
        # Reducing an angle never leaves exactly zero, so x + y is not zero here.
        return _negative_inverse(x + y, y - (_truncated(x + y) - x))

    is_large = ix >= 0x3FE59428  # |x| >= 0.6744
    is_negative = x < 0
    if is_large:
        if is_negative:
            x, y = -x, -y
        x = (_PI_OVER_4 - x) + (_PI_OVER_4_TAIL - y)
        y = 0.0
    z = x * x
    w = z * z
    r = 1.33333333333201242699e-01 + w * (
        2.18694882948595424599e-02
        + w
        * (
            3.59207910759131235356e-03
            + w
            * (
                5.88041240820264096874e-04
                + w * (7.81794442939557092300e-05 + w * -1.85586374855275456654e-05)
            )
        )
    )
    v = z * (
        5.39682539762260521377e-02
        + w
        * (
            8.86323982359930005737e-03
            + w
            * (
                1.45620945432529025516e-03
                + w
                * (
                    2.46463134818469906812e-04
                    + w * (7.14072491382608190305e-05 + w * 2.59073051863633712884e-05)
                )
            )
        )
    )
    s = z * x
    r = y + z * (s * (r + v) + y)
    r += 3.33333333333334091986e-01 * s
    w = x + r
    if is_large:
        v = -1.0 if is_inverted else 1.0
        sign = -1.0 if is_negative else 1.0
        return sign * (v - 2.0 * (x - (w * w / (w + v) - r)))
    if not is_inverted:
        return w
    return _negative_inverse(w, r - (_truncated(w) - x))


def _negative_inverse(w: float, tail: float) -> float:
    """Work out ``-1/w`` more exactly than one division does.

    Args:
        w: The number to invert.
        tail: What ``w`` is missing once its low word is cleared.

    Returns:
        The negative inverse.

    """
    z = _truncated(w)
    a = -1.0 / w
    t = _truncated(a)
    s = 1.0 + t * z
    return t + a * (s + t * tail)


def sin(x: float) -> float:
    """Take the sine of an angle in radians; NaN for an infinity or NaN.

    Args:
        x: An angle in radians.

    Returns:
        The sine, from -1 to 1.

    """
    if not math.isfinite(x):
        return _NAN
    if _magnitude_word(x) <= 0x3FE921FB:  # |x| <= pi/4
        return _kernel_sin(x)
    n, y0, y1 = _reduce_angle(x)
    match n & 3:
        case 0:
            return _kernel_sin(y0, y1, has_tail=True)
        case 1:
            return _kernel_cos(y0, y1)
        case 2:
            return -_kernel_sin(y0, y1, has_tail=True)
        case _:
            return -_kernel_cos(y0, y1)


def cos(x: float) -> float:
    """Take the cosine of an angle in radians; NaN for an infinity or NaN.

    Args:
        x: An angle in radians.

    Returns:
        The cosine, from -1 to 1.

    """
    if not math.isfinite(x):
        return _NAN
    if _magnitude_word(x) <= 0x3FE921FB:  # |x| <= pi/4
        return _kernel_cos(x)
    n, y0, y1 = _reduce_angle(x)
    match n & 3:
        case 0:
            return _kernel_cos(y0, y1)
        case 1:
            return -_kernel_sin(y0, y1, has_tail=True)
        case 2:
            return -_kernel_cos(y0, y1)
        case _:
            return _kernel_sin(y0, y1, has_tail=True)


def tan(x: float) -> float:
    """Take the tangent of an angle in radians; NaN for an infinity or NaN.

    Args:
        x: An angle in radians.

    Returns:
        The tangent.

    """
    if not math.isfinite(x):
        return _NAN
    if _magnitude_word(x) <= 0x3FE921FB:  # |x| <= pi/4
        return _kernel_tan(x, 0.0, is_inverted=False)
    n, y0, y1 = _reduce_angle(x)
    return _kernel_tan(y0, y1, is_inverted=n & 1 == 1)


# ---------- asin, acos, atan and atan2 ----------


def _asin_ratio(t: float) -> float:
    """Work out the rational function that ``asin`` and ``acos`` share.

    Args:
        t: The square of the argument, or half its distance from 1.

    Returns:
        The original's ``p / q``.

    """
    p = t * (
        1.66666666666666657415e-01
        + t
        * (
            -3.25565818622400915405e-01
            + t
            * (
                2.01212532134862925881e-01
                + t
                * (
                    -4.00555345006794114027e-02
                    + t * (7.91534994289814532176e-04 + t * 3.47933107596021167570e-05)
                )
            )
        )
    )
    q = 1.0 + t * (
        -2.40339491173441421878e00
        + t
        * (
            2.02094576023350569471e00
            + t * (-6.88283971605453293030e-01 + t * 7.70381505559019352791e-02)
        )
    )
    return p / q


def asin(x: float) -> float:
    """Take the arcsine, in radians; NaN outside -1 to 1.

    Args:
        x: A sine.

    Returns:
        The angle, from -pi/2 to pi/2.

    """
    size = abs(x)
    if not size <= 1:
        return _NAN
    if size == 1:
        return x * _PI_OVER_2 + x * _PI_OVER_2_TAIL
    if size < 0.5:
        if size < 2.0**-27:
            return x
        return x + x * _asin_ratio(x * x)
    t = (1.0 - size) * 0.5
    r = _asin_ratio(t)
    s = math.sqrt(t)
    if _magnitude_word(x) >= 0x3FEF3333:  # |x| > 0.975
        result = _PI_OVER_2 - (2.0 * (s + s * r) - _PI_OVER_2_TAIL)
    else:
        w = _truncated(s)
        c = (t - w * w) / (s + w)
        p = 2.0 * s * r - (_PI_OVER_2_TAIL - 2.0 * c)
        q = _PI_OVER_4 - 2.0 * w
        result = _PI_OVER_4 - (p - q)
    return result if x > 0 else -result


def acos(x: float) -> float:
    """Take the arccosine, in radians; NaN outside -1 to 1.

    Args:
        x: A cosine.

    Returns:
        The angle, from 0 to pi.

    """
    size = abs(x)
    if not size <= 1:
        return _NAN
    if size == 1:
        return 0.0 if x > 0 else math.pi + 2.0 * _PI_OVER_2_TAIL
    if size < 0.5:
        if _magnitude_word(x) <= 0x3C600000:  # |x| < 2**-57
            return _PI_OVER_2 + _PI_OVER_2_TAIL
        r = _asin_ratio(x * x)
        return _PI_OVER_2 - (x - (_PI_OVER_2_TAIL - x * r))
    if x < 0:
        z = (1.0 + x) * 0.5
        s = math.sqrt(z)
        w = _asin_ratio(z) * s - _PI_OVER_2_TAIL
        return math.pi - 2.0 * (s + w)
    z = (1.0 - x) * 0.5
    s = math.sqrt(z)
    df = _truncated(s)
    c = (z - df * df) / (s + df)
    w = _asin_ratio(z) * s + c
    return 2.0 * (df + w)


# arctan of 0.5, 1, 1.5 and infinity, each with its tail.
_ATAN_HIGH = (
    4.63647609000806093515e-01,
    7.85398163397448278999e-01,
    9.82793723247329054082e-01,
    1.57079632679489655800e00,
)
_ATAN_LOW = (
    2.26987774529616870924e-17,
    3.06161699786838301793e-17,
    1.39033110312309984516e-17,
    6.12323399573676603587e-17,
)


def atan(x: float) -> float:
    """Take the arctangent, in radians.

    Args:
        x: A tangent.

    Returns:
        The angle, from -pi/2 to pi/2; NaN stays NaN.

    """
    if math.isnan(x):
        return x
    ix = _magnitude_word(x)
    if ix >= 0x44100000:  # |x| >= 2**66
        return math.copysign(_ATAN_HIGH[3] + _ATAN_LOW[3], x)

    # Bring the argument near zero, by its distance from one of the four angles.
    size = abs(x)
    angle: int | None
    if ix < 0x3FDC0000:  # |x| < 0.4375
        if ix < 0x3E400000:  # |x| < 2**-27
            return x
        angle, t = None, x
    elif ix < 0x3FE60000:  # |x| < 11/16
        angle, t = 0, (2.0 * size - 1.0) / (2.0 + size)
    elif ix < 0x3FF30000:  # |x| < 19/16
        angle, t = 1, (size - 1.0) / (size + 1.0)
    elif ix < 0x40038000:  # |x| < 2.4375
        angle, t = 2, (size - 1.5) / (1.0 + 1.5 * size)
    else:
        angle, t = 3, -1.0 / size

    z = t * t
    w = z * z
    s1 = z * (
        3.33333333333329318027e-01
        + w
        * (
            1.42857142725034663711e-01
            + w
            * (
                9.09088713343650656196e-02
                + w
                * (
                    6.66107313738753120669e-02
                    + w * (4.97687799461593236017e-02 + w * 1.62858201153657823623e-02)
                )
            )
        )
    )
    s2 = w * (
        -1.99999999998764832476e-01
        + w
        * (
            -1.11111104054623557880e-01
            + w
            * (
                -7.69187620504482999495e-02
                + w * (-5.83357013379057348645e-02 + w * -3.65315727442169155270e-02)
            )
        )
    )
    if angle is None:
        return t - t * (s1 + s2)
    result = _ATAN_HIGH[angle] - ((t * (s1 + s2) - _ATAN_LOW[angle]) - t)
    return math.copysign(result, x)


def atan2(y: float, x: float) -> float:
    """Take the angle of the point (x, y), in radians, between -pi and pi.

    Args:
        y: The height of the point.
        x: Its distance to the right.

    Returns:
        The angle; NaN when either is.

    """
    if math.isnan(x) or math.isnan(y):
        return _NAN
    if x == 1.0:
        return atan(y)
    is_left = math.copysign(1.0, x) < 0
    if y == 0:
        return math.copysign(math.pi, y) if is_left else y
    if x == 0:
        return math.copysign(_PI_OVER_2, y)
    if math.isinf(x):
        if math.isinf(y):
            angle = 3.0 * _PI_OVER_4 if is_left else _PI_OVER_4
        else:
            angle = math.pi if is_left else 0.0
        return math.copysign(angle, y)
    if math.isinf(y):
        return math.copysign(_PI_OVER_2, y)

    exponent_difference = (_magnitude_word(y) - _magnitude_word(x)) >> 20
    if exponent_difference > 60:  # |y/x| > 2**60: straight up or down
        return math.copysign(_PI_OVER_2 + 0.5 * _PI_TAIL, y)
    if is_left and exponent_difference < -60:
        z = 0.0
    else:
        z = atan(abs(y / x))
    if not is_left:
        return math.copysign(z, y)
    return math.pi - (z - _PI_TAIL) if y > 0 else (z - _PI_TAIL) - math.pi


# ---------- exp, log and their relatives ----------


def _exp_remainder(t: float) -> float:
    """Work out the polynomial of ``exp``.

    Args:
        t: The square of the reduced argument.

    Returns:
        The original's ``t * (P1 + t * (P2 + …))``.

    """
    return t * (
        1.66666666666666019037e-01
        + t
        * (
            -2.77777777770155933842e-03
            + t
            * (
                6.61375632143793436117e-05
                + t * (-1.65339022054652515390e-06 + t * 4.13813679705723846039e-08)
            )
        )
    )


_LARGEST_EXPONENT = 7.09782712893383973096e02
_SMALLEST_EXPONENT = -7.45133219101941108420e02


def exp(x: float) -> float:
    """Raise e to a power.

    Args:
        x: The exponent.

    Returns:
        The power; infinity past about 709.78, and 0 below about -745.13.

    """
    if math.isnan(x):
        return x
    if x > _LARGEST_EXPONENT:
        return _INFINITY
    if x < _SMALLEST_EXPONENT:
        return 0.0
    hx = _magnitude_word(x)
    k = 0
    hi = lo = 0.0
    if hx > 0x3FD62E42:  # |x| > 0.5 ln2
        if x == 1.0:
            return math.e
        if hx < 0x3FF0A2B2:  # |x| < 1.5 ln2
            k = 1 if x > 0 else -1
        else:
            k = int(_INVERSE_LN2 * x + (0.5 if x > 0 else -0.5))
        hi = x - k * _LN2_HIGH
        lo = k * _LN2_LOW
        x = hi - lo
    elif hx < 0x3E300000:  # |x| < 2**-28
        return 1.0 + x
    c = x - _exp_remainder(x * x)
    if k == 0:
        return 1.0 - ((x * c) / (c - 2.0) - x)
    y = 1.0 - ((lo - (x * c) / (2.0 - c)) - hi)
    if k == 1024:
        return y * 2.0 * 2.0**1023
    if k >= -1021:
        return y * 2.0**k
    return y * 2.0 ** (k + 1000) * 2.0**-1000


def expm1(x: float) -> float:
    """Raise e to a power and take away 1, exactly even for a tiny power.

    Args:
        x: The exponent.

    Returns:
        The power less 1.

    """
    if math.isnan(x):
        return x
    hx = _magnitude_word(x)
    if hx >= 0x4043687A:  # |x| >= 56 ln2
        if x > _LARGEST_EXPONENT:
            return _INFINITY
        if x < 0:
            return -1.0
    k = 0
    c = 0.0
    if hx > 0x3FD62E42:  # |x| > 0.5 ln2
        if hx < 0x3FF0A2B2:  # |x| < 1.5 ln2
            k = 1 if x > 0 else -1
        else:
            k = int(_INVERSE_LN2 * x + (0.5 if x > 0 else -0.5))
        hi = x - k * _LN2_HIGH
        lo = k * _LN2_LOW
        x = hi - lo
        c = (hi - x) - lo
    elif hx < 0x3C900000:  # |x| < 2**-54
        return x
    hfx = 0.5 * x
    hxs = x * hfx
    r1 = 1.0 + hxs * (
        -3.33333333333331316428e-02
        + hxs
        * (
            1.58730158725481460165e-03
            + hxs
            * (
                -7.93650757867487942473e-05
                + hxs * (4.00821782732936239552e-06 + hxs * -2.01099218183624371326e-07)
            )
        )
    )
    t = 3.0 - r1 * hfx
    e = hxs * ((r1 - t) / (6.0 - x * t))
    if k == 0:
        return x - (x * e - hxs)
    e = x * (e - c) - c
    e -= hxs
    if k == -1:
        return 0.5 * (x - e) - 0.5
    if k == 1:
        return -2.0 * (e - (x + 0.5)) if x < -0.25 else 1.0 + 2.0 * (x - e)
    if k <= -2 or k > 56:
        y = 1.0 - (e - x)
        y = y * 2.0 * 2.0**1023 if k == 1024 else y * 2.0**k
        return y - 1.0
    if k < 20:
        return ((1.0 - 2.0**-k) - (e - x)) * 2.0**k
    return ((x - (e + 2.0**-k)) + 1.0) * 2.0**k


# The coefficients Lg1 to Lg7 that log, log1p and log2 share.
_LG1 = 6.666666666666735130e-01
_LG2 = 3.999999999940941908e-01
_LG3 = 2.857142874366239149e-01
_LG4 = 2.222219843214978396e-01
_LG5 = 1.818357216161805012e-01
_LG6 = 1.531383769920937332e-01
_LG7 = 1.479819860511658591e-01


def _log_special(x: float) -> float | None:
    """Give the logarithm of what has no ordinary one, the same in every base.

    Args:
        x: The argument.

    Returns:
        The result for NaN, zero, a negative number or infinity; None for the rest.

    """
    if math.isnan(x):
        return x
    if x == 0:
        return -_INFINITY
    if x < 0:
        return _NAN
    if x == _INFINITY:
        return x
    return None


def _split_near_one(x: float) -> tuple[int, float, int]:
    """Write a positive number as ``2**k * m``, with m between √2/2 and √2.

    Args:
        x: A positive, finite number.

    Returns:
        ``k``, then ``m``, then the fraction bits of x's high word, which ``log`` looks
        at again.

    """
    k = 0
    if x < _SMALLEST_NORMAL:
        k = -54
        x *= 2.0**54
    hx, lx = _words(x)
    k += (hx >> 20) - 1023
    hx &= 0x000FFFFF
    i = (hx + 0x95F64) & 0x100000
    return k + (i >> 20), _from_words(hx | (i ^ 0x3FF00000), lx), hx


def log(x: float) -> float:
    """Take the natural logarithm; -Infinity for zero, NaN below it.

    Args:
        x: Any number.

    Returns:
        The logarithm: NaN below 0, and minus infinity for 0.

    """
    special = _log_special(x)
    if special is not None:
        return special
    k, m, hx = _split_near_one(x)
    f = m - 1.0
    if (0x000FFFFF & (2 + hx)) < 3:  # |f| < 2**-20
        if f == 0:
            return k * _LN2_HIGH + k * _LN2_LOW
        r = f * f * (0.5 - 0.33333333333333333 * f)
        return f - r if k == 0 else k * _LN2_HIGH - ((r - k * _LN2_LOW) - f)
    s = f / (2.0 + f)
    z = s * s
    w = z * z
    t1 = w * (_LG2 + w * (_LG4 + w * _LG6))
    t2 = z * (_LG1 + w * (_LG3 + w * (_LG5 + w * _LG7)))
    r = t2 + t1
    if (hx - 0x6147A) | (0x6B851 - hx) > 0:
        hfsq = 0.5 * f * f
        if k == 0:
            return f - (hfsq - s * (hfsq + r))
        return k * _LN2_HIGH - ((hfsq - (s * (hfsq + r) + k * _LN2_LOW)) - f)
    if k == 0:
        return f - s * (f - r)
    return k * _LN2_HIGH - ((s * (f - r) - k * _LN2_LOW) - f)


def log1p(x: float) -> float:
    """Take the natural logarithm of ``1 + x``, exactly even for a tiny ``x``.

    Args:
        x: Any number.

    Returns:
        The logarithm: NaN below -1, and minus infinity for -1.

    """
    if math.isnan(x) or x == _INFINITY:
        return x
    if x <= -1.0:
        return -_INFINITY if x == -1.0 else _NAN
    ax = _magnitude_word(x)
    if ax < 0x3E200000:  # |x| < 2**-29
        return x if ax < 0x3C900000 else x - x * x * 0.5

    k = 0
    f = x
    c = 0.0
    hu = 1
    # Between these two, 1 + x is already between √2/2 and √2.
    is_near_one = ax <= 0x3FD2BEC4 if x < 0 else ax < 0x3FDA827A
    if not is_near_one:
        if ax < 0x43400000:  # |x| < 2**53
            u = 1.0 + x
            hu, lu = _words(u)
            k = (hu >> 20) - 1023
            c = 1.0 - (u - x) if k > 0 else x - (u - 1.0)
            c /= u
        else:
            hu, lu = _words(x)
            k = (hu >> 20) - 1023
        hu &= 0x000FFFFF
        if hu < 0x6A09E:
            u = _from_words(hu | 0x3FF00000, lu)
        else:
            k += 1
            u = _from_words(hu | 0x3FE00000, lu)
            hu = (0x00100000 - hu) >> 2
        f = u - 1.0

    hfsq = 0.5 * f * f
    if hu == 0:  # |f| < 2**-20
        if f == 0:
            return k * _LN2_HIGH + (c + k * _LN2_LOW)
        r = hfsq * (1.0 - 0.66666666666666666 * f)
        return f - r if k == 0 else k * _LN2_HIGH - ((r - (k * _LN2_LOW + c)) - f)
    s = f / (2.0 + f)
    z = s * s
    r = z * (
        _LG1 + z * (_LG2 + z * (_LG3 + z * (_LG4 + z * (_LG5 + z * (_LG6 + z * _LG7)))))
    )
    if k == 0:
        return f - (hfsq - s * (hfsq + r))
    return k * _LN2_HIGH - ((hfsq - (s * (hfsq + r) + (k * _LN2_LOW + c))) - f)


def log2(x: float) -> float:
    """Take the logarithm to base 2; exact for a power of two.

    Args:
        x: Any number.

    Returns:
        The logarithm: NaN below 0, and minus infinity for 0.

    """
    special = _log_special(x)
    if special is not None:
        return special
    if x == 1.0:
        return 0.0
    k, m, _ = _split_near_one(x)
    f = m - 1.0
    hfsq = 0.5 * f * f
    s = f / (2.0 + f)
    z = s * s
    w = z * z
    t1 = w * (_LG2 + w * (_LG4 + w * _LG6))
    t2 = z * (_LG1 + w * (_LG3 + w * (_LG5 + w * _LG7)))
    r = s * (hfsq + (t2 + t1))
    hi = _truncated(f - hfsq)
    lo = (f - hi) - hfsq + r
    inverse_ln2_high = 1.44269504072144627571e00
    inverse_ln2_low = 1.67517131648865118353e-10
    value_high = hi * inverse_ln2_high
    value_low = (lo + hi) * inverse_ln2_low + lo * inverse_ln2_high
    w = k + value_high
    value_low += (k - w) + value_high
    return value_low + w


def log10(x: float) -> float:
    """Take the logarithm to base 10.

    Args:
        x: Any number.

    Returns:
        The logarithm: NaN below 0, and minus infinity for 0.

    """
    special = _log_special(x)
    if special is not None:
        return special
    if x == 1.0:
        return 0.0
    k = 0
    if x < _SMALLEST_NORMAL:
        k = -54
        x *= 2.0**54
    hx, lx = _words(x)
    k += (hx >> 20) - 1023
    i = 1 if k < 0 else 0
    y = float(k + i)
    m = _from_words((hx & 0x000FFFFF) | ((0x3FF - i) << 20), lx)
    z = y * 3.69423907715893078616e-13 + 4.34294481903251816668e-01 * log(m)
    return z + y * 3.01029995663611771306e-01


# ---------- hyperbolic functions ----------

# Past the first of these, exp(x) overflows; past the second, exp(x)/2 does too.
_LARGEST_HYPERBOLIC_EXP = 709.7822265625
_LARGEST_HYPERBOLIC = 710.4758600739439


def sinh(x: float) -> float:
    """Take the hyperbolic sine.

    Args:
        x: Any number.

    Returns:
        The hyperbolic sine, infinite past about 710.48.

    """
    if not math.isfinite(x):
        return x
    size = abs(x)
    h = -0.5 if x < 0 else 0.5
    if size < 22:
        if size < 2.0**-28:
            return x
        t = expm1(size)
        if size < 1:
            return h * (2.0 * t - t * t / (t + 1.0))
        return h * (t + t / (t + 1.0))
    if size < _LARGEST_HYPERBOLIC_EXP:
        return h * exp(size)
    if size <= _LARGEST_HYPERBOLIC:
        w = exp(0.5 * size)
        return (h * w) * w
    return math.copysign(_INFINITY, x)


def cosh(x: float) -> float:
    """Take the hyperbolic cosine.

    Args:
        x: Any number.

    Returns:
        The hyperbolic cosine, 1 or more, infinite past about 710.48.

    """
    if math.isnan(x):
        return x
    size = abs(x)
    if _magnitude_word(x) < 0x3FD62E43:  # |x| < 0.5 ln2
        if size < 2.0**-55:
            return 1.0
        t = expm1(size)
        w = 1.0 + t
        return 1.0 + (t * t) / (w + w)
    if size < 22:
        t = exp(size)
        return 0.5 * t + 0.5 / t
    if size < _LARGEST_HYPERBOLIC_EXP:
        return 0.5 * exp(size)
    if size <= _LARGEST_HYPERBOLIC:
        w = exp(0.5 * size)
        return (0.5 * w) * w
    return _INFINITY


def tanh(x: float) -> float:
    """Take the hyperbolic tangent.

    Args:
        x: Any number.

    Returns:
        The hyperbolic tangent, from -1 to 1.

    """
    if math.isnan(x):
        return x
    size = abs(x)
    if size < 22:
        if size < 2.0**-28:
            return x
        if size >= 1:
            z = 1.0 - 2.0 / (expm1(2.0 * size) + 2.0)
        else:
            t = expm1(-2.0 * size)
            z = -t / (t + 2.0)
    else:
        z = 1.0
    return -z if x < 0 else z


def asinh(x: float) -> float:
    """Take the inverse hyperbolic sine.

    Args:
        x: Any number.

    Returns:
        The number whose hyperbolic sine it is.

    """
    size = abs(x)
    if not math.isfinite(x) or size < 2.0**-28:
        return x
    ix = _magnitude_word(x)
    if ix > 0x41B00000:  # |x| > 2**28
        w = log(size) + _LN2
    elif ix > 0x40000000:  # |x| > 2
        w = log(2.0 * size + 1.0 / (math.sqrt(x * x + 1.0) + size))
    else:
        t = x * x
        w = log1p(size + t / (1.0 + math.sqrt(1.0 + t)))
    return math.copysign(w, x)


def acosh(x: float) -> float:
    """Take the inverse hyperbolic cosine; NaN below 1.

    Args:
        x: Any number.

    Returns:
        The number, 0 or more, whose hyperbolic cosine it is; NaN below 1.

    """
    if not x >= 1:
        return _NAN
    if x == _INFINITY:
        return x
    ix = _magnitude_word(x)
    if ix >= 0x41B00000:  # x >= 2**28
        return log(x) + _LN2
    if x == 1.0:
        return 0.0
    if ix > 0x40000000:  # x > 2
        return log(2.0 * x - 1.0 / (x + math.sqrt(x * x - 1.0)))
    t = x - 1.0
    return log1p(t + math.sqrt(2.0 * t + t * t))


def atanh(x: float) -> float:
    """Take the inverse hyperbolic tangent; NaN outside -1 to 1.

    Args:
        x: Any number.

    Returns:
        The number whose hyperbolic tangent it is: infinite for 1 and -1, and NaN
        outside them.

    """
    size = abs(x)
    if not size <= 1:
        return _NAN
    if size == 1:
        return math.copysign(_INFINITY, x)
    if size < 2.0**-28:
        return x
    if size < 0.5:
        t = size + size
        t = 0.5 * log1p(t + t * size / (1.0 - size))
    else:
        t = 0.5 * log1p((size + size) / (1.0 - size))
    return math.copysign(t, x)


# ---------- roots and powers ----------


def cbrt(x: float) -> float:
    """Take the cube root, which a negative number has too.

    Args:
        x: Any number.

    Returns:
        The root, with the sign of the number.

    """
    if not math.isfinite(x) or x == 0:
        return x
    size = abs(x)
    hx = _magnitude_word(x)
    # A first guess within 5%, from a third of the exponent.
    if hx < 0x00100000:  # a subnormal number
        t = _from_words(_magnitude_word(size * 2.0**54) // 3 + 696219795, 0)
    else:
        t = _from_words(hx // 3 + 715094163, 0)
    # Then to 23 bits by a polynomial.
    r = (t * t) * (t / size)
    t = t * (
        (
            1.87595182427177009643
            + r * (-1.88497979543377169875 + r * 1.621429720105354466140)
        )
        + ((r * r) * r) * (-0.758397934778766047437 + r * 0.145996192886612446982)
    )
    # Rounded to 23 bits, so that t * t is exact, then one step of Newton's method.
    (bits,) = _INTEGER.unpack(_DOUBLE.pack(t))
    (t,) = _DOUBLE.unpack(_INTEGER.pack((bits + 0x80000000) & 0xFFFFFFFFC0000000))
    s = t * t
    r = size / s
    w = t + t
    r = (r - t) / (w + r)
    return math.copysign(t + t * r, x)


def power(base: float, exponent: float) -> float:
    """Raise a number to a power, as ``**`` and ``Math.pow`` do.

    Args:
        base: Any number.
        exponent: Any number.

    Returns:
        The power; NaN where there is none, never an error. Unlike in Python, a base of
        1 or -1 with an infinite exponent gives NaN.

    """
    if math.isnan(exponent) or (math.isinf(exponent) and abs(base) == 1):
        return _NAN
    # V8 takes these two without its power function, which can round differently.
    if exponent == 2:
        return base * base
    if exponent == 0.5:
        return sqrt(base + 0.0) if base != -_INFINITY else _INFINITY
    is_odd = math.isfinite(exponent) and abs(math.fmod(exponent, 2.0)) == 1.0
    try:
        return math.pow(base, exponent)
    except OverflowError:
        return -_INFINITY if base < 0 and is_odd else _INFINITY
    except ValueError:
        # Zero to a negative power, or a negative base to a fraction.
        if base != 0:
            return _NAN
        return math.copysign(_INFINITY, base) if is_odd else _INFINITY


def sqrt(x: float) -> float:
    """Take the square root; NaN below zero, where Python would raise.

    Args:
        x: Any number.

    Returns:
        The root, 0 or more, or -0 for -0; NaN below 0.

    """
    return _NAN if x < 0 else math.sqrt(x)


def hypot(*values: float) -> float:
    """Take the root of the sum of the squares, added up as V8 does.

    Args:
        *values: The numbers; with none, the result is 0.

    Returns:
        Infinity if any of them is infinite, even beside a NaN.

    """
    sizes = [abs(value) for value in values]
    if _INFINITY in sizes:
        return _INFINITY
    if any(math.isnan(size) for size in sizes):
        return _NAN
    largest = max(sizes, default=0.0)
    if largest == 0:
        return 0.0
    # Kahan's summation: what each addition loses is taken off the next number.
    total = 0.0
    compensation = 0.0
    for size in sizes:
        n = size / largest
        summand = n * n - compensation
        preliminary = total + summand
        compensation = (preliminary - total) - summand
        total = preliminary
    return math.sqrt(total) * largest


# ---------- rounding ----------


def floor(x: float) -> float:
    """Round down, keeping infinities, NaN and the sign of zero.

    Args:
        x: Any number.

    Returns:
        The largest whole number that is not above it.

    """
    if not math.isfinite(x) or x == 0:
        return x
    return float(math.floor(x))


def ceil(x: float) -> float:
    """Round up, giving -0 between -1 and 0, as JavaScript does.

    Args:
        x: Any number.

    Returns:
        The smallest whole number that is not below it.

    """
    if not math.isfinite(x):
        return x
    return math.copysign(float(math.ceil(x)), x)


def trunc(x: float) -> float:
    """Round toward zero, keeping the sign of zero.

    Args:
        x: Any number.

    Returns:
        The number without its fraction, and with its sign.

    """
    if not math.isfinite(x):
        return x
    return math.copysign(float(math.trunc(x)), x)


def round_half_up(x: float) -> float:
    """Round to the nearest whole number, a half always up: ``Math.round``.

    Python's ``round`` takes a half to the even neighbor instead.

    Args:
        x: Any number.

    Returns:
        The whole number; -0 from -0.5 up to -0.

    """
    if not math.isfinite(x):
        return x
    down = math.floor(x)
    # Subtracting is exact here; adding 0.5 first would round 0.49999999999999994 up.
    return math.copysign(float(down + 1 if x - down >= 0.5 else down), x)


def sign(x: float) -> float:
    """Give 1, -1, or the zero or NaN that was given.

    Args:
        x: Any number.

    Returns:
        One of those.

    """
    if x == 0 or math.isnan(x):
        return x
    return math.copysign(1.0, x)


def to_single(x: float) -> float:
    """Round to the nearest 32-bit float: ``Math.fround``.

    Args:
        x: Any number.

    Returns:
        That float, as a double; an infinity when it is too large for one.

    """
    try:
        (value,) = _SINGLE.unpack(_SINGLE.pack(x))
    except OverflowError:
        return math.copysign(_INFINITY, x)
    return float(value)


def count_leading_zeros(x: int) -> float:
    """Count the zero bits before the first one: ``Math.clz32``.

    Args:
        x: An unsigned 32-bit number.

    Returns:
        The count, 32 for zero.

    """
    return float(32 - x.bit_length())


def multiply_int32(a: int, b: int) -> float:
    """Multiply as 32-bit whole numbers, keeping the low bits: ``Math.imul``.

    Args:
        a: A whole number.
        b: A whole number.

    Returns:
        The low 32 bits of the product, as a signed number.

    """
    product = (a * b) & 0xFFFFFFFF
    return float(product - 0x100000000 if product >= 0x80000000 else product)
