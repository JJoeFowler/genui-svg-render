/**
 * Reading the shared cases in `cases/`, as `cases/README.md` describes them:
 * loading and checking the files, decoding the values JSON cannot hold, and
 * running a case. It takes only a type from the library, so the runner and
 * `scripts/upstream-cases.js` can both use it; it keeps to syntax Node can
 * strip, so that script can import it directly.
 */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join, relative, resolve, sep } from "node:path";
import type { RefusalCode } from "../src/index.js";

/** A case file that breaks the format; its message names the file and line. */
export class CaseFormatError extends Error {
  /** The name shown before the message. */
  override name = "CaseFormatError";
}

/** The fields every case may have, whatever its kind. */
const COMMON_FIELDS = [
  "name",
  "guards",
  "refuses",
  "budget",
  "budgetLeft",
  "scope",
];

/** The fields only an expression case may have. */
const EXPRESSION_FIELDS = ["expr", "value"];

/** The fields only a template case may have. */
const TEMPLATE_FIELDS = [
  "op",
  "markup",
  "markupFile",
  "options",
  "svg",
  "svgFile",
  "reviewed",
  "drawings",
];

/** The refusal codes of `docs/drawings/error-codes.md`. */
export const REFUSAL_CODES: readonly RefusalCode[] = [
  "too-much-work",
  "too-large",
  "too-deep",
  "unknown-name",
  "blocked",
  "unsupported-property",
  "syntax",
  "bad-escape",
  "bad-type",
  "bad-template",
  "native-error",
];

/** A JSON object, before any of its fields is checked. */
type JsonObject = Readonly<Record<string, unknown>>;

/**
 * Whether a value is a JSON object, and not a list or null, which JavaScript
 * also calls objects.
 *
 * @param value - A value `JSON.parse` gave.
 * @returns Whether its fields can be read by name.
 */
const isObject = (value: unknown): value is JsonObject =>
  typeof value === "object" && value !== null && !Array.isArray(value);

/**
 * A count in a `$repeat` or `$fill`, or an error.
 *
 * @param value - The number in the case.
 * @returns The same number.
 * @throws {@link CaseFormatError} When it is no whole number from 0 up, so a
 *   mistyped count cannot quietly make an empty text.
 */
const count = (value: unknown): number => {
  if (typeof value !== "number" || !Number.isSafeInteger(value) || value < 0)
    throw new CaseFormatError(`Bad count ${JSON.stringify(value)}`);
  return value;
};

/** The numbers JSON cannot hold, by the name the format gives them. */
const SPECIAL_NUMBERS: Readonly<Record<string, number>> = {
  NaN: Number.NaN,
  Infinity: Number.POSITIVE_INFINITY,
  "-Infinity": Number.NEGATIVE_INFINITY,
  "-0": -0,
};

/**
 * The value a piece of case JSON stands for: an object with one key starting
 * with `$` is a tag (`docs/test-cases/values.md`), and anything else is itself, decoded
 * all the way down.
 *
 * @param json - A value as `JSON.parse` returned it.
 * @returns The JavaScript value.
 * @throws {@link CaseFormatError} For an unknown tag or a malformed one.
 */
export function decode(json: unknown): unknown {
  if (Array.isArray(json)) return json.map(decode);
  if (!isObject(json)) return json;
  const keys = Object.keys(json);
  const [tag] = keys;
  if (keys.length !== 1 || !tag?.startsWith("$"))
    return Object.fromEntries(keys.map((key) => [key, decode(json[key])]));
  const body = json[tag];
  if (tag === "$undefined" && body === true) return undefined;
  if (tag === "$number" && typeof body === "string" && body in SPECIAL_NUMBERS)
    return SPECIAL_NUMBERS[body];
  if (tag === "$repeat" && Array.isArray(body))
    return body
      .map((pair: unknown) => {
        // JSON.parse gives any. Both parts are checked below, so a pair that is
        // none is found there.
        const [text, times] = pair as [unknown, unknown];
        if (typeof text !== "string")
          throw new CaseFormatError("$repeat needs [text, times] pairs");
        return text.repeat(count(times));
      })
      .join("");
  if (tag === "$fill" && Array.isArray(body) && body.length === 2)
    return Array.from({ length: count(body[1]) }, () => decode(body[0]));
  throw new CaseFormatError(`Bad tag ${JSON.stringify(json)}`);
}

/** One case, checked, with the file it came from. */
export interface LoadedCase {
  /** The `.jsonl` file's path, relative to the cases folder, with `/`. */
  readonly file: string;
  /** The case's line number in that file, from 1. */
  readonly line: number;
  /** The case's JSON, as written. */
  readonly raw: JsonObject;
  /** The case's unique name. */
  readonly name: string;
  /** What goes wrong if the case fails. */
  readonly guards: string;
}

/**
 * A field that must be a string when present, decoded.
 *
 * @param raw - The case's JSON.
 * @param field - The field's name.
 * @param where - The file and line, for the message.
 * @returns The string, or undefined when the case has no such field.
 * @throws {@link CaseFormatError} When it is anything else.
 */
const textField = (
  raw: JsonObject,
  field: string,
  where: string,
): string | undefined => {
  if (!(field in raw)) return undefined;
  const value = decode(raw[field]);
  if (typeof value !== "string")
    throw new CaseFormatError(`${where}: ${field} must be a string`);
  return value;
};

/**
 * Checks a case's `budget` or `budgetLeft`.
 *
 * @param budget - The field's value.
 * @param field - Which of the two it is.
 * @param where - The file and line, for the messages.
 * @throws {@link CaseFormatError} When it is no object with a count for
 *   `steps`, `size` or both. One without any would check nothing.
 */
function checkBudget(budget: unknown, field: string, where: string): void {
  if (!isObject(budget))
    throw new CaseFormatError(`${where}: ${field} must be an object`);
  const entries = Object.entries(budget);
  if (entries.length === 0)
    throw new CaseFormatError(`${where}: ${field} is empty`);
  for (const [key, value] of entries) {
    if (key !== "steps" && key !== "size")
      throw new CaseFormatError(`${where}: unknown ${field} field ${key}`);
    count(value);
  }
}

/**
 * Checks one case's fields and returns it. With `requireExpectation` false, a
 * case may still lack its expected result, for the script that writes it.
 *
 * @param raw - The line's JSON.
 * @param file - The file's path, for the messages.
 * @param line - The line's number, from 1.
 * @param requireExpectation - Whether the case must have its expected result.
 * @returns The case. Its files are not looked for yet.
 * @throws {@link CaseFormatError} For the first break of the format it meets.
 */
function checkCase(
  raw: unknown,
  file: string,
  line: number,
  requireExpectation: boolean,
): LoadedCase {
  const where = `${file}:${String(line)}`;
  if (!isObject(raw)) throw new CaseFormatError(`${where}: not a JSON object`);
  const isExpression = "expr" in raw;
  if (isExpression === "op" in raw)
    throw new CaseFormatError(`${where}: needs exactly one of expr and op`);
  const allowed = [
    ...COMMON_FIELDS,
    ...(isExpression ? EXPRESSION_FIELDS : TEMPLATE_FIELDS),
  ];
  for (const field of Object.keys(raw))
    if (!allowed.includes(field))
      throw new CaseFormatError(`${where}: unknown field ${field}`);
  const name = textField(raw, "name", where);
  const guards = textField(raw, "guards", where);
  if (!name || !/^[a-z0-9]+(-[a-z0-9]+)*$/.test(name))
    throw new CaseFormatError(`${where}: needs a lowercase, hyphenated name`);
  if (!guards) throw new CaseFormatError(`${where}: needs a guards line`);
  if (
    "refuses" in raw &&
    // Only to ask: includes() takes nothing but a code, and this may be any
    // value.
    !REFUSAL_CODES.includes(raw["refuses"] as RefusalCode)
  )
    throw new CaseFormatError(`${where}: unknown refusal code`);
  for (const field of ["budget", "budgetLeft"])
    if (field in raw) checkBudget(raw[field], field, where);
  if (!isExpression) checkTemplateFields(raw, where);
  else if (textField(raw, "expr", where) === undefined)
    throw new CaseFormatError(`${where}: needs an expr`);
  if ("scope" in raw && !isObject(raw["scope"]))
    throw new CaseFormatError(`${where}: scope must be an object`);
  const outputs = ["value", "svg", "svgFile", "drawings", "refuses"].filter(
    (field) => field in raw,
  ).length;
  if (outputs > 1 || (requireExpectation && outputs !== 1))
    throw new CaseFormatError(`${where}: needs exactly one expected result`);
  return { file, line, raw, name, guards };
}

/** What the library can do with a template case. */
const OPERATIONS = ["expand", "valid", "drawing", "answer"];

/**
 * Checks what a case about a whole answer expects.
 *
 * @param drawings - The field's value.
 * @param where - The case's file and line, for the messages.
 * @throws {@link CaseFormatError} When it is no list of places, each with an
 *   SVG or a refusal.
 */
function checkDrawings(drawings: unknown, where: string): void {
  if (!Array.isArray(drawings))
    throw new CaseFormatError(`${where}: drawings must be a list`);
  for (const drawing of drawings as unknown[]) {
    if (!isObject(drawing))
      throw new CaseFormatError(`${where}: a drawing must be an object`);
    const { start, end, svg, svgFile, refuses, ...others } = drawing;
    count(start);
    count(end);
    const results = [svg, svgFile, refuses].filter(
      (result) => result !== undefined,
    );
    const isKnown =
      typeof (svg ?? svgFile) === "string" ||
      // Only to ask, as in checkCase.
      REFUSAL_CODES.includes(refuses as RefusalCode);
    if (Object.keys(others).length > 0 || results.length !== 1 || !isKnown)
      throw new CaseFormatError(`${where}: a drawing needs svg or refuses`);
  }
}

/**
 * The drawings an answer case expects.
 *
 * @param raw - The case's JSON, checked before.
 * @returns Their entries; none for any other case.
 */
const drawingsOf = (raw: JsonObject): readonly JsonObject[] =>
  // checkDrawings let nothing but objects through.
  (raw["drawings"] ?? []) as readonly JsonObject[];

/**
 * The files a case names, for its input and for what it expects.
 *
 * @param raw - The case's JSON, checked before.
 * @returns For each file its field and its name, as the case writes it.
 */
const namedFiles = (raw: JsonObject): { field: string; name: string }[] => {
  const fields = [
    { field: "markupFile", name: raw["markupFile"] },
    { field: "svgFile", name: raw["svgFile"] },
    ...drawingsOf(raw).map(({ svgFile }) => ({
      field: "svgFile",
      name: svgFile,
    })),
  ];
  return fields.flatMap(({ field, name }) =>
    typeof name === "string" ? [{ field, name }] : [],
  );
};

/**
 * The checks only a template case needs.
 *
 * Everything is checked that the runner would otherwise pass over in silence: a
 * budget on a case that has none, a scope for markup that isn't run, or an
 * option nobody knows would each make a case test less than it says.
 *
 * @param raw - The case's JSON.
 * @param where - The file and line, for the messages.
 * @throws {@link CaseFormatError} For the first break of the format it meets.
 */
function checkTemplateFields(raw: JsonObject, where: string): void {
  const op = raw["op"];
  if (typeof op !== "string" || !OPERATIONS.includes(op))
    throw new CaseFormatError(
      `${where}: op must be ${OPERATIONS.slice(0, -1).join(", ")} or answer`,
    );
  if (op === "answer") {
    if (["svg", "svgFile", "refuses"].some((field) => field in raw))
      throw new CaseFormatError(`${where}: an answer gives drawings`);
    if ("drawings" in raw) checkDrawings(raw["drawings"], where);
  } else if ("drawings" in raw)
    throw new CaseFormatError(`${where}: drawings are for answer only`);
  if ("scope" in raw && op === "valid")
    throw new CaseFormatError(`${where}: literal markup has no scope`);
  if ("markup" in raw === "markupFile" in raw)
    throw new CaseFormatError(
      `${where}: needs exactly one of markup and markupFile`,
    );
  for (const field of ["markup", "markupFile", "svg", "svgFile"])
    textField(raw, field, where);
  if ("options" in raw) {
    const options = raw["options"];
    if (op === "expand" || !isObject(options))
      throw new CaseFormatError(`${where}: options are not for expand`);
    for (const [key, value] of Object.entries(options)) {
      const isText = ["ink", "font"].includes(key) && typeof value === "string";
      // Literal markup is not run, so there are no steps to limit. A wrong
      // number is the calling program's mistake, which no case is about.
      const isLimit =
        key === "maxSteps" &&
        op !== "valid" &&
        Number.isSafeInteger(value) &&
        Number(value) > 0;
      if (!isText && !isLimit)
        throw new CaseFormatError(`${where}: bad option ${key}`);
    }
  }
  for (const field of ["budget", "budgetLeft"])
    if (field in raw && op !== "expand")
      throw new CaseFormatError(`${where}: ${field} is for expand only`);
  if (
    "reviewed" in raw &&
    (typeof raw["reviewed"] !== "boolean" ||
      !namedFiles(raw).some(({ field }) => field === "svgFile"))
  )
    throw new CaseFormatError(
      `${where}: reviewed is true or false, with svgFile`,
    );
}

/**
 * Every file under `folder`, as paths relative to it with `/`, sorted.
 *
 * @param folder - The folder.
 * @returns The paths. Folders themselves are not among them.
 */
const listFiles = (folder: string): string[] =>
  readdirSync(folder, { recursive: true, encoding: "utf8" })
    .filter((path) => statSync(join(folder, path)).isFile())
    .map((path) => path.split(sep).join("/"))
    .sort();

/**
 * The path of a file a case names, which must be beside its `.jsonl` file or
 * below it.
 *
 * @param folder - The cases folder.
 * @param loaded - The case naming the file.
 * @param name - The `markupFile` or `svgFile` value.
 * @returns The file's full path.
 * @throws {@link CaseFormatError} When the name leads outside that folder.
 */
export function caseFilePath(
  folder: string,
  loaded: LoadedCase,
  name: string,
): string {
  const base = resolve(folder, dirname(loaded.file));
  const path = resolve(base, name);
  if (relative(base, path).startsWith(".."))
    throw new CaseFormatError(`${loaded.file}: ${name} is outside its folder`);
  return path;
}

/**
 * Every case in `folder`, checked. Nothing is skipped silently: an unknown
 * field, a repeated name, a `.jsonl` file without cases, a `.genui` or `.svg`
 * file that no case names, a named file that is missing and any other kind of
 * file each throw. The top `README.md` and the `LICENSE-*` files under
 * `suites/` are not read.
 *
 * @param folder - The cases folder.
 * @param requireExpectation - Whether each case must have its expected result;
 *   false only for the script that writes them.
 * @returns The cases, by file name and then line.
 * @throws {@link CaseFormatError} For any of the breaks of format above.
 */
export function loadCases(
  folder: string,
  requireExpectation = true,
): LoadedCase[] {
  const cases: LoadedCase[] = [];
  const names = new Set<string>();
  const named = new Set<string>();
  const files = listFiles(folder);
  // Collected first: a case file may sort before the files it names.
  const dataFiles = new Set(
    files
      .filter((file) => /\.(genui|svg)$/.test(file))
      .map((file) => resolve(folder, file)),
  );
  for (const file of files) {
    if (file === "README.md" || /\.(genui|svg)$/.test(file)) continue;
    if (/^suites\/.*\/LICENSE-[\w-]+$/.test(file)) continue;
    if (!file.endsWith(".jsonl"))
      throw new CaseFormatError(`${file}: not a kind of file cases may hold`);
    const lines = readFileSync(join(folder, file), "utf8").split("\n");
    if (lines.at(-1) === "") lines.pop();
    if (lines.length === 0)
      throw new CaseFormatError(`${file}: holds no cases`);
    for (const [index, text] of lines.entries()) {
      let json: unknown;
      try {
        json = JSON.parse(text);
      } catch {
        throw new CaseFormatError(`${file}:${String(index + 1)}: not JSON`);
      }
      const loaded = checkCase(json, file, index + 1, requireExpectation);
      if (names.has(loaded.name))
        throw new CaseFormatError(`${file}: repeated name ${loaded.name}`);
      names.add(loaded.name);
      cases.push(loaded);
      for (const { field, name } of namedFiles(loaded.raw)) {
        const path = caseFilePath(folder, loaded, name);
        // An expected SVG may not exist yet when it is about to be written.
        if (!dataFiles.has(path) && (requireExpectation || field !== "svgFile"))
          throw new CaseFormatError(`${file}: ${name} does not exist`);
        named.add(path);
      }
    }
  }
  if (cases.length === 0) throw new CaseFormatError("No cases found");
  for (const path of dataFiles)
    if (!named.has(path))
      throw new CaseFormatError(`${relative(folder, path)}: no case names it`);
  return cases;
}

/** What a case can set for a whole drawing or answer. */
interface CaseOptions {
  /** The color to use where the drawing leans on the page. */
  readonly ink?: string;

  /** The font. */
  readonly font?: string;

  /** How many steps a drawing may take. */
  readonly maxSteps?: number;

  /** Names it can see. */
  readonly scope: Record<string, unknown>;
}

/**
 * How a case's template or expression is run: the library's public functions.
 * An implementation with no renderer yet leaves out the template functions; a
 * template case then fails rather than being skipped.
 */
export interface Implementation {
  /** Gives an expression's value. */
  readonly evalExpr: (
    source: string,
    scope: Record<string, unknown>,
    budget: { steps: number; size: number; depth: number },
  ) => unknown;

  /** Runs a template, for `expand` cases. */
  readonly expandTemplate?: (
    markup: string,
    budget: { steps: number; size: number; depth: number },
    scope: Record<string, unknown>,
  ) => string;

  /** Finishes literal markup, for `valid` cases. */
  readonly toValidSvg?: (
    svg: string,
    options: { ink?: string; font?: string },
  ) => string;

  /** Does both, for `drawing` cases. */
  readonly genuiSvgToSvg?: (markup: string, options: CaseOptions) => string;

  /** Finds the drawings of a whole answer, for `answer` cases. */
  readonly drawingsInAnswer?: (
    answer: string,
    options: CaseOptions,
  ) => readonly {
    readonly start: number;
    readonly end: number;
    readonly svg?: string | undefined;
    readonly error?: { readonly code: RefusalCode } | undefined;
  }[];

  /** The class of its refusals, which tells them from its bugs. */
  readonly ExprError: new (
    message: string,
    code: RefusalCode,
  ) => Error & { readonly code: RefusalCode };
}

/** What is left of a budget, as far as a case's `budgetLeft` names it. */
interface BudgetLeft {
  readonly steps?: number;
  readonly size?: number;
}

/**
 * What running a case gave: a value or SVG, or a refusal. `left` is only there
 * for a case with `budgetLeft`.
 */
export type Outcome = { readonly left?: BudgetLeft } & (
  | { readonly refused: false; readonly output: unknown }
  | { readonly refused: true; readonly code: RefusalCode }
);

/**
 * What a case's `budgetLeft` asks about a budget that was used.
 *
 * Below 0 counts as 0. It means that more was asked for than there was, and how
 * much more depends on how an implementation puts its charges together.
 *
 * @param raw - The case's JSON, checked before.
 * @param budget - The budget after the case ran.
 * @returns Nothing for a case without the field, or else `left` with the same
 *   keys as the field.
 */
function leftOf(
  raw: JsonObject,
  budget: { readonly steps: number; readonly size: number },
): { left?: BudgetLeft } {
  if (!("budgetLeft" in raw)) return {};
  // checkBudget let nothing but these two counts through.
  const asked = Object.keys(raw["budgetLeft"] as BudgetLeft) as (
    "steps" | "size"
  )[];
  return {
    left: Object.fromEntries(
      asked.map((key) => [key, Math.max(0, budget[key])]),
    ),
  };
}

/**
 * Runs one case against an implementation.
 *
 * The case has been checked, so its fields are taken as they are. What it
 * leaves out gets the usual value: for `expand` and an expression a budget
 * written here, and for the others what the library itself takes.
 *
 * @param folder - The cases folder, for the files the case names.
 * @param loaded - The case.
 * @param library - The implementation to run it with.
 * @returns The output, or the code of the refusal.
 * @throws Whatever the implementation throws that is not its `ExprError`: a
 *   refusal must be one, so anything else is a bug.
 */
export function runCase(
  folder: string,
  loaded: LoadedCase,
  library: Implementation,
): Outcome {
  const { raw } = loaded;
  const budget = {
    steps: 8_000_000,
    size: 4_000_000,
    depth: 0,
    // checkCase let nothing but these two counts through.
    ...(raw["budget"] as { steps?: number; size?: number } | undefined),
  };
  // checkTemplateFields let nothing but these through.
  const options = (raw["options"] ?? {}) as {
    ink?: string;
    font?: string;
    maxSteps?: number;
  };
  // checkCase made sure that this is an object.
  const scope = decode(raw["scope"] ?? {}) as Record<string, unknown>;
  try {
    if ("expr" in raw) {
      // checkCase made sure that this is a text.
      const source = decode(raw["expr"]) as string;
      const output = library.evalExpr(source, scope, budget);
      return { refused: false, output, ...leftOf(raw, budget) };
    }
    const markup =
      typeof raw["markupFile"] === "string"
        ? readFileSync(
            caseFilePath(folder, loaded, raw["markupFile"]),
            "utf8",
          ).trim()
        : // checkTemplateFields made sure that this is a text.
          (decode(raw["markup"]) as string);
    const { expandTemplate, toValidSvg, genuiSvgToSvg, drawingsInAnswer } =
      library;
    if (!expandTemplate || !toValidSvg || !genuiSvgToSvg)
      throw new CaseFormatError(`${loaded.name}: there is no renderer to run`);
    /**
     * Does what the case's `op` says.
     *
     * @returns The output, in the form the case writes it.
     */
    const run = (): unknown => {
      switch (raw["op"]) {
        case "expand":
          return expandTemplate(markup, budget, scope);
        case "valid":
          return toValidSvg(markup, options);
        case "drawing":
          return genuiSvgToSvg(markup, { ...options, scope });
        default:
          if (!drawingsInAnswer)
            throw new CaseFormatError(`${loaded.name}: nothing reads answers`);
          return drawingsInAnswer(markup, { ...options, scope }).map(
            ({ start, end, svg, error }) =>
              error ? { start, end, refuses: error.code } : { start, end, svg },
          );
      }
    };
    const output = run();
    return { refused: false, output, ...leftOf(raw, budget) };
  } catch (error) {
    if (!(error instanceof library.ExprError)) throw error;
    return { refused: true, code: error.code, ...leftOf(raw, budget) };
  }
}

/**
 * What a case says running it must give.
 *
 * @param folder - The cases folder, for each `svgFile`.
 * @param loaded - A case that has its expected result.
 * @returns The expected outcome.
 */
export function expectedOutcome(folder: string, loaded: LoadedCase): Outcome {
  const { raw } = loaded;
  // checkBudget let nothing but the two counts through.
  const left =
    "budgetLeft" in raw ? { left: raw["budgetLeft"] as BudgetLeft } : {};
  if ("refuses" in raw)
    // checkCase let nothing but a known code through.
    return { refused: true, code: raw["refuses"] as RefusalCode, ...left };
  /**
   * What an `svgFile` holds.
   *
   * @param name - The file's name, as the case writes it.
   * @returns Its text, exactly as stored.
   */
  const read = (name: string) =>
    readFileSync(caseFilePath(folder, loaded, name), "utf8");
  if (typeof raw["svgFile"] === "string")
    return { refused: false, output: read(raw["svgFile"]), ...left };
  if ("drawings" in raw)
    return {
      refused: false,
      output: drawingsOf(raw).map(({ svgFile, ...drawing }) =>
        typeof svgFile === "string"
          ? { ...drawing, svg: read(svgFile) }
          : decode(drawing),
      ),
    };
  return {
    refused: false,
    output: decode(raw["value"] ?? raw["svg"] ?? null),
    ...left,
  };
}
