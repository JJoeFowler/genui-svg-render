/** One test that fails on purpose, to show that CI notices. Never merge it. */
import { expect, test } from "vitest";

test("fails on purpose", () => {
  // Arrange: a sum whose result is known.
  const sum = 1 + 1;

  // Act and Assert: the expected value is wrong on purpose.
  expect(sum).toBe(3);
});
