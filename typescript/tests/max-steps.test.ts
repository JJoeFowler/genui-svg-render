/**
 * The setting `maxSteps`: how much work a drawing may take before it is
 * refused. The shared cases check that both packages count the same steps; this
 * checks what a caller can set, and what the refusal says.
 */
import { describe, expect, it } from "vitest";
import {
  drawingBudget,
  drawingsInAnswer,
  ExprError,
  genuiSvgToSvg,
} from "../src/index.js";

/** A drawing that draws a thousand circles, which takes a few thousand steps. */
const CIRCLES = "<svg>{#each Array(1000) as _, i}<circle r={i}/>{/each}</svg>";

/** Values that are no whole number from 1 up. */
const BAD_LIMITS = [
  { name: "zero", maxSteps: 0 },
  { name: "a negative number", maxSteps: -1 },
  { name: "a number with a fraction", maxSteps: 1.5 },
  { name: "NaN", maxSteps: Number.NaN },
  { name: "Infinity", maxSteps: Number.POSITIVE_INFINITY },
  { name: "a number too large to count to", maxSteps: 2 ** 53 },
  // A caller in plain JavaScript can pass anything, such as a form's text.
  { name: "a text", maxSteps: "1000" as unknown as number },
];

describe("maxSteps", () => {
  /** Without this the setting could be ignored and nobody would notice. */
  it("genuiSvgToSvg with a low maxSteps refuses what the default draws", () => {
    // Arrange: a limit far below what the drawing takes.
    const maxSteps = 100;

    // Act: convert it with the default, then with that limit. The first shows
    // that nothing else about the drawing is refused.
    const drawn = genuiSvgToSvg(CIRCLES);
    const run = () => genuiSvgToSvg(CIRCLES, { maxSteps });

    // Assert: drawn, then refused with a message that names the setting, so a
    // reader knows what to change.
    expect(drawn).toContain('r="999"');
    expect(run).toThrow(ExprError);
    expect(run).toThrow("maxSteps");
  });

  /** A caller who has the time can draw what was refused. */
  it("genuiSvgToSvg with a higher maxSteps draws what a low one refuses", () => {
    // Arrange: a limit that is too low, and one that is high enough.
    const low = 100;
    const high = 1_000_000;

    // Act: convert the same drawing with each, so that only the setting differs.
    const refused = () => genuiSvgToSvg(CIRCLES, { maxSteps: low });
    const drawn = genuiSvgToSvg(CIRCLES, { maxSteps: high });

    // Assert: only the higher one draws it.
    expect(refused).toThrow(ExprError);
    expect(drawn).toContain('r="999"');
  });

  /** Each drawing of an answer has the limit, and one refusal stops no other. */
  it("drawingsInAnswer with a low maxSteps refuses only the heavy drawing", () => {
    // Arrange: a heavy drawing and a light one, and a limit between them.
    const answer = `${CIRCLES}\n<svg/>`;

    // Act: convert the answer in one call, so that both drawings get the limit
    // from the same option.
    const [heavy, light] = drawingsInAnswer(answer, { maxSteps: 500 });

    // Assert: the first is refused, naming the setting, and the second drawn.
    expect(heavy?.error?.code).toBe("too-much-work");
    expect(heavy?.error?.message).toContain("maxSteps");
    expect(light?.svg).toBeDefined();
  });

  /** Many drawings just below the limit would otherwise take without end. */
  it("drawingsInAnswer with many drawings below maxSteps stops at twice it", () => {
    // Arrange: the same drawing six times, and a limit with room for one but
    // not for two of them.
    const answer = CIRCLES.repeat(6);

    // Act: convert the answer in one call, since only that adds the drawings up.
    const drawings = drawingsInAnswer(answer, { maxSteps: 4000 });

    // Assert: the first is drawn, and the last is refused because of the others,
    // which its message says.
    expect(drawings[0]?.svg).toBeDefined();
    expect(drawings.at(-1)?.error?.message).toContain("The answer needs");
  });

  /**
   * A wrong limit is the caller's mistake. As a refusal it would look like a
   * bad drawing, and as "no limit" it would let one go on for ever.
   */
  it.each(BAD_LIMITS)("maxSteps with $name throws a RangeError", (each) => {
    // Arrange: every function that takes the limit. The answer has no drawing,
    // so the mistake must be found even then.
    const { maxSteps } = each;
    const calls = [
      () => genuiSvgToSvg("<svg/>", { maxSteps }),
      () => drawingsInAnswer("No drawing here.", { maxSteps }),
      () => drawingBudget(maxSteps),
    ];

    // Act and Assert: each throws it as a mistake of the caller, not as an
    // `ExprError`, and names the setting.
    for (const call of calls) {
      expect(call).toThrow(RangeError);
      expect(call).toThrow("maxSteps");
    }
  });
});
