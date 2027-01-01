/**
 * What the slow calculations cost in steps, on top of the one step that every
 * call and every operator takes.
 *
 * Steps stand for time, so what takes as long as several steps has to cost
 * several. A power takes the library about eight times as long as a product,
 * since it is worked out with plain arithmetic to give the same last digit
 * everywhere, and the same goes for most functions of `Math` in the Python
 * package. The prices are fixed, the same in both packages, and the larger of
 * what the two measured: a drawing has to cost the same in both, whichever of
 * them is the slower one.
 *
 * They are charged before the calculation runs, and also when a method such as
 * `map` or `sort` is given the function itself and calls it for each item.
 */
import type { Value } from "./budget.js";
import { isMultiplied, pow } from "./power.js";

/**
 * For a power that is worked out with a logarithm, and for the sine, cosine or
 * tangent of an angle past `LARGEST_QUICK_ANGLE`.
 */
export const SLOWEST_COST = 8;

/**
 * For reading a number from a text, as `parseFloat` does, and for writing one
 * as JSON.
 */
export const NUMBER_TEXT_COST = 3;

/** For the functions of `Math` that add up a series. */
const SERIES_COST = 1;

/**
 * Up to here an angle is brought into the first quarter of a turn by
 * subtraction. Past about 2^19 quarter turns that takes hundreds of digits of
 * pi, which is ten times the work.
 */
const LARGEST_QUICK_ANGLE = 823_549;

/** The functions of an angle. */
const ANGLE_FUNCTIONS = new Set<Value>([Math.cos, Math.sin, Math.tan]);

/** The other functions of `Math` that add up a series. */
const SERIES_FUNCTIONS = new Set<Value>([
  Math.acos,
  Math.acosh,
  Math.asin,
  Math.asinh,
  Math.atan,
  Math.atan2,
  Math.atanh,
  Math.cbrt,
  Math.cosh,
  Math.exp,
  Math.expm1,
  Math.log,
  Math.log10,
  Math.log1p,
  Math.log2,
  Math.sinh,
  Math.tanh,
]);

/** The functions that read a number from a text, or from a value as text. */
const NUMBER_READERS = new Set<Value>([parseFloat, parseInt]);

/**
 * The steps a power costs besides that of its operator or call.
 *
 * A square, a root and the other small whole powers are only a few products, as
 * real drawings have them by the thousand, and cost nothing more.
 *
 * @param exponent - The exponent as the drawing gave it. Anything but a number
 *   is converted later, and until then counts as slow.
 * @returns `SLOWEST_COST`, or 0 for a power that is quick.
 */
export const powerSteps = (exponent: Value): number =>
  typeof exponent === "number" && (exponent === 0.5 || isMultiplied(exponent))
    ? 0
    : SLOWEST_COST;

/**
 * The steps a call of a built-in function costs besides its own.
 *
 * @param fn - The function. One of the drawing's own pays for what it does
 *   itself, step by step.
 * @param args - What it is given, not yet converted. An angle that is no number
 *   counts as a large one.
 * @returns The steps; 0 for a function that is as quick as others.
 */
export function slowSteps(fn: Value, args: readonly Value[]): number {
  if (ANGLE_FUNCTIONS.has(fn)) {
    const [angle] = args;
    return typeof angle === "number" && Math.abs(angle) <= LARGEST_QUICK_ANGLE
      ? SERIES_COST
      : SLOWEST_COST;
  }
  if (fn === pow) return powerSteps(args[1]);
  if (SERIES_FUNCTIONS.has(fn)) return SERIES_COST;
  return NUMBER_READERS.has(fn) ? NUMBER_TEXT_COST : 0;
}
