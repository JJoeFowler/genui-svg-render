/**
 * Where `Math.random()` of a drawing gets its numbers.
 *
 * A drawing that asks for one gets the engine's. A definition around the
 * drawings of an answer needs more: JavaScript works `const v = Math.random()`
 * out once, and every drawing that uses `v` shows the same number. Here a
 * definition is worked out again for each drawing, which pays for it, and its
 * value isn't kept from one to the next. So while a definition is worked out,
 * the numbers come from a sequence of its own, which starts anew each time. The
 * same code then asks the same questions in the same order and comes to the same
 * values.
 *
 * The source is one for the whole module and not one for each budget, because a
 * built-in such as `DIL.useState(Math.random)` calls the function without
 * knowing any budget. Nothing here waits for anything, so only one drawing runs
 * at a time.
 */

/** Gives the next number, from 0 up to 1. */
type RandomSource = () => number;

/**
 * The engine's numbers.
 *
 * @returns The next one.
 */
const engineRandom: RandomSource = () => Math.random();

/** What the code that runs now gets its numbers from. */
let source: RandomSource = engineRandom;

/**
 * The `Math.random` of a drawing.
 *
 * @returns The next number of the code that runs now.
 */
export const drawingRandom = (): number => source();

/**
 * Runs something whose random numbers are decided by a text.
 *
 * What ran before gets its own source back afterwards, at the place where it
 * was, also after an error. A definition is worked out in the middle of the
 * drawing or of another definition, and how many numbers it takes must not
 * change what those get.
 *
 * @param seed - The text. The same one gives the same numbers, and another one
 *   others.
 * @param run - What to run.
 * @returns What `run` returns.
 */
export function withSeed<T>(seed: string, run: () => T): T {
  const before = source;
  let seeded: RandomSource | undefined;
  // Most definitions ask for no number, so the seed is only read for the first.
  source = () => (seeded ??= sequence(seed))();
  try {
    return run();
  } finally {
    source = before;
  }
}

/**
 * Mixes the bits of a whole number, so that two numbers next to each other give
 * results with nothing in common. This is the last step of MurmurHash3.
 *
 * @param x - A whole number of 32 bits.
 * @returns Another one. No two give the same.
 */
function mix(x: number): number {
  let mixed = x ^ (x >>> 16);
  mixed = Math.imul(mixed, 0x85ebca6b);
  mixed ^= mixed >>> 13;
  mixed = Math.imul(mixed, 0xc2b2ae35);
  return mixed ^ (mixed >>> 16);
}

/**
 * A sequence of random numbers that a text decides.
 *
 * Two counters of 32 bits start at two different digests of the text. For each
 * number both are moved on by a fixed odd amount and mixed, as the generator
 * SplitMix does it, and the results give the 53 bits of a double. It is good
 * enough for a picture, and as little meant for secrets as `Math.random` itself.
 *
 * @param seed - The text.
 * @returns What gives the next number.
 */
function sequence(seed: string): RandomSource {
  let first = 0;
  let second = 0x6a09e667;
  for (let i = 0; i < seed.length; i++) {
    first = mix(first ^ seed.charCodeAt(i));
    second = mix(second + seed.charCodeAt(i));
  }
  return () => {
    first = (first + 0x9e3779b9) | 0;
    second = (second + 0x7f4a7c15) | 0;
    const high = mix(first) >>> 5;
    const low = mix(second) >>> 6;
    return (high * 2 ** 26 + low) / 2 ** 53;
  };
}
