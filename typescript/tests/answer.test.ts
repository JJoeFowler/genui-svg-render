/**
 * What the shared cases cannot show about a whole answer: that the caller's own
 * values stay as they are, and that an answer made to be slow still ends soon.
 */
import { setFlagsFromString } from "node:v8";
import { runInNewContext } from "node:vm";
import { describe, expect, it } from "vitest";
import { drawingsInAnswer, ExprError } from "../src/index.js";
import { stepsOfAnswer } from "../src/genui/answer.js";
import { lastBefore } from "../src/genui/places.js";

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
   * JavaScript works a definition out once, so all drawings that use a random
   * one show the same picture, such as the same stars. Here each drawing works
   * it out again. No shared case can hold a random number.
   */
  it("drawingsInAnswer with a random definition gives all drawings its value", () => {
    // Arrange: two random definitions, one that needs both of them and more
    // numbers, and a function that gives another number each time. The drawings
    // ask for them in another order, with numbers of their own in between.
    const answer = [
      "{@body const a = Math.random()}{@body const b = Math.random()}",
      "{@body const c = [b, a, ...[1, 2].map(Math.random)]}",
      "{@body const next = () => Math.random()}",
      "<svg>{[a, b, c, next(), next(), Math.random()].flat().join()}</svg>",
      "<svg>{[[Math.random(), c], [b, a]].flat(2).join()}</svg>",
    ].join("");

    // Act: convert the answer twice, as a page does that is opened again.
    const [first, second] = randomNumbers(answer);
    const [again] = randomNumbers(answer);

    // Assert: both drawings show the same values, all other numbers differ, and
    // so does everything in the second conversion.
    const [a, b, ...others] = first ?? [];
    expect(others.slice(0, 2)).toEqual([b, a]);
    expect(second?.slice(1)).toEqual([...others.slice(0, 4), b, a]);
    const each = [a, b, ...others.slice(2), second?.[0], ...(again ?? [])];
    expect(each).toHaveLength(7 + 1 + 9);
    expect(new Set(each).size).toBe(each.length - 2);
  });

  /**
   * Each round of a loop is a picture of its own, and the drawings within one
   * belong together.
   */
  it("drawingsInAnswer with a random definition in loops gives each round its own", () => {
    // Arrange: a loop in a loop around two drawings, a random definition in
    // each loop, and one in an `{#if}` inside both.
    const answer = [
      "{#each [1, 2] as i}{@body const a = Math.random()}",
      "{#each [1, 2] as j}{@body const b = Math.random()}",
      "{#if true}{@body const c = Math.random()}",
      "<svg>{[a, b, c].join()}</svg><svg>{[c, b, a].reverse().join()}</svg>",
      "{/if}{/each}{/each}",
    ].join("");

    // Act: convert it.
    const drawings = randomNumbers(answer);

    // Assert: eight drawings, of which each two that stand together are alike.
    // The outer definition has a value for each of its two rounds, and the
    // inner ones have one for each of the four.
    expect(drawings).toHaveLength(8);
    const rounds = drawings.filter((_, i) => i % 2 === 0);
    expect(drawings.filter((_, i) => i % 2 === 1)).toEqual(rounds);
    const valuesAt = (place: number) =>
      new Set(rounds.map((numbers) => numbers[place])).size;
    expect([valuesAt(0), valuesAt(1), valuesAt(2)]).toEqual([2, 4, 4]);
    expect(new Set(rounds.flat()).size).toBe(10);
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
    { name: "brackets that never close", answer: "{[".repeat(1_000_000) },
    {
      name: "tags in braces that never close",
      answer: "{(<a x=".repeat(280_000),
    },
    {
      name: "drawings in brackets that never close",
      answer: "{(<svg>".repeat(280_000),
    },
    {
      name: "texts in braces that start in each other",
      answer: '{"+'.repeat(660_000),
    },
    {
      name: "template literals that never close",
      answer: "{`${".repeat(500_000),
    },
    {
      name: "comments in braces that never close",
      answer: "{/*".repeat(660_000),
    },
    {
      name: "comments before a drawing in a condition",
      answer: `{a && ${"/**/(".repeat(300_000)}<svg/>`,
    },
    {
      name: "empty lines after very many lists",
      answer: `${"- ".repeat(500_000)}${"\n".repeat(900_000)}\`\`\``,
    },
    {
      name: "a line of dashes that is no rule",
      answer: `${"- ".repeat(900_000)}x\n\`\`\``,
    },
    {
      name: "code marks in the lines of one paragraph",
      answer: "a ` b\n".repeat(330_000),
    },
    {
      name: "backslashes before a code mark",
      answer: `${"\\".repeat(1_900_000)}\``,
    },
    {
      name: "closing tags that never end",
      answer: `{<a>${"</".repeat(999_998)}`,
    },
    {
      name: "a long name after brackets that never close",
      answer: `${"{(".repeat(2000)}<${"a".repeat(1_990_000)}"`,
    },
    {
      name: "a long space after the end of a block in tags that never close",
      answer: `${"{<a {".repeat(1500)}/a\n${" ".repeat(1_990_000)}`,
    },
    {
      name: "branches that never close in a block",
      answer: `{#if 1}${"{:else it's ".repeat(160_000)}`,
    },
    {
      name: "branches with a mistake in a block",
      answer: `{#if 1}${"{else a b}".repeat(190_000)}`,
    },
    {
      name: "branches around each other in a block",
      answer: `{#if 1}${"{:a b ".repeat(280_000)}${"}".repeat(280_000)}`,
    },
    {
      name: "a row of empty texts behind very many braces",
      answer: `${"${".repeat(480_000)}${"`".repeat(960_000)}}`,
    },
    {
      name: "numbers after a colon around each other",
      answer: `{#if 1}${"{:1 b ".repeat(280_000)}${"}".repeat(280_000)}`,
    },
    {
      name: "branches without their colon around each other",
      answer: `{#if 1}${"{else b c ".repeat(180_000)}${"}".repeat(180_000)}`,
    },
    {
      name: "branches that are read at once around each other",
      answer: `{#if 1}${"{:a,".repeat(390_000)}${"}".repeat(390_000)}`,
    },
    {
      name: "braces that share a comment and the space after it",
      answer: `${"{/ /*)".repeat(2000)}*/${" ".repeat(1_950_000)}x`,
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
   * Nobody knows what the unread rest would have said about a drawing. So none in
   * it is shown, and none in a block that it may end.
   */
  it("drawingsInAnswer gives an answer up that looks ahead too often", () => {
    // Arrange: 6,000 drawings without an end, each of which looks through the
    // rest of the answer for it. One drawing stands before them and one behind,
    // and two more before them, after the mention of a block and after a brace
    // with a condition.
    const endless = `${"<svg ".repeat(6000)}>`;

    // Act: read the answers, and the last two with one endless drawing as well.
    const codesOf = (answer: string) =>
      drawingsInAnswer(answer).map(({ error }) => error?.code ?? "shown");
    const around = codesOf(`<svg/>${endless}<svg/>`);
    const inBlock = codesOf(`{#if it's <svg/>${endless}`);
    const inShortBlock = codesOf("{#if it's <svg/><svg >");
    const inBrace = codesOf(`{a && <svg/>; ${endless}`);
    const inShortBrace = codesOf("{a && <svg/>; <svg >");

    // Assert: the drawing behind them says that the answer was given up, and the
    // one before them stays. In the others nobody knows whether the end of the
    // block or the brace would have come. In the short ones it is known not to.
    expect([around[0], around.at(-1)]).toEqual(["shown", "too-much-work"]);
    expect(inBlock).not.toContain("shown");
    expect(inBrace).not.toContain("shown");
    expect([inShortBlock[0], inShortBrace[0]]).toEqual(["shown", "shown"]);
  });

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
  it(
    "drawingsInAnswer with refused drawings doesn't keep what they made",
    () => {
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
    },
    TEST_TIMEOUT,
  );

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

describe("stepsOfAnswer", () => {
  /**
   * Twice the largest `maxSteps` is a number that stays the same when 1 is
   * taken off it, so a limit counted down from there would be wrong. No test
   * can wait for that many steps, so this looks at the number itself.
   */
  it.each([
    ["an ordinary limit", 85_000_000, 170_000_000],
    ["the largest limit", Number.MAX_SAFE_INTEGER, Number.MAX_SAFE_INTEGER],
  ])(
    "stepsOfAnswer with %s gives a number that can be counted down",
    (_, maxSteps, expected) => {
      // Act: work out what an answer may use.
      const steps = stepsOfAnswer(maxSteps);

      // Assert: twice as many where that can be counted, and otherwise the most
      // that can. Each step taken off it makes a difference.
      expect(steps).toBe(expected);
      expect(Number.isSafeInteger(steps)).toBe(true);
    },
  );
});

/**
 * The numbers that the drawings of an answer show, with commas between them.
 *
 * @param answer - The answer.
 * @returns For each drawing its numbers. One that is refused gives none.
 */
function randomNumbers(answer: string): number[][] {
  return drawingsInAnswer(answer).map(({ svg }) =>
    (/>([^<]+)</.exec(svg ?? "")?.[1] ?? "").split(",").map(Number),
  );
}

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
