/**
 * What an expression can reach through the values a caller gives it. The shared
 * cases are JSON, so they can't hold what matters here: an object that
 * inherits, runs code when it's read, or changes between two calls.
 */
import { describe, expect, it } from "vitest";
import { evalExpr } from "../src/index.js";

describe("evalExpr", () => {
  /**
   * `JSON.stringify` and `Array.from` read more of an object than an expression
   * may: what it inherits, and its `toJSON`. An object of the caller's own
   * class could so give a drawing data, or run code, that the caller never
   * meant to share. Such a value is the caller's mistake, not the drawing's, so
   * it's not an `ExprError`, which callers handle by showing the drawing's
   * source.
   */
  it.each([
    {
      name: "an object that inherits data",
      // create gives any, which would switch the checks off for the whole
      // table.
      value: Object.create({ note: "inherited" }) as unknown,
    },
    { name: "a Date, which has a toJSON", value: new Date(0) },
    { name: "a Map", value: new Map([["a", 1]]) },
    { name: "a function", value: () => 1 },
    { name: "a function inside a list", value: [{ toJSON: () => 1 }] },
  ])("evalExpr with $name in its scope throws a TypeError", ({ value }) => {
    // Arrange: an expression that uses no value at all, so the mistake is found
    // every time and not only when a drawing happens to touch it.
    const source = "1";

    // Act: evaluate it with this row's value in scope.
    const run = () => evalExpr(source, { value });

    // Assert: refused as the caller's mistake.
    expect(run).toThrow(TypeError);
  });

  /**
   * The size of a list is remembered, so that using it again is quick. A caller
   * may add to a list between two calls, and the remembered size would then let
   * a drawing do far more work than its budget allows.
   */
  it("evalExpr with a list that grew since the last call charges its new size", () => {
    // Arrange: a list measured once while it's small, and then made far larger
    // than the budget used below.
    const items = [1, 2];

    /**
     * A new budget for each call, since a call uses its budget up.
     *
     * @returns Enough steps, and room for 50 values.
     */
    const smallBudget = () => ({ steps: 1000, size: 50, depth: 0 });
    evalExpr("items.includes(9)", { items }, smallBudget());
    for (let item = 0; item < 1000; item += 1) items.push(item);

    // Act: search it again with a budget that only the small list would fit.
    const run = () => evalExpr("items.includes(-1)", { items }, smallBudget());

    // Assert: refused, so the size was worked out again.
    expect(run).toThrow("too much work");
  });

  /**
   * Copying each value by itself would make one list into two that aren't
   * equal.
   */
  it("evalExpr with a value given twice sees one value", () => {
    // Arrange: a list under two names, and an equal list that isn't the same
    // one.
    const shared = [1];
    const scope = { a: shared, b: [shared], other: [1] };

    // Act: compare them the way JavaScript does, by identity.
    const value = evalExpr("[a === b[0], a === other]", scope);

    // Assert: only the shared one is the same.
    expect(value).toEqual([true, false]);
  });

  /**
   * Data read with `JSON.parse` can have a key named `__proto__`. Copied with a
   * plain assignment, it would become what the copy inherits.
   */
  it("evalExpr with a key named __proto__ keeps it as data", () => {
    // Arrange: such data. A literal in the code would set the prototype
    // instead.
    const data: unknown = JSON.parse('{"__proto__": {"note": 1}, "a": 2}');

    // Act: list the keys, and read the name that would now be inherited.
    const value = evalExpr("[Object.keys(data), data.note]", { data });

    // Assert: it's one key among the others, and nothing is inherited from it.
    expect(value).toEqual([["__proto__", "a"], undefined]);
  });
});
