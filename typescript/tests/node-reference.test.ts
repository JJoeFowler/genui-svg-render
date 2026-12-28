/**
 * The library compared with Node.js. The shared cases' results came from this
 * library or the one it was made from, so a misreading of JavaScript could be
 * recorded as right. Here a real JavaScript engine gives the answer.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { Script } from "node:vm";
import { describe, expect, it } from "vitest";
import { expandTemplate } from "../src/index.js";
import {
  caseFilePath,
  decode,
  expectedOutcome,
  loadCases,
} from "./case-format.js";
import { expandWithNode } from "./node-reference.js";

/** The repository's shared cases folder. */
const CASES_FOLDER = join(import.meta.dirname, "..", "..", "cases");

/**
 * The cases that have a result. A refusal is this library's own choice, not
 * JavaScript's.
 */
const answered = loadCases(CASES_FOLDER).filter(
  ({ raw }) => !("refuses" in raw),
);

/**
 * The cases where this library differs from JavaScript on purpose. The first
 * asks for the type of `Array`, which is a function in JavaScript and here an
 * object that holds only the safe functions. The second asks for functions of
 * `Math` that only newer engines have, and that no drawing gets.
 */
const DIFFERENT_ON_PURPOSE = [
  "names-the-type-of-each-known-name",
  "has-only-the-math-of-es2024",
];

/** The expressions with a value. */
const expressions = answered.filter(
  ({ raw }) =>
    "expr" in raw && !DIFFERENT_ON_PURPOSE.includes(String(raw["name"])),
);

/** The whole drawings kept in files. */
const drawings = answered.filter(
  ({ raw }) => typeof raw["markupFile"] === "string",
);

describe("Node.js on the shared cases", () => {
  /**
   * With no cases found, the comparisons below would pass having compared
   * nothing.
   */
  it("the lists of cases with a result are not empty", () => {
    // Arrange: far fewer than there are, so that adding or removing a case
    // doesn't matter, but far more than none.
    const fewestExpressions = 100;
    const fewestDrawings = 200;

    // Act: count the lists the comparisons below run through.
    const expressionCount = expressions.length;
    const drawingCount = drawings.length;

    // Assert: both hold enough to compare.
    expect(expressionCount).toBeGreaterThan(fewestExpressions);
    expect(drawingCount).toBeGreaterThan(fewestDrawings);
  });

  /**
   * An expected value that JavaScript doesn't give would teach every language a
   * mistake.
   */
  it.each(expressions)("Node.js gives the value of $name", (loaded) => {
    // Arrange: the case's expression as the body of a function whose parameters
    // are the names in its scope, so Node.js sees the same names.
    const scope = decode(loaded.raw["scope"] ?? {}) as Record<string, unknown>;
    // loadCases made sure that an expression case's source is a text.
    const source = decode(loaded.raw["expr"]) as string;
    // A script's result has no type; this one is the function written in it.
    const evaluate = new Script(
      `((${Object.keys(scope).join(", ")}) => (${source}\n))`,
    ).runInThisContext() as (...values: unknown[]) => unknown;

    // Act: let Node.js compute it. The library isn't used at all.
    const value = evaluate(...Object.values(scope));

    // Assert: the value the case expects, which the library gives as well.
    expect({ refused: false, output: value }).toStrictEqual(
      expectedOutcome(CASES_FOLDER, loaded),
    );
  });

  /**
   * Loops, conditions, and names in scope only show their mistakes in whole
   * drawings.
   */
  it.each(drawings)("Node.js expands $name the same way", (loaded) => {
    // Arrange: the drawing's own file, as ChatGPT or another project wrote it.
    const markup = readFileSync(
      caseFilePath(CASES_FOLDER, loaded, String(loaded.raw["markupFile"])),
      "utf8",
    );

    // Act: run it both ways. Only the template is compared, since the step
    // after it is about SVG and not about JavaScript.
    const expected = expandWithNode(markup);
    const actual = expandTemplate(markup);

    // Assert: the same text to the last digit.
    expect(actual).toBe(expected);
  });
});
