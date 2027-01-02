/**
 * The library compared with Node.js. The shared cases' results came from this
 * library or the one it was made from, so a misreading of JavaScript could be
 * recorded as right. Here a real JavaScript engine gives the answer.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { Script } from "node:vm";
import { describe, expect, it } from "vitest";
import { expandTemplate, toValidSvg } from "../src/index.js";
import {
  caseFilePath,
  decode,
  expectedOutcome,
  loadCases,
} from "./case-format.js";
import {
  drawingsWithNode,
  expandWithNode,
  PAGE,
  withLastDigitsOf,
  withRoundingOf,
} from "./node-reference.js";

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
 * `Math` that only newer engines have, and that no drawing gets. JavaScript
 * refuses the last two, which have a minus right before a power; the second of
 * them is a drawing ChatGPT made.
 */
const DIFFERENT_ON_PURPOSE = [
  "names-the-type-of-each-known-name",
  "has-only-the-math-of-es2024",
  "takes-a-minus-before-a-power-for-one-before-its-result",
  "gallery-population-pyramid",
];

/**
 * How long one answer may take, in milliseconds, before it counts as stuck. A
 * picture of a million characters needs between two and three seconds on a
 * desktop computer, because the reference is written to be simple and not
 * fast. The usual five would be too close for a slow one.
 */
const ONE_ANSWER_TIMEOUT = 30_000;

/** The expressions with a value. */
const expressions = answered.filter(
  ({ raw }) =>
    "expr" in raw && !DIFFERENT_ON_PURPOSE.includes(String(raw["name"])),
);

/**
 * What makes a power. Its last digit depends on the computer and on the version
 * of Node.js. Every other result must be the same everywhere, to the last digit.
 */
const POWER = /\*\*|\bpow\b/;

/** The single drawings kept in files. */
const drawings = answered.filter(
  ({ raw }) => typeof raw["markupFile"] === "string" && raw["op"] !== "answer",
);

/** The whole answers kept in files, which ChatGPT wrote. */
const answers = answered.filter(
  ({ raw }) =>
    typeof raw["markupFile"] === "string" &&
    raw["op"] === "answer" &&
    !DIFFERENT_ON_PURPOSE.includes(String(raw["name"])),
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
    const fewestAnswers = 100;

    // Act: count the lists the comparisons below run through.
    const expressionCount = expressions.length;
    const drawingCount = drawings.length;
    const answerCount = answers.length;

    // Assert: all three hold enough to compare.
    expect(expressionCount).toBeGreaterThan(fewestExpressions);
    expect(drawingCount).toBeGreaterThan(fewestDrawings);
    expect(answerCount).toBeGreaterThan(fewestAnswers);
  });

  /**
   * An expected value that JavaScript doesn't give would teach every language a
   * mistake.
   */
  it.each(expressions)("Node.js gives the value of $name", (loaded) => {
    // Arrange: the case's expression as the body of a function whose parameters
    // are the names in its scope, so Node.js sees the same names, and the one
    // name that only the chat's page has.
    const scope = decode(loaded.raw["scope"] ?? {}) as Record<string, unknown>;
    // loadCases made sure that an expression case's source is a text.
    const source = decode(loaded.raw["expr"]) as string;
    // A script's result has no type; this one is the function written in it.
    const evaluate = new Script(
      `((${["DIL", ...Object.keys(scope)].join(", ")}) => (${source}\n))`,
    ).runInThisContext() as (...values: unknown[]) => unknown;

    // Act: let Node.js compute it. The library isn't used at all.
    const value = evaluate(PAGE, ...Object.values(scope));

    // Assert: the value the case expects, which the library gives as well. Only
    // the last digit of a power may differ.
    const expected = expectedOutcome(CASES_FOLDER, loaded);
    const wanted = expected.refused ? undefined : expected.output;
    const output = POWER.test(source) ? withRoundingOf(value, wanted) : value;
    expect({ refused: false, output }).toStrictEqual(expected);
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

  /**
   * The expected drawings of an answer were written by this library, so by
   * themselves they only show that nothing changed. Here Node.js works out the
   * definitions and loops around the drawings too, and so shows that the
   * numbers in the pictures are right.
   */
  it.each(answers)(
    "Node.js draws $name the same way",
    (loaded) => {
      // Arrange: a whole answer as ChatGPT wrote it. Most of these define names
      // outside the drawing, which a drawing by itself can't show.
      const answer = readFileSync(
        caseFilePath(CASES_FOLDER, loaded, String(loaded.raw["markupFile"])),
        "utf8",
      );
      // checkDrawings made sure that every drawing has its SVG or a refusal, and
      // no answer kept in a file has a refusal.
      const expected = expectedOutcome(CASES_FOLDER, loaded) as unknown as {
        output: { svg: string }[];
      };

      // Act: let Node.js run the answer. The library only does the last step,
      // which is about SVG and not about JavaScript.
      const drawn = drawingsWithNode(answer).map((markup) =>
        toValidSvg(markup),
      );

      // Assert: as many drawings as the case expects, in the same order, each
      // the same. Only the last digits of a number may differ, because the ones
      // Node.js gives for a power depend on the computer.
      const wanted = expected.output.map(({ svg }) => svg);
      const compared = drawn.map((svg, index) =>
        withLastDigitsOf(svg, wanted[index] ?? ""),
      );
      expect(compared).toStrictEqual(wanted);
    },
    ONE_ANSWER_TIMEOUT,
  );
});

describe("withLastDigitsOf", () => {
  /**
   * The comparison with Node.js is only worth something if it forgives the last
   * digit and nothing else. The first pair is from a real drawing, as Linux and
   * Windows gave it.
   */
  it.each([
    ["the last digit", "y 164.88210066666664", "y 164.88210066666667", true],
    ["a letter", "M 2.3333333333333335", "L 2.3333333333333335", false],
    ["a digit that counts", "y 164.88210066666664", "y 164.8821", false],
    ["a digit a little before the last", "y 2.33333333", "y 2.33333334", false],
    ["a short number", "x 48.1", "x 48.2", false],
    ["another way to write a number", "x 1.50", "x 1.5", false],
    ["almost nothing for 0", "x 1.2246467991473532e-16", "x 0", false],
    ["a side of 0", 'cx="-0.0000000001"', 'cx="0.0000000001"', false],
    [
      "a label",
      "<text>123456789012</text>",
      "<text>123456789013</text>",
      false,
    ],
    ["a long name", 'id="9007199254740990"', 'id="9007199254740991"', false],
    [
      "the number in a name",
      'id="node-0.30000000000000004"',
      'id="node-0.3"',
      false,
    ],
    [
      "the number in a reference",
      'fill="url(#a0.30000000000000004)"',
      'fill="url(#a0.3)"',
      false,
    ],
    [
      "the last digit after a name",
      'id="a0.5" cx="0.30000000000000004"',
      'id="a0.5" cx="0.3"',
      true,
    ],
    [
      "a number too many",
      "1 2.3333333333333335 4",
      "2.3333333333333335 4",
      false,
    ],
  ])(
    "with %s different gives the right verdict",
    (_, text, reference, same) => {
      // Act: bring the first text's last digits in line with the second's.
      const compared = withLastDigitsOf(text, reference);

      // Assert: the texts match now if nothing but the last digits differed, and
      // otherwise still don't.
      expect(compared === reference).toBe(same);
    },
  );
});

describe("withRoundingOf", () => {
  /**
   * The same for the value of an expression. The first pair is a power as Node.js
   * 22 and 24 give it.
   */
  it.each([
    [
      "the last digit",
      [1.5170120474077277e-308],
      [1.517012047407727e-308],
      true,
    ],
    ["a list in a list", [[0.1 + 0.2]], [[0.3]], true],
    ["a whole number", [9007199254740990], [9007199254740991], false],
    ["a sign", [-5e-324], [5e-324], false],
    ["a 0", [5e-324], [0], false],
    ["a digit that counts", [0.3000001], [0.3], false],
    ["a text", ["0.30000000000000004"], ["0.3"], false],
    ["an item too many", [0.3, 1], [0.3], false],
  ])(
    "with %s different gives the right verdict",
    (_, value, reference, same) => {
      // Act: take over what only rounding made different.
      const compared = withRoundingOf(value, reference);

      // Assert: equal now only if nothing else differed.
      expect(JSON.stringify(compared) === JSON.stringify(reference)).toBe(same);
    },
  );
});
