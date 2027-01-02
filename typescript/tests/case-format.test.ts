/**
 * The checks on the shared case files. A runner that skipped a case it could
 * not read would pass while testing nothing, so each way a file can break the
 * format must stop the run. These are tests of the runner, so they cannot be
 * shared cases themselves.
 */
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import {
  CaseFormatError,
  decode,
  expectedOutcome,
  type Implementation,
  loadCases,
  runCase,
} from "./case-format.js";

/** A case that is in order, to build broken ones from. */
const GOOD = { name: "adds", guards: "sums break", expr: "1+1", value: 2 };

/** The folders made by the test that is running. */
const folders: string[] = [];

/**
 * A new cases folder holding these files.
 *
 * @param files - The text of each file, by its path in the folder.
 * @returns The folder's full path. It is deleted after the test.
 */
const casesFolder = (files: Record<string, string>): string => {
  const folder = mkdtempSync(join(tmpdir(), "genui-cases-"));
  folders.push(folder);
  for (const [name, text] of Object.entries(files)) {
    mkdirSync(dirname(join(folder, name)), { recursive: true });
    writeFileSync(join(folder, name), text);
  }
  return folder;
};

/**
 * These cases as the text of a `.jsonl` file.
 *
 * @param cases - The cases, which may be broken on purpose.
 * @returns One line of JSON for each.
 */
const lines = (...cases: object[]): string =>
  cases.map((each) => `${JSON.stringify(each)}\n`).join("");

afterEach(() => {
  for (const folder of folders.splice(0))
    rmSync(folder, { recursive: true, force: true });
});

describe("loadCases", () => {
  /** The control for the tests below: what they break is otherwise accepted. */
  it("loadCases with a case in order returns it", () => {
    // Arrange: one good case, and beside it a README, which the real folder has
    // too and which must not be taken for a case or for a stray file.
    const folder = casesFolder({ "a.jsonl": lines(GOOD), "README.md": "x" });

    // Act: load the folder with every check on, the same way the real cases are
    // loaded.
    const names = loadCases(folder).map((loaded) => loaded.name);

    // Assert: the one case, by its name. If this failed, the errors expected in
    // the tests below could come from anything.
    expect(names).toEqual(["adds"]);
  });

  /**
   * Each of these would otherwise leave a case, or part of one, silently
   * untested.
   */
  it.each([
    {
      name: "an unknown field",
      files: { "a.jsonl": lines({ ...GOOD, valeu: 3 }) },
      message: "unknown field valeu",
    },
    {
      name: "a repeated name",
      files: { "a.jsonl": lines(GOOD, GOOD) },
      message: "repeated name adds",
    },
    {
      name: "a file with no cases",
      files: { "a.jsonl": lines(GOOD), "b.jsonl": "" },
      message: "holds no cases",
    },
    {
      name: "no expected result",
      files: { "a.jsonl": lines({ ...GOOD, value: undefined }) },
      message: "exactly one expected result",
    },
    {
      name: "a drawing no case names",
      files: { "a.jsonl": lines(GOOD), "b.genui": "<svg/>" },
      message: "no case names it",
    },
    {
      name: "a file of another kind",
      files: { "a.jsonl": lines(GOOD), "b.json": "[]" },
      message: "not a kind of file",
    },
    {
      name: "a license outside suites",
      files: { "a.jsonl": lines(GOOD), "LICENSE-MIT": "text" },
      message: "not a kind of file",
    },
    {
      name: "a named file that is missing",
      files: {
        "a.jsonl": lines({
          name: "b",
          guards: "g",
          op: "drawing",
          markupFile: "b.genui",
          refuses: "syntax",
        }),
      },
      message: "does not exist",
    },
    {
      name: "a limit on steps written as a text",
      files: {
        "a.jsonl": lines({
          name: "b",
          guards: "g",
          op: "drawing",
          markup: "<svg/>",
          options: { maxSteps: "5" },
          refuses: "syntax",
        }),
      },
      message: "bad option maxSteps",
    },
    {
      name: "a limit on steps for literal markup",
      files: {
        "a.jsonl": lines({
          name: "b",
          guards: "g",
          op: "valid",
          markup: "<svg/>",
          options: { maxSteps: 5 },
          refuses: "syntax",
        }),
      },
      message: "bad option maxSteps",
    },
    {
      name: "an unknown refusal code",
      files: {
        "a.jsonl": lines({ name: "c", guards: "g", expr: "1", refuses: "no" }),
      },
      message: "unknown refusal code",
    },
    {
      name: "a budget on a drawing",
      files: {
        "a.jsonl": lines({
          name: "d",
          guards: "g",
          op: "drawing",
          markup: "<svg/>",
          svg: "<svg/>",
          budget: { steps: 1 },
        }),
      },
      message: "budget is for expand only",
    },
    {
      name: "a budget left of a drawing",
      files: {
        "a.jsonl": lines({
          name: "d",
          guards: "g",
          op: "drawing",
          markup: "<svg/>",
          svg: "<svg/>",
          budgetLeft: { steps: 1 },
        }),
      },
      message: "budgetLeft is for expand only",
    },
    {
      name: "a budget left that says nothing",
      files: {
        "a.jsonl": lines({
          name: "d",
          guards: "g",
          expr: "1",
          value: 1,
          budgetLeft: {},
        }),
      },
      message: "budgetLeft is empty",
    },
    {
      name: "a budget left with an unknown field",
      files: {
        "a.jsonl": lines({
          name: "d",
          guards: "g",
          expr: "1",
          value: 1,
          budgetLeft: { depth: 1 },
        }),
      },
      message: "unknown budgetLeft field depth",
    },
    {
      name: "an answer that expects one SVG",
      files: {
        "a.jsonl": lines({
          name: "e",
          guards: "g",
          op: "answer",
          markup: "<svg/>",
          svg: "<svg/>",
        }),
      },
      message: "an answer gives drawings",
    },
    {
      name: "a drawing of an answer without a result",
      files: {
        "a.jsonl": lines({
          name: "f",
          guards: "g",
          op: "answer",
          markup: "<svg/>",
          drawings: [{ start: 0, end: 6 }],
        }),
      },
      message: "needs svg or refuses",
    },
    {
      name: "a drawing of an answer with two results",
      files: {
        "a.jsonl": lines({
          name: "i",
          guards: "g",
          op: "answer",
          markup: "<svg/>",
          drawings: [{ start: 0, end: 6, svg: "<svg/>", svgFile: "i.svg" }],
        }),
        "i.svg": "<svg/>",
      },
      message: "needs svg or refuses",
    },
    {
      name: "a drawing of an answer whose file is missing",
      files: {
        "a.jsonl": lines({
          name: "j",
          guards: "g",
          op: "answer",
          markup: "<svg/>",
          drawings: [{ start: 0, end: 6, svgFile: "j.svg" }],
        }),
      },
      message: "j.svg does not exist",
    },
    {
      name: "a scope for literal markup",
      files: {
        "a.jsonl": lines({
          name: "h",
          guards: "g",
          op: "valid",
          markup: "<svg/>",
          scope: { x: 1 },
          svg: "<svg/>",
        }),
      },
      message: "literal markup has no scope",
    },
    { name: "no file at all", files: {}, message: "No cases found" },
  ])("loadCases with $name throws", ({ files, message }) => {
    // Arrange: a folder with this row's one mistake. Where a second file is
    // needed, it's a good one, so it can't be what is refused.
    const folder = casesFolder(files);

    // Act: load it inside a function, so that the error can be looked at twice
    // below.
    const load = () => loadCases(folder);

    // Assert: the error made for this, with a message that names the mistake.
    // Another message would mean that the folder was refused for something
    // else.
    expect(load).toThrow(CaseFormatError);
    expect(load).toThrow(message);
  });
});

describe("decode", () => {
  /** A misspelled tag read as a plain object would change what a case tests. */
  it("decode with an unknown tag throws", () => {
    // Arrange: a tag with one letter missing, the mistake a person is most
    // likely to make and least likely to see.
    const json = { $undefned: true };

    // Act: decode it directly, so that no other check on the case files can
    // refuse it first.
    const run = () => decode(json);

    // Assert: the error made for this. Returning the object as it is would let
    // the case run with a value its author didn't mean.
    expect(run).toThrow(CaseFormatError);
  });
});

/** What the stand-in implementation throws to refuse an input. */
class StandInError extends Error {
  /** A code that no other failure in these tests has. */
  readonly code = "unknown-name";
}

/**
 * An implementation with only an evaluator, which answers with what it was
 * given, so a test can see what a case passed to it.
 */
const EVALUATOR_ONLY: Implementation = {
  evalExpr: (source, scope, budget) => ({ source, scope, budget }),
  ExprError: StandInError,
};

/**
 * The first case of a folder holding these files, with the folder.
 *
 * @param files - The text of each file, by its path in the folder.
 * @returns The folder's path and the case.
 * @throws Error when the folder holds no case, a mistake in the test itself.
 */
const onlyCase = (files: Record<string, string>) => {
  const folder = casesFolder(files);
  const [loaded] = loadCases(folder);
  if (!loaded) throw new Error("The test's folder holds no case");
  return { folder, loaded };
};

describe("loadCases with files from another project", () => {
  /** Their license has to stay beside them, and is not a case. */
  it("loadCases with a license under suites reads the cases and not the license", () => {
    // Arrange: a suite with one case and, in the suite's own folder, its
    // license. A license anywhere else is refused, which a row above checks.
    const folder = casesFolder({
      "suites/s.jsonl": lines(GOOD),
      "suites/s/LICENSE-MIT": "text",
    });

    // Act: load the folder, which refuses every kind of file it doesn't know.
    const cases = loadCases(folder);

    // Assert: the one case, and no error. Reading the license as a case, or
    // refusing it, would each stop the run.
    expect(cases.map(({ file }) => file)).toEqual(["suites/s.jsonl"]);
  });
});

describe("runCase", () => {
  /** A case's scope or budget silently dropped would change what it tests. */
  it("runCase with an expression case passes its decoded parts on", () => {
    // Arrange: a case that uses each part in the form that needs work: a source
    // written as a repetition, a value with a tag, and a budget that sets only
    // the size.
    const { folder, loaded } = onlyCase({
      "a.jsonl": lines({
        name: "a",
        guards: "g",
        expr: { $repeat: [["x", 2]] },
        scope: { x: { $number: "NaN" } },
        budget: { size: 5 },
        value: 0,
      }),
    });

    // Act: run it with the stand-in, which answers with what it was given. The
    // real library would show only a result, not what led to it.
    const outcome = runCase(folder, loaded, EVALUATOR_ONLY);

    // Assert: the source was written out, the tag became NaN, and the budget
    // has the case's size and the usual steps. toStrictEqual also notices a
    // part that is missing.
    expect(outcome).toStrictEqual({
      refused: false,
      output: {
        source: "xx",
        scope: { x: Number.NaN },
        budget: { steps: 8_000_000, size: 5, depth: 0 },
      },
    });
  });

  /**
   * What is left of the budget is the only sign of work that one package pays
   * for and the other doesn't. A number below 0 only says that it ran out.
   */
  it.each([
    { spent: { steps: 30, size: 2 }, left: { steps: 70, size: 3 } },
    { spent: { steps: 30, size: 9 }, left: { steps: 70, size: 0 } },
  ])("runCase with budgetLeft gives what $spent leaves", ({ spent, left }) => {
    // Arrange: a case with a budget and what must be left of it, and a stand-in
    // that takes a fixed amount from the budget and then refuses.
    const { folder, loaded } = onlyCase({
      "a.jsonl": lines({
        name: "a",
        guards: "g",
        expr: "x",
        budget: { steps: 100, size: 5 },
        refuses: "unknown-name",
        budgetLeft: left,
      }),
    });
    const spender: Implementation = {
      ...EVALUATOR_ONLY,
      evalExpr: (_source, _scope, budget) => {
        budget.steps -= spent.steps;
        budget.size -= spent.size;
        throw new StandInError("refused");
      },
    };

    // Act: run it, and read what it expects.
    const actual = runCase(folder, loaded, spender);
    const expected = expectedOutcome(folder, loaded);

    // Assert: both say what is left beside the refusal, so a wrong number would
    // make the case fail.
    expect(actual).toStrictEqual({
      refused: true,
      code: "unknown-name",
      left,
    });
    expect(expected).toStrictEqual(actual);
  });

  /** A renderer's input read from a file must reach it as a reply holds it. */
  it("runCase with a drawing in a file trims it and passes the options", () => {
    // Arrange: a markup file with blank space around it, as files usually have,
    // and a stand-in renderer whose output shows both the markup and the option
    // it was given.
    const { folder, loaded } = onlyCase({
      "a.jsonl": lines({
        name: "a",
        guards: "g",
        op: "drawing",
        markupFile: "a.genui",
        options: { ink: "red", maxSteps: 5 },
        svgFile: "a.svg",
      }),
      "a.genui": "\n <svg/> \n",
      "a.svg": '<svg/> "red"',
    });
    const renderer: Implementation = {
      ...EVALUATOR_ONLY,
      expandTemplate: (markup) => markup,
      toValidSvg: (svg) => svg,
      genuiSvgToSvg: (markup, options) =>
        `${markup} ${JSON.stringify(options.ink)}`,
      drawingsInAnswer: () => [],
    };

    // Act: run it, and read separately what it expects, as the real run does.
    const actual = runCase(folder, loaded, renderer);
    const expected = expectedOutcome(folder, loaded);

    // Assert: the output matches the expected file, which holds the trimmed
    // markup and the option. Losing either one would change the text.
    expect(actual).toStrictEqual(expected);
  });

  /**
   * The library gives an error object for a refused drawing, and a case can
   * only write its code.
   */
  it("runCase with an answer gives the drawings as a case writes them", () => {
    // Arrange: a stand-in that finds one drawing whose SVG shows the scope it
    // was given, and one it refuses.
    const { folder, loaded } = onlyCase({
      "a.jsonl": lines({
        name: "a",
        guards: "g",
        op: "answer",
        markup: "text",
        scope: { x: 1 },
        drawings: [
          { start: 0, end: 2, svg: '{"x":1}' },
          { start: 2, end: 4, refuses: "syntax" },
        ],
      }),
    });
    const renderer: Implementation = {
      ...EVALUATOR_ONLY,
      expandTemplate: (markup) => markup,
      toValidSvg: (svg) => svg,
      genuiSvgToSvg: (markup) => markup,
      drawingsInAnswer: (_answer, { scope }) => [
        { start: 0, end: 2, svg: JSON.stringify(scope) },
        { start: 2, end: 4, error: { code: "syntax" } },
      ],
    };

    // Act: run it, and read what it expects.
    const actual = runCase(folder, loaded, renderer);
    const expected = expectedOutcome(folder, loaded);

    // Assert: both drawings, each with only what it has. A field too many
    // would make every such case fail.
    expect(actual).toStrictEqual(expected);
  });

  /**
   * A whole answer and the drawings in it are too long for one line of a case
   * file, so both can be files of their own.
   */
  it("runCase with an answer in files reads its markup and its drawings", () => {
    // Arrange: an answer in a file, with a line break around it that isn't part
    // of it, and two drawings, of which only the first is in a file. The
    // stand-in gives the first the text it was handed.
    const { folder, loaded } = onlyCase({
      "a.jsonl": lines({
        name: "a",
        guards: "g",
        op: "answer",
        markupFile: "a.genui",
        reviewed: true,
        drawings: [
          { start: 0, end: 2, svgFile: "a-1.svg" },
          { start: 2, end: 4, refuses: "syntax" },
        ],
      }),
      "a.genui": "\n<svg/>\n",
      "a-1.svg": "<svg/>",
    });
    const renderer: Implementation = {
      ...EVALUATOR_ONLY,
      expandTemplate: (markup) => markup,
      toValidSvg: (svg) => svg,
      genuiSvgToSvg: (markup) => markup,
      drawingsInAnswer: (answer) => [
        { start: 0, end: 2, svg: answer },
        { start: 2, end: 4, error: { code: "syntax" } },
      ],
    };

    // Act: run it, and read what it expects.
    const actual = runCase(folder, loaded, renderer);
    const expected = expectedOutcome(folder, loaded);

    // Assert: the first drawing has the text of its file in place of the file's
    // name. Loading it at all shows that both files count as named by a case.
    expect(actual).toStrictEqual(expected);
  });

  /** Before a renderer exists, its cases must fail, not pass unrun. */
  it("runCase with a template case and no renderer throws", () => {
    // Arrange: a good template case, so that the missing renderer is the only
    // thing in the way.
    const { folder, loaded } = onlyCase({
      "a.jsonl": lines({
        name: "a",
        guards: "g",
        op: "expand",
        markup: "<g/>",
        svg: "<g/>",
      }),
    });

    // Act: run it with an implementation that has only an evaluator, which is
    // how a new port starts out.
    const run = () => runCase(folder, loaded, EVALUATOR_ONLY);

    // Assert: an error that says what is missing. Skipping the case quietly
    // would show a port as complete when it can't draw anything.
    expect(run).toThrow("there is no renderer");
  });

  /** An ordinary error taken for a refusal would let a bug pass a case. */
  it.each([
    {
      name: "the implementation's own error",
      thrown: new StandInError("any wording"),
      expected: { refused: true, code: "unknown-name" },
    },
    { name: "any other error", thrown: new TypeError("a bug"), expected: null },
  ])("runCase with $name tells a refusal from a bug", (each) => {
    // Arrange: a good case, and an evaluator that throws this row's error
    // whatever it's given, so only the kind of error can decide the outcome.
    const { folder, loaded } = onlyCase({ "a.jsonl": lines(GOOD) });
    const throwing: Implementation = {
      ...EVALUATOR_ONLY,
      evalExpr: () => {
        throw each.thrown;
      },
    };

    // Act: run the case and keep both what it returns and what escapes, since
    // one row expects the first and the other row the second.
    let outcome: unknown = null;
    let escaped: unknown = null;
    try {
      outcome = runCase(folder, loaded, throwing);
    } catch (error) {
      escaped = error;
    }

    // Assert: a refusal with its code, or the very same error passed on. A
    // runner that catches everything would report the bug as a refusal.
    expect(outcome).toStrictEqual(each.expected);
    expect(escaped).toBe(each.expected ? null : each.thrown);
  });
});
