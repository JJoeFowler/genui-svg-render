/**
 * What the shared cases cannot show about a whole answer: that the caller's own
 * values stay as they are, and that an answer made to be slow still ends soon.
 */
import { setFlagsFromString } from "node:v8";
import { runInNewContext } from "node:vm";
import { describe, expect, it } from "vitest";
import { drawingsInAnswer, ExprError } from "../src/index.js";
import { lastBefore } from "../src/genui/answer.js";

/**
 * Far above what careful code takes for any answer here, even on a busy
 * computer. Reading one of them in the square of its length would take minutes.
 */
const LONGEST_MILLISECONDS = 20_000;

/** The time Vitest gives such a test, so that its own check fails first. */
const TEST_TIMEOUT = 120_000;

describe("drawingsInAnswer", () => {
  /**
   * The same data usually goes to several answers, and to the caller's own
   * page. A drawing that sorts it in place would change what comes after.
   */
  it("drawingsInAnswer with a drawing that changes the scope leaves it alone", () => {
    // Arrange: a list of the caller's, and drawings that sort it, add to it and
    // then only read it.
    const scope = { points: [3, 1, 2] };
    const answer = [
      "<svg>{points.sort()}</svg>",
      "<svg>{(() => { points.push(4); return 1 })()}</svg>",
      "<svg>{points.join()}</svg>",
    ].join("\n");

    // Act: convert them all in one call, so that they share the scope.
    const drawings = drawingsInAnswer(answer, { scope });

    // Assert: both changes are refused, the last drawing sees the first order,
    // and so does the caller.
    expect(drawings.map(({ error }) => error?.code)).toEqual([
      "blocked",
      "blocked",
      undefined,
    ]);
    expect(drawings[2]?.svg).toContain(">3,1,2</svg>");
    expect(scope).toEqual({ points: [3, 1, 2] });
  });

  /**
   * A value of a class can run code when it is read. That is the caller's
   * mistake, so it must not look like a drawing that was refused.
   */
  it("drawingsInAnswer with a Date in its scope throws a TypeError", () => {
    // Arrange: an answer without a drawing, so the mistake is found every time
    // and not only when some drawing uses the name.
    const scope = { today: new Date(0) };

    // Act: read the answer with that scope.
    const run = () => drawingsInAnswer("No drawing here.", { scope });

    // Assert: refused as the caller's mistake.
    expect(run).toThrow(TypeError);
  });

  /**
   * Reading an answer is not counted by any budget, so only careful code keeps
   * these quick. Each repeats something whose end might be looked for again and
   * again, or runs up work that one budget each would let grow without end.
   */
  it.each([
    { name: "comments that never close", answer: "<!--".repeat(500_000) },
    { name: "code marks inside lines", answer: "a ``` ``` ".repeat(200_000) },
    { name: "code marks before empty lines", answer: "`\n\n".repeat(600_000) },
    {
      name: "spaces before a code block",
      answer: `${" ".repeat(1_000_000)}\`\`\``,
    },
    { name: "braces that never close", answer: "{".repeat(1_000_000) },
    { name: "drawings that never end", answer: "<svg ".repeat(300_000) },
    { name: "quotes that never close", answer: '<svg a="'.repeat(200_000) },
    {
      name: "loops that never close",
      answer: "{#each [1] as x}".repeat(100_000),
    },
    { name: "a drawing repeated very often", answer: loop("Array(1000000)") },
    {
      name: "loops around a drawing that is never shown",
      answer: `{#each Array(2000) as _}${loop("Array(2000)", "{#if 0}<svg/>{/if}")}{/each}`,
    },
    {
      name: "many drawings that never stop working",
      answer: "<svg>{(() => { while (true) {} })()}</svg>".repeat(50),
    },
    {
      name: "refused drawings repeated very often",
      answer: loop(
        "Array(40000)",
        `{#if missing}${"<svg/>".repeat(1000)}{/if}`,
      ),
    },
    {
      name: "a name defined again and again",
      answer:
        "<svg>{a}</svg>".repeat(25_000) + "{@body const a=1}".repeat(60_000),
    },
    {
      name: "a loop around a condition with very many branches",
      answer: loop(
        "Array(60000)",
        `{#if missing}<svg/>${"{:else if 0}".repeat(150_000)}{/if}`,
      ),
    },
    {
      name: "a loop around a condition with very many last branches",
      answer: loop(
        "Array(24000)",
        `{#if missing}<svg/>${"{:else}".repeat(280_000)}{/if}`,
      ),
    },
    {
      name: "a loop around a broken drawing before very many definitions",
      answer: loop(
        "Array(24000)",
        `{#if 1}<svg>{bad</svg>${"{@const a=1}".repeat(150_000)}{/if}`,
      ),
    },
    {
      name: "drawings that never end before very many braces",
      answer: "<svg>".repeat(64) + "{}".repeat(990_000),
    },
  ])(
    "drawingsInAnswer with $name ends soon",
    ({ answer }) => {
      // Arrange: start the clock. The table has already built the answer.
      const startedAt = performance.now();

      // Act: read it. Which drawings are refused is checked by the shared
      // cases; here any result will do.
      drawingsInAnswer(answer);
      const elapsed = performance.now() - startedAt;

      // Assert: it ended within the limit.
      expect(elapsed).toBeLessThan(LONGEST_MILLISECONDS);
    },
    TEST_TIMEOUT,
  );

  /**
   * One drawing that never stops may take a while, so that elaborate ones are
   * drawn. Fifty of them may not take fifty times as long. Counted in steps
   * and not in seconds, this doesn't depend on the computer.
   */
  it("drawingsInAnswer with many endless drawings stops after two", () => {
    // Arrange: fifty drawings that never stop, and a limit that ends one soon.
    const answer = "<svg>{(() => { while (true) {} })()}</svg>".repeat(50);

    // Act: convert the whole answer, since only that has a budget for all of
    // its drawings together.
    const drawings = drawingsInAnswer(answer, { maxSteps: 100_000 });
    const messages = drawings.map(({ error }) => error?.message ?? "");

    // Assert: two used up their own limit, and the others were not started.
    const ownLimit = messages.filter((text) => text.includes("The drawing"));
    expect(messages).toHaveLength(50);
    expect(ownLimit).toHaveLength(2);
  });

  /**
   * V8 keeps the functions that were running with an error, and with them all
   * that a refused drawing had made. An answer has many drawings, and a caller
   * keeps the list.
   */
  it("drawingsInAnswer with refused drawings doesn't keep what they made", () => {
    // Arrange: drawings that fill a list until they are refused, a way to have
    // the memory cleared, and what is in use before.
    const answer =
      "<svg>{(() => { const a = []; while (true) a.push([1]) })()}</svg>".repeat(
        3,
      );
    setFlagsFromString("--expose-gc");
    const clearMemory = runInNewContext("gc") as () => void;
    clearMemory();
    const before = process.memoryUsage().heapUsed;

    // Act: convert them and keep the result, as a caller does.
    const drawings = drawingsInAnswer(answer);
    clearMemory();
    const kept = process.memoryUsage().heapUsed - before;

    // Assert: all refused, and hardly anything kept. Each list alone takes over
    // 30 million bytes.
    expect(drawings.map(({ error }) => error?.code)).toEqual(
      Array(3).fill("too-much-work"),
    );
    expect(kept).toBeLessThan(10_000_000);
  });

  /**
   * A block inside three loops can come up any number of times after the work
   * has run out. Refusing its drawing each time would fill memory that nobody
   * counts.
   */
  it("drawingsInAnswer with a drawing in many loops refuses it only a few times", () => {
    // Arrange: a drawing that never stops, 1,000 times over, and room for two.
    const answer = `<svg>{(() => { while (true) {} })()}</svg>`;
    const around = loop(
      "Array(10)",
      loop("Array(10)", loop("Array(10)", answer)),
    );

    // Act: convert it with a limit that is soon used up.
    const drawings = drawingsInAnswer(around, { maxSteps: 2000 });

    // Assert: the two that ran, and one that stands for all the others.
    expect(drawings).toHaveLength(3);
  });

  /**
   * The SVGs are kept until the whole answer is done, so they take memory
   * together. A loop can make thousands of long ones with hardly any steps.
   */
  it("drawingsInAnswer with long drawings in a loop counts what it keeps", () => {
    // Arrange: a drawing of 1,900,000 characters, 100 times over.
    const drawing = `<svg>${"x".repeat(1_900_000)}</svg>`;

    // Act: convert them, and count the characters of all SVGs together.
    const drawings = drawingsInAnswer(loop("Array(100)", drawing));
    const kept = drawings.reduce((sum, { svg = "" }) => sum + svg.length, 0);

    // Assert: some are drawn, and together they hold no more than half of the
    // 24,000,000 an answer may make. Each is counted when it is finished and
    // again when it is kept.
    expect(kept).toBeGreaterThan(1_900_000);
    expect(kept).toBeLessThan(12_000_000);
  });

  /** Reading is not counted by any budget, so its length is limited instead. */
  it("drawingsInAnswer with a longer answer than 2,000,000 throws", () => {
    // Arrange: the longest answer that is read, and one character more.
    const longest = "a".repeat(2_000_000);

    // Act: read both. There is no drawing in them, so nothing but the length
    // can be refused.
    const drawings = drawingsInAnswer(longest);
    const run = () => drawingsInAnswer(`${longest}a`);

    // Assert: only the longer one is refused, as an answer and not a drawing.
    expect(drawings).toEqual([]);
    expect(run).toThrow(ExprError);
    expect(run).toThrow("The answer is too long");
  });
});

describe("lastBefore", () => {
  /**
   * With 60,000 definitions of a name and 25,000 drawings that read it, looking
   * at each definition takes a billion steps that no budget counts. Counted in
   * looks and not in seconds, this doesn't depend on the computer.
   */
  it("lastBefore with a million places looks at about twenty", () => {
    // Arrange: a million places, 10 apart, that count how often one is read.
    let looks = 0;
    const all = Array.from({ length: 1_000_000 }, (_, i) => ({
      get start() {
        looks += 1;
        return i * 10;
      },
    }));

    // Act: find the last one before a place between two of them.
    const found = lastBefore(all, 7_654_325);

    // Assert: the right one, after one look for each halving; a million can be
    // halved 20 times. Reading its start here is no part of the search.
    expect(looks).toBeLessThanOrEqual(20);
    expect(found).toBe(all[765_432]);
  });
});

/**
 * A loop around part of an answer.
 *
 * @param list - What it goes through, as an expression.
 * @param body - What it repeats.
 * @returns Its source.
 */
function loop(list: string, body = "<svg/>"): string {
  return `{#each ${list} as _}${body}{/each}`;
}
