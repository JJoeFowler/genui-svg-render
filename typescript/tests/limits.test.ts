/**
 * What the shared cases cannot show about the work limit: that something is
 * charged before it is built or while it is being built, not after. A case sees
 * only the refusal, which comes either way.
 *
 * Every input is small, so a test whose limit is lost fails in at most a few
 * seconds instead of hanging or filling memory.
 */
import { describe, expect, it } from "vitest";
import {
  evalExpr,
  ExprError,
  drawingsInAnswer,
  expandTemplate,
  genuiSvgToSvg,
  toValidSvg,
} from "../src/index.js";
import { drawingBudget } from "../src/genui/budget.js";
import { noteScope, share } from "../src/genui/containers.js";
import { evalInDrawing } from "../src/genui/expr.js";

/** More steps than any input here takes, so only `size` can run out. */
const ENOUGH_STEPS = 1_000_000;

/**
 * More than a drawing's whole budget, so making this many items must be
 * refused.
 */
const OVER_BUDGET = 10_000_000;

/**
 * How far past its limit an expression went before it was refused. Text or
 * items charged only once they are all built overshoot by all of them; charged
 * piece by piece, by one piece at most.
 *
 * @param source - An expression that must be refused.
 * @param scope - The names it can see.
 * @param size - The size it is allowed.
 * @returns How much more than that was charged, in items or characters.
 */
function overshoot(
  source: string,
  scope: Record<string, unknown>,
  size: number,
): number {
  const budget = { steps: ENOUGH_STEPS, size, depth: 0 };
  expect(() => evalExpr(source, scope, budget)).toThrow(ExprError);
  return -budget.size;
}

/**
 * How long `run` takes, in milliseconds.
 *
 * @param run - What to time. Its result is not used.
 * @returns The time on the wall clock, so another busy program can only make it
 *   longer.
 */
function milliseconds(run: () => unknown): number {
  const startedAt = performance.now();
  run();
  return performance.now() - startedAt;
}

describe("evalExpr", () => {
  /**
   * A caller can use one budget for several expressions, and an answer does so
   * for its drawings. After -Infinity or NaN nothing could be added up again.
   * The shared cases count everything below 0 as 0, so they can't see it.
   */
  it.each([
    "'x'.padEnd(Infinity)",
    "'x'.padStart(Infinity, 'ab')",
    "'ab'.repeat(1e308)",
    "Array.from({length: Infinity})",
  ])("evalExpr with %s leaves a number in the budget", (source) => {
    // Arrange: a budget that is large enough for everything before the request.
    const budget = { steps: 1000, size: 1000, depth: 0 };

    // Act: ask for more than there can be.
    const run = () => evalExpr(source, {}, budget);

    // Assert: refused, and what is left is a whole number below 0.
    expect(run).toThrow(ExprError);
    expect(budget.size).toBe(-(2 ** 53));
  });

  /**
   * `flatMap` copies every array its function returns, so a short expression
   * returning one shared array thousands of times fills gigabytes unless each
   * copy is charged as it's made. Counting the calls shows when it stopped.
   */
  it("evalExpr with flatMap returning a large array stops at the item past the limit", () => {
    // Arrange: 50 items that each become the same 1,000, five times the limit,
    // through a function of the caller's, which can count its calls.
    let calls = 0;
    const thousand = Array.from({ length: 1000 }, () => 0);
    const scope = {
      items: Array.from({ length: 50 }, () => 0),
      expand: () => {
        calls += 1;
        return thousand;
      },
    };
    const budget = { steps: ENOUGH_STEPS, size: 10_000, depth: 0 };

    // Act and Assert: refused. This alone proves little, since charging the
    // finished result would refuse it too.
    expect(() =>
      evalInDrawing("items.flatMap(expand).length", scope, budget),
    ).toThrow(ExprError);

    // Assert: the tenth array no longer fits beside the list itself; charging
    // the finished result would have made all 50 calls.
    expect(calls).toBe(10);
  });

  /**
   * `JSON.stringify` can write far more than its value holds. Each row is one
   * way, and each would fill memory if its whole text were written before any
   * of it was charged.
   */
  it.each([
    {
      name: "a replacer returning a long text for every item",
      source: "JSON.stringify(items, (key, v) => key === '' ? v : long)",
      largestPiece: 1000,
    },
    {
      name: "a long key on an object shown many times",
      source: "JSON.stringify(items.map(() => keyed))",
      largestPiece: 1001,
    },
    {
      name: "indentation of deeply nested arrays",
      source: "JSON.stringify(items.map(() => nested), null, 10)",
      largestPiece: 2 * 10 * 51,
    },
  ])(
    "evalExpr with JSON.stringify and $name stops at the piece past the limit",
    ({ source, largestPiece }) => {
      // Arrange: 100 items, and per item about 1,000 characters or, for the
      // nested arrays, 50 levels indented by up to 10 more each.
      const long = "x".repeat(1000);
      let nested: unknown = 1;
      for (let level = 0; level < 50; level += 1) nested = [nested];
      const scope = {
        items: Array.from({ length: 100 }, () => 0),
        long,
        keyed: { [long]: 1 },
        nested,
      };

      // Act: run it with room for about a quarter of the text, so that there is
      // plenty left to write after the limit is passed.
      const past = overshoot(source, scope, 25_000);

      // Assert: past the limit by one piece at most, not by the other 75,000.
      expect(past).toBeLessThanOrEqual(largestPiece);
    },
  );

  /**
   * A declaration may have any number of names. Handing them all to one call,
   * as `push(...names)` does, fails past about a hundred thousand.
   */
  it("evalExpr with a declaration of 200,000 names declares them all", () => {
    // Arrange: a pattern with that many names, and a list that fills only the
    // first two.
    const names = Array.from(
      { length: 200_000 },
      (_, index) => `n${String(index)}`,
    );
    const source = `(() => { const [${names.join()}] = [4, 5]; return n1 })()`;

    // Act: declare them and read the second.
    const value = evalExpr(source);

    // Assert: it has its value from the list.
    expect(value).toBe(5);
  });

  /**
   * An object with no items but many other properties can stand in for a list,
   * inside a loop. Copying the whole object to be sure of its length would cost
   * all of those properties each time.
   */
  it("evalExpr with Array.from of an object reads only its length and items", () => {
    // Arrange: a list-like object that records reading its other property.
    let otherReads = 0;
    const list = {
      length: 1,
      0: "a",
      get other() {
        otherReads += 1;
        return 0;
      },
    };

    // Act: make an array through the evaluator's own `Array.from`. The budget's
    // charge for the argument reads every property once, before the copy.
    const items = evalInDrawing("Array.from(list)", { list }, drawingBudget());

    // Assert: the right item, and no read beyond that charge.
    expect(items).toEqual(["a"]);
    expect(otherReads).toBe(1);
  });

  /**
   * A length can be a value that changes each time it's read. Read once to
   * charge it and again to make the array, it could be charged for a few items
   * and make millions.
   */
  it("evalExpr with Array.from and a changing length reads the length once", () => {
    // Arrange: a length that is 2 when first read and over the budget
    // afterwards.
    let reads = 0;
    const n = { valueOf: () => (reads++ === 0 ? 2 : OVER_BUDGET) };

    // Act: make an array of that length through the evaluator, which has to
    // read the length both to charge it and to use it.
    const items = evalInDrawing(
      "Array.from({ length: n })",
      { n },
      drawingBudget(),
    );

    // Assert: the first reading is the only one, and the one used.
    expect(items).toEqual([undefined, undefined]);
    expect(reads).toBe(1);
  });

  /**
   * A caller may use one budget for several expressions. A refused call that
   * still counted as running would use up the depth of all that follow.
   */
  it("evalExpr with calls nested too deeply leaves the budget's depth as it was", () => {
    // Arrange: a budget of the caller's, and a function that calls itself for
    // ever, so it's the depth that refuses it.
    const budget = { steps: ENOUGH_STEPS, size: ENOUGH_STEPS, depth: 0 };

    // Act: let it be refused.
    expect(() => evalExpr("(f => f(f))(f => f(f))", {}, budget)).toThrow(
      "nested too deeply",
    );

    // Assert: no call is still counted, so the next expression starts at zero.
    expect(budget.depth).toBe(0);
  });

  /**
   * A budget worked out by the caller can end up as NaN, which is never below
   * zero: checked the simple way, it would allow any amount of work. A shared
   * case can't hold such a budget, since JSON has no NaN.
   */
  it.each([
    { name: "steps", budget: { steps: Number.NaN, size: 100, depth: 0 } },
    { name: "size", budget: { steps: 100, size: Number.NaN, depth: 0 } },
  ])("evalExpr with a budget whose $name is NaN refuses", ({ budget }) => {
    // Arrange: a budget that's in order but for this row's part.

    // Act: evaluate something that any real budget allows.
    const run = () => evalExpr("1 + 1", {}, budget);

    // Assert: refused, as with nothing left. Doing the work would mean the
    // limit is off.
    expect(run).toThrow("too much work");
  });
});

/**
 * The refusal that something ends with.
 *
 * @param run - Must be refused.
 * @returns The error.
 * @throws Error when it isn't.
 */
function refusalOf(run: () => unknown): ExprError {
  try {
    run();
  } catch (error) {
    if (error instanceof ExprError) return error;
  }
  throw new Error("Nothing was refused");
}

/**
 * Runs something with a part of the call stack already used up.
 *
 * @param calls - How many calls to be inside of.
 * @param run - What to run there.
 * @returns What `run` returns.
 */
function insideCalls<T>(calls: number, run: () => T): T {
  return calls === 0 ? run() : insideCalls(calls - 1, run);
}

describe("genuiSvgToSvg", () => {
  /**
   * A caller may be deep in calls of its own, and then there is less of the
   * stack left. Writing an array with a call for each array inside it needs
   * thousands, and gave an error that says nothing about the drawing.
   */
  it("genuiSvgToSvg with an array 2,700 deep needs no more calls than a flat one", () => {
    // Arrange: the array, and how many of these calls the stack has room for,
    // to the nearest 500.
    const markup =
      "<svg>{(() => { let a = [7]; for (let i = 0; i < 2700; i++) a = [a]; " +
      "return a })()}</svg>";
    let room = 0;
    try {
      for (; ; room += 500) insideCalls(room + 500, () => 0);
    } catch {
      // The stack is full, so `room` is what fitted before.
    }

    // Act: draw it with a seventh of the stack left.
    const svg = insideCalls(Math.floor((room * 6) / 7), () =>
      genuiSvgToSvg(markup),
    );

    // Assert: the 7 in the middle is there. One call for each array does not
    // fit in what is left.
    expect(svg).toContain(">7</svg>");
  });
});

describe("share", () => {
  /**
   * A loop around a drawing can give the same function on each of thousands of
   * rounds, and a function can see thousands of names. No budget counts what
   * marking them takes, so it may happen once only.
   */
  it("share with the same function again doesn't go through its names again", () => {
    // Arrange: a function, and the names it can see, which count how often
    // someone goes through them.
    let looks = 0;
    const scope = new Proxy<Record<string, unknown>>(
      { a: 1, b: 2 },
      {
        ownKeys: (names) => {
          looks += 1;
          return Reflect.ownKeys(names);
        },
      },
    );
    const fn = () => 1;
    noteScope(fn, scope);

    // Act: share it as three rounds of a loop do.
    for (let round = 0; round < 3; round += 1) share(fn);

    // Assert: the first round went through the names, and the others did not.
    expect(looks).toBe(1);
  });
});

describe("expandTemplate", () => {
  /**
   * Empty text makes no markup, so it costs no size. A drawing can show a long
   * list of it any number of times, and keeping each one would fill gigabytes
   * that nobody counts.
   */
  it("expandTemplate with very many empty texts keeps none of them", () => {
    // Arrange: a list of 1,000 empty texts that the drawing shows 40 times, and
    // a count of the empty texts that are put in any list on the way. What is
    // in use in between cannot be measured from outside, as a drawing takes no
    // functions of the caller's.
    const scope = { empty: Array.from({ length: 1000 }, () => "") };
    const markup = "<svg>{#each Array(40) as _}{empty}{/each}</svg>";
    let kept = 0;
    const push = Array.prototype.push;
    Array.prototype.push = function (...items: unknown[]): number {
      if (items.includes("")) kept += 1;
      return push.apply(this, items);
    };

    // Act: run the drawing, and give lists their own method back in any case.
    let svg: string;
    try {
      svg = expandTemplate(markup, drawingBudget(), scope);
    } finally {
      Array.prototype.push = push;
    }

    // Assert: nothing was written, and none of the 40,000 that were shown was
    // kept. The 1,000 are those of the list itself, which a drawing gets its own
    // copy of.
    expect(svg).toBe("<svg></svg>");
    expect(kept).toBe(1000);
  });
});

describe("what a refusal keeps", () => {
  /**
   * A caller keeps errors for a report. V8 keeps the functions that were
   * running with an error, until its stack is read, and with them all that the
   * drawing had made. Which functions those are can be read in the stack.
   */
  it.each([
    {
      name: "evalExpr",
      refuse: () => refusalOf(() => evalExpr("nowhere")),
    },
    {
      name: "expandTemplate",
      refuse: () => refusalOf(() => expandTemplate("{nowhere}")),
    },
    {
      name: "genuiSvgToSvg",
      refuse: () => refusalOf(() => genuiSvgToSvg("<svg>{nowhere}</svg>")),
    },
    {
      name: "drawingsInAnswer",
      refuse: () => drawingsInAnswer("<svg>{nowhere}</svg>")[0]?.error,
    },
  ])("a refusal of $name doesn't keep the functions that ran", ({ refuse }) => {
    // Arrange: the row's drawing, refused deep inside the evaluator.

    // Act: get the refusal as a caller does.
    const error = refuse();

    // Assert: it was made where the work was started. An error from inside
    // names the evaluator's own functions, and one that has it as its cause
    // keeps them too.
    expect(error?.code).toBe("unknown-name");
    expect(error?.stack).toContain("asRefusal");
    expect(error?.stack).not.toMatch(/lookup|evaluate/);
    expect(error?.cause).toBeUndefined();
  });

  /**
   * A name can be as long as the drawing, and an answer can give tens of
   * thousands of refusals that each quote it.
   */
  it("a refusal that quotes a long name keeps only its start", () => {
    // Arrange: a name of 100,000 letters.
    const name = "n".repeat(100_000);

    // Act: get the refusal, whose message says that there is no such name.
    const { message } = refusalOf(() => evalExpr(name));

    // Assert: 200 characters, and the sign that something was left out.
    expect(message).toMatch(/^.{200}…$/);
  });
});

/**
 * A long word that must be read once; read again from every letter, it takes
 * over a second.
 */
const LONG = 50_000;

/**
 * Far above what reading `LONG` characters once takes, far below reading it
 * that often.
 */
const QUICK_MILLISECONDS = 250;

describe("long names in a template", () => {
  /**
   * A pattern that starts again from every letter or parenthesis takes the
   * square of the length: 1,000,000 characters don't end in 15 seconds, and a
   * drawing may have 2,000,000.
   */
  it.each([
    {
      name: "an attribute name",
      run: () => {
        expect(() => expandTemplate(`<a ${"a".repeat(LONG)}{1}/>`)).toThrow(
          "A value without a name",
        );
      },
    },
    {
      name: "an #each key full of brackets",
      run: () => expandTemplate(`{#each [1] as x ${"(".repeat(LONG)})}{/each}`),
    },
    {
      name: "a comment again and again after a long name",
      run: () =>
        expandTemplate(`<a ${"a".repeat(LONG)}${"{/**/}".repeat(LONG / 10)}/>`),
    },
    {
      name: "spaces after the comma of an #each",
      run: () => {
        expect(() =>
          expandTemplate(`{#each [1] as x,${" ".repeat(LONG)}!}{/each}`),
        ).toThrow("Bad #each");
      },
    },
    {
      name: "a document type with comments that never close",
      run: () => toValidSvg(`<!DOCTYPE [${"<!--".repeat(LONG)}`),
    },
    {
      name: "a tag name that never closes",
      run: () => toValidSvg(`<${"a".repeat(LONG)}`),
    },
    {
      name: "HTML comments that never close",
      run: () => expandTemplate("<!--".repeat(LONG)),
    },
    {
      name: "a comment before every number of a list",
      run: () => expandTemplate(`{[${"/**/1,".repeat(LONG / 10)}].length}`),
    },
    {
      name: "HTML comments that never close, in finished markup",
      run: () => toValidSvg("<!--".repeat(LONG)),
    },
    {
      name: "an attribute name with no value after its =",
      run: () => toValidSvg(`<a ${"a".repeat(LONG)}=>`),
    },
    {
      name: "space before a mark that starts no attribute",
      run: () => toValidSvg(`<a${" ".repeat(LONG)}=>`),
    },
    {
      name: "space inside a quoted value",
      run: () => toValidSvg(`<a b="${" ".repeat(LONG)}c">`),
    },
  ])("a template with $name reads it once", ({ run }) => {
    // Arrange: this row's input. It is long, and nothing in it ends what was
    // begun, so a pattern that starts again from every character shows.

    // Act: time the whole public call, since each pattern is private to its
    // module.
    const elapsed = milliseconds(run);

    // Assert: quick enough that the length was not squared. Reading it once for
    // each letter takes over a second, about four times this limit.
    expect(elapsed).toBeLessThan(QUICK_MILLISECONDS);
  });
});
