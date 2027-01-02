/**
 * `**` and `Math.pow`, worked out with nothing but `+`, `-`, `*` and `/`.
 *
 * JavaScript leaves the last digit of a power to the engine, and V8 leaves it
 * to the computer's C library, so the same drawing could differ between two
 * computers and between this package and the Python one. The four basic
 * operations give the same double everywhere, and so does what is built from
 * them. Both packages take exactly the steps below, in the same order.
 *
 * A number here is a pair of doubles, a high part and a low part that holds
 * what the high one had no room for: about 30 decimal digits together. A power
 * worked out in pairs is rounded once, at the end, so it is nearly always the
 * double closest to the true value.
 */

/** A number as the exact sum of two doubles, the larger one first. */
type Pair = readonly [high: number, low: number];

/** Splits a double into two halves of 26 bits when it is multiplied by this. */
const SPLITTER = 134_217_729;

/** The natural logarithm of 2. */
const LN2: Pair = [0.6931471805599453, 2.3190468138462996e-17];

/** Whole powers up to this are worked out by multiplying. */
const LARGEST_MULTIPLIED = 64;

/**
 * A power whose natural logarithm is past this is past the largest double, and
 * one whose logarithm is below minus this is below the smallest one. Both are so
 * from about 745 on, so nothing that a double can hold is lost.
 */
const LARGEST_EXPONENT = 1100;

/**
 * Past this power of two, `scale` gives Infinity or 0 without working anything
 * out. A double goes from 2 ** -1075, which rounds to 0, to 2 ** 1024. The
 * number that is scaled can itself be as large as 2 ** 32 or as small as
 * 2 ** -32, for `LARGEST_MULTIPLIED` factors of up to the square root of 2, so
 * the power alone is out of range only beyond 1107.
 */
const LARGEST_SCALE = 1120;

/**
 * How many terms the series of a logarithm has. The next one would change
 * nothing in the first 80 bits.
 */
const LOG_TERMS = 17;

/** The same for the series of an exponential. */
const EXP_TERMS = 13;

/** How often the argument of an exponential is halved to make it small. */
const HALVINGS = 4;

/**
 * The sum of two doubles, exactly.
 *
 * @param a - Any finite double.
 * @param b - Another.
 * @returns The sum.
 */
function exactSum(a: number, b: number): Pair {
  const sum = a + b;
  const part = sum - a;
  return [sum, a - (sum - part) + (b - part)];
}

/**
 * The product of two doubles, exactly.
 *
 * A product of two doubles needs up to twice their digits. Each factor is split
 * into two halves (Dekker's method), whose products are exact, and what the
 * rounded product leaves out is worked out from those.
 *
 * @param a - A double whose product with `SPLITTER` is finite.
 * @param b - Another.
 * @returns The product.
 */
function exactProduct(a: number, b: number): Pair {
  const product = a * b;
  const wideA = SPLITTER * a;
  const wideB = SPLITTER * b;
  const highA = wideA - (wideA - a);
  const highB = wideB - (wideB - b);
  const lowA = a - highA;
  const lowB = b - highB;
  const low =
    lowA * lowB - (product - highA * highB - lowA * highB - highA * lowB);
  return [product, low];
}

/**
 * The sum of two pairs.
 *
 * @param a - A pair.
 * @param b - Another.
 * @returns Their sum, rounded to a pair.
 */
function add(a: Pair, b: Pair): Pair {
  const [high, low] = exactSum(a[0], b[0]);
  return exactSum(high, low + a[1] + b[1]);
}

/**
 * The product of two pairs.
 *
 * @param a - A pair.
 * @param b - Another.
 * @returns Their product, rounded to a pair.
 */
function multiply(a: Pair, b: Pair): Pair {
  const [high, low] = exactProduct(a[0], b[0]);
  return exactSum(high, low + (a[0] * b[1] + a[1] * b[0]));
}

/**
 * The quotient of two pairs.
 *
 * @param a - A pair.
 * @param b - A pair that is not zero.
 * @returns Their quotient, rounded to a pair.
 */
function divide(a: Pair, b: Pair): Pair {
  const first = a[0] / b[0];
  const taken = multiply(b, [first, 0]);
  const rest = add(a, [-taken[0], -taken[1]]);
  return exactSum(first, rest[0] / b[0]);
}

/**
 * A power of two.
 *
 * @param exponent - A whole number from -1022 to 1023.
 * @returns The power, which is always exact.
 */
function powerOfTwo(exponent: number): number {
  let result = 1;
  let factor = exponent < 0 ? 0.5 : 2;
  for (let left = Math.abs(exponent); left > 0; left = Math.floor(left / 2)) {
    if (left % 2 === 1) result *= factor;
    factor *= factor;
  }
  return result;
}

/** The smallest double above 0. */
const SMALLEST = 5e-324;

/** The smallest double that still has all its digits. */
const SMALLEST_WHOLE = 2.2250738585072014e-308;

/**
 * A pair times a power of two, as one double, rounded as if only once.
 *
 * What is out of range is decided by the product and not by the power alone: a
 * fraction to the power of 58 can be a hundred million, and then a product with
 * 2 ** -1102 is still a number above 0.
 *
 * The high part of a pair is the pair rounded to a double. Below
 * `SMALLEST_WHOLE` a double has fewer digits, so there it is rounded again. That
 * goes wrong only when the high part lies exactly in the middle between two of
 * those: then the multiplication picks the even one, although the low part says
 * on which side of the middle the number is. So that case is looked for, and
 * the result moved to the other neighbor when the low part points there.
 *
 * @param x - A positive pair from 2 ** -32 to 2 ** 32.
 * @param exponent - Any whole number.
 * @returns The product; Infinity or 0 when it is out of a double's range.
 */
function scale([high, low]: Pair, exponent: number): number {
  if (exponent > LARGEST_SCALE) return Infinity;
  if (exponent < -LARGEST_SCALE) return 0;
  // Two steps, as the power alone may be out of range. The first is exact: it
  // stays above 2 ** -953, where a double still has all its digits.
  const half = exponent < 0 ? -200 : 200;
  const exact = high * powerOfTwo(exponent - half);
  const result = exact * powerOfTwo(half);
  if (result >= SMALLEST_WHOLE) return result;

  // Exact as well: what the last multiplication rounded off, still without the
  // second step. `SMALLEST / 2` is no double, but 2 ** 200 times that is one.
  const rest = exact - result * powerOfTwo(-half);
  const isMiddle = Math.abs(rest) === SMALLEST * powerOfTwo(-half - 1);
  return isMiddle && rest > 0 === low > 0 && low !== 0
    ? result + Math.sign(rest) * SMALLEST
    : result;
}

/**
 * A number as a fraction near 1 and a power of two.
 *
 * The number is divided or multiplied by powers of two, which changes no digit
 * of it. A fraction around 1, and not from 1 to 2, keeps its logarithm small,
 * so that the series for it needs few terms.
 *
 * @param x - A positive, finite double.
 * @returns The fraction, from about 0.7 to 1.4, and the exponent.
 */
function normalize(x: number): [fraction: number, exponent: number] {
  let fraction = x;
  let exponent = 0;
  // By large steps first, so that even 1e300 takes few of them.
  for (let step = 512; step >= 1; step /= 2) {
    const factor = powerOfTwo(step);
    while (fraction >= factor) {
      fraction /= factor;
      exponent += step;
    }
    while (fraction * factor < 2) {
      fraction *= factor;
      exponent -= step;
    }
  }
  return fraction > Math.SQRT2
    ? [fraction / 2, exponent + 1]
    : [fraction, exponent];
}

/**
 * A pair raised to a whole power by multiplying.
 *
 * @param base - A number near 1.
 * @param exponent - A whole number from 1 to `LARGEST_MULTIPLIED`.
 * @returns The power.
 */
function multiplied(base: Pair, exponent: number): Pair {
  let result: Pair = [1, 0];
  let factor = base;
  for (let left = exponent; left > 0; left = Math.floor(left / 2)) {
    if (left % 2 === 1) result = multiply(result, factor);
    factor = multiply(factor, factor);
  }
  return result;
}

/** 1/35, 1/33, … 1/3, 1, which the series of a logarithm multiplies by. */
const LOG_FACTORS = Array.from({ length: LOG_TERMS + 1 }, (_, i) =>
  divide([1, 0], [2 * (LOG_TERMS - i) + 1, 0]),
);

/** 1/13!, 1/12!, … 1, 1, which the series of an exponential multiplies by. */
const EXP_FACTORS = Array.from({ length: EXP_TERMS + 1 }, (_, i) => {
  let factorial = 1;
  for (let term = 2; term <= EXP_TERMS - i; term++) factorial *= term;
  return divide([1, 0], [factorial, 0]);
});

/**
 * A sum of powers: `factors[0] * x ** n + … + factors[n - 1] * x + factors[n]`.
 *
 * @param factors - The factors, that of the highest power first.
 * @param x - A small number.
 * @returns The sum.
 */
const series = (factors: Pair[], x: Pair): Pair =>
  factors.reduce((sum, factor) => add(multiply(sum, x), factor), [0, 0]);

/**
 * The natural logarithm.
 *
 * @param x - A positive, finite double.
 * @returns The logarithm.
 */
function logarithm(x: number): Pair {
  const [fraction, exponent] = normalize(x);
  // log(f) is 2 * (s + s^3/3 + s^5/5 + …) with s = (f - 1) / (f + 1).
  const s = divide(exactSum(fraction, -1), exactSum(fraction, 1));
  const sum = series(LOG_FACTORS, multiply(s, s));
  const logOfFraction = multiply(multiply(sum, s), [2, 0]);
  return add(multiply(LN2, [exponent, 0]), logOfFraction);
}

/**
 * e raised to a power.
 *
 * @param x - The power, whose size is below `LARGEST_EXPONENT`.
 * @returns The result.
 */
function exponential(x: Pair): number {
  const twos = Math.floor(x[0] / LN2[0] + 0.5);
  const rest = add(x, multiply(LN2, [-twos, 0]));
  const small = powerOfTwo(-HALVINGS);
  // exp(x) is 1 + x + x^2/2! + x^3/3! + …
  let sum = series(EXP_FACTORS, [rest[0] * small, rest[1] * small]);
  for (let i = 0; i < HALVINGS; i++) sum = multiply(sum, sum);
  return scale(sum, twos);
}

/**
 * Whether a power is only multiplied out, which takes a few products.
 *
 * @param exponent - The exponent.
 * @returns True for a whole number up to `LARGEST_MULTIPLIED`, and for a
 *   negative one down to the same size.
 */
export const isMultiplied = (exponent: number): boolean =>
  Number.isInteger(exponent) && Math.abs(exponent) <= LARGEST_MULTIPLIED;

/**
 * `base ** exponent` for a base that is a positive, finite number.
 *
 * A small whole power is multiplied out, which is quick and nearly exact. Any
 * other is `e` to the power of `exponent * log(base)`, worked out with pairs
 * because an error in the logarithm grows with the exponent. A negative whole
 * power is one divided by the positive one.
 *
 * @param base - The base.
 * @param exponent - Any finite number but 0.
 * @returns The power.
 */
function positivePower(base: number, exponent: number): number {
  if (isMultiplied(exponent)) {
    const count = Math.abs(exponent);
    const [fraction, twos] = normalize(base);
    const result = multiplied([fraction, 0], count);
    return exponent > 0
      ? scale(result, twos * count)
      : scale(divide([1, 0], result), -twos * count);
  }
  const log = logarithm(base);
  // Far out of range, and perhaps too large to be split into halves.
  const size = log[0] * exponent;
  if (size > LARGEST_EXPONENT) return Infinity;
  if (size < -LARGEST_EXPONENT) return 0;
  // An exponent this small leaves 1, and its product may lose its low part.
  if (Math.abs(size) < 1e-20) return 1;
  return exponential(multiply(log, [exponent, 0]));
}

/**
 * Raises a number to a power, as `**` and `Math.pow` do.
 *
 * JavaScript leaves the last digit to the engine, so the same drawing could
 * come out differently on two computers. Here both packages do the same steps
 * with plain arithmetic, whose result is fixed everywhere.
 *
 * The special cases come first: a power of 0, NaN, the powers 2, 0.5 and 1,
 * then infinite and zero values. A negative base has a result only for a whole
 * exponent, and an odd one keeps the sign.
 *
 * @param base - Any number.
 * @param exponent - Any number.
 * @returns The power; NaN where there is none.
 */
export function power(base: number, exponent: number): number {
  if (exponent === 0) return 1;
  if (Number.isNaN(base) || Number.isNaN(exponent)) return NaN;
  // V8 takes these two without its power function, too.
  if (exponent === 2) return base * base;
  if (exponent === 0.5)
    return base === -Infinity ? Infinity : Math.sqrt(base + 0);
  if (exponent === 1) return base;

  const size = Math.abs(base);
  if (!Number.isFinite(exponent)) {
    if (size === 1) return NaN;
    return size > 1 === exponent > 0 ? Infinity : 0;
  }
  const isNegative = base < 0 || Object.is(base, -0);
  const isOdd = Math.abs(exponent % 2) === 1;
  if (size === 0 || size === Infinity) {
    const result = (size === 0) === exponent < 0 ? Infinity : 0;
    return isNegative && isOdd ? -result : result;
  }
  if (isNegative && !Number.isInteger(exponent)) return NaN;
  const result = positivePower(size, exponent);
  return isNegative && isOdd ? -result : result;
}

/**
 * `Math.pow`, which turns what it is given into numbers.
 *
 * @param base - Any value; NaN when left out.
 * @param exponent - Any value; NaN when left out.
 * @returns The power.
 */
export const pow = (base: unknown, exponent: unknown): number =>
  power(Number(base), Number(exponent));
