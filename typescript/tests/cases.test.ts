/**
 * The shared cases in `cases/`, run against this library. They hold the
 * behavior every implementation must have, so a test belongs there, and not
 * here, whenever it can be written as an input and what it must give;
 * `cases/README.md` describes the format.
 */
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import * as library from "../src/index.js";
import { expectedOutcome, loadCases, runCase } from "./case-format.js";

/** The repository's shared cases folder. */
const CASES_FOLDER = join(import.meta.dirname, "..", "..", "cases");

/**
 * The longest a refusal may take, in milliseconds. A desktop computer needs
 * under two seconds for the slowest of these cases, and GitHub's computers have
 * taken four. A limit that doesn't work would let a case run for minutes.
 */
const MAXIMUM_REFUSAL_MILLISECONDS = 20_000;

/**
 * How long one case may take, in milliseconds, before it counts as stuck. The
 * slowest is a drawing that works out thousands of points. It needs about two
 * seconds on a desktop computer, and the usual five would be too close for a
 * slow one. How soon a refusal must come is checked by itself.
 */
const ONE_CASE_TIMEOUT = 30_000;

/**
 * How long all cases together may take, in milliseconds. They need about ten
 * seconds on a desktop computer, most of it for the large drawings in
 * `cases/gallery/`.
 */
const ALL_CASES_TIMEOUT = 120_000;

/** Every shared case; loading throws on any case that would be skipped. */
const cases = loadCases(CASES_FOLDER);

/** The built-in objects an expression can get near. */
const BUILT_INS = [
  Math,
  JSON,
  Object,
  Object.prototype,
  Array,
  Array.prototype,
  String,
  String.prototype,
  Number,
  Number.prototype,
  Function.prototype,
];

/**
 * Each built-in's own properties and their values, as they are now.
 *
 * @returns For each object of `BUILT_INS`, in that order, pairs of a key and
 *   its value. A getter counts as undefined and is not run.
 */
const builtInProperties = () =>
  BUILT_INS.map((builtIn) =>
    Reflect.ownKeys(builtIn).map((key): [PropertyKey, unknown] => [
      key,
      Object.getOwnPropertyDescriptor(builtIn, key)?.value,
    ]),
  );

describe("shared cases", () => {
  /** Each case is one thing an implementation must do; its file says why. */
  it.each(cases)(
    "runCase with $name gives its expected result ($guards)",
    (loaded) => {
      // Arrange: what the case file says must happen. It's read before the
      // library runs, so nothing the library does can affect it.
      const expected = expectedOutcome(CASES_FOLDER, loaded);

      // Act: run the case and time it. The time matters only for refusals,
      // whose purpose is to stop a drawing before it takes too long.
      const startedAt = performance.now();
      const actual = runCase(CASES_FOLDER, loaded, library);
      const elapsedMilliseconds = performance.now() - startedAt;

      // Assert: the same value, output, or reason. A refusal must also come in
      // time, since one that takes minutes protects nobody.
      expect(actual).toStrictEqual(expected);
      if (actual.refused)
        expect(elapsedMilliseconds).toBeLessThan(MAXIMUM_REFUSAL_MILLISECONDS);
    },
    ONE_CASE_TIMEOUT,
  );

  /**
   * Some cases try to change a built-in, such as borrowing an array method to
   * write to `Math`. A refusal alone would not show that nothing was written
   * first.
   */
  it(
    "runCase with every case leaves the built-in objects unchanged",
    () => {
      // Arrange: every property of the built-ins as it is now. They belong to the
      // whole page, so a change would reach far beyond the drawing.
      const before = builtInProperties();

      // Act: run every case in one go, those that try to change a built-in among
      // them. Their results are checked by the test above.
      for (const loaded of cases) runCase(CASES_FOLDER, loaded, library);

      // Assert: the same properties with the same values, so nothing was added,
      // removed, or replaced.
      expect(builtInProperties()).toStrictEqual(before);
    },
    ALL_CASES_TIMEOUT,
  );
});
