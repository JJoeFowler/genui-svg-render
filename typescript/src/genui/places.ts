/**
 * Finding places in a list that is in order, such as those of the definitions
 * of a name.
 */

/**
 * Counts how many of some places stand before another one, by halving the list
 * again and again. An answer can define a name thousands of times and read it in
 * thousands of drawings, and no budget counts this search.
 *
 * @param all - The places, in order.
 * @param place - The other one.
 * @returns The count, which is also where in the list the first one stands that
 *   does not start before it.
 */
function countBefore(all: readonly { start: number }[], place: number): number {
  let low = 0;
  let high = all.length;
  while (low < high) {
    const middle = Math.floor((low + high) / 2);
    if ((all[middle]?.start ?? place) < place) low = middle + 1;
    else high = middle;
  }
  return low;
}

/**
 * Finds the last of some places before another one.
 *
 * @param all - The places, in order.
 * @param place - The other one.
 * @returns The last that starts before it, or the first of all when none does;
 *   undefined for an empty list.
 */
export const lastBefore = <T extends { start: number }>(
  all: readonly T[],
  place: number,
): T | undefined => all[Math.max(0, countBefore(all, place) - 1)];
