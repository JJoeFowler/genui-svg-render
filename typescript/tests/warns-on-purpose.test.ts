/** A passing test with one lint warning, to show that CI notices. Never merge it. */
import { expect, test } from "vitest";

test("passes, but uses let where const belongs, on purpose", () => {
  let sum = 1 + 1;

  expect(sum).toBe(2);
});
