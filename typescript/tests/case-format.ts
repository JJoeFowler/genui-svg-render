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
const COMMON_FIELDS = ["name", "guards", "refuses", "budget"];

/** The fields only an expression case may have. */
const EXPRESSION_FIELDS = ["expr", "scope", "value"];

/** The fields only a template case may have. */
const TEMPLATE_FIELDS = [
  "op",
  "markup",
  "markupFile",
  "options",
  "svg",
  "svgFile",
  "reviewed",
];

/** The refusal codes of `cases/README.md`. */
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
 * with `$` is a tag (`cases/README.md`), and anything else is itself, decoded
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
  if ("budget" in raw) {
    const budget = raw["budget"];
    if (!isObject(budget))
      throw new CaseFormatError(`${where}: budget must be an object`);
    for (const [key, value] of Object.entries(budget)) {
      if (key !== "steps" && key !== "size")
        throw new CaseFormatError(`${where}: unknown budget field ${key}`);
      count(value);
    }
  }
  if (!isExpression) checkTemplateFields(raw, where);
  else if (textField(raw, "expr", where) === undefined)
    throw new CaseFormatError(`${where}: needs an expr`);
  if ("scope" in raw && !isObject(raw["scope"]))
    throw new CaseFormatError(`${where}: scope must be an object`);
  const outputs = (
    isExpression ? ["value", "refuses"] : ["svg", "svgFile", "refuses"]
  ).filter((field) => field in raw).length;
  if (outputs > 1 || (requireExpectation && outputs !== 1))
    throw new CaseFormatError(`${where}: needs exactly one expected result`);
  return { file, line, raw, name, guards };
}

/**
 * The checks only a template case needs.
 *
 * @param raw - The case's JSON.
 * @param where - The file and line, for the messages.
 * @throws {@link CaseFormatError} For the first break of the format it meets.
 */
function checkTemplateFields(raw: JsonObject, where: string): void {
  const op = raw["op"];
  if (op !== "expand" && op !== "valid" && op !== "drawing")
    throw new CaseFormatError(`${where}: op must be expand, valid or drawing`);
  if ("markup" in raw === "markupFile" in raw)
    throw new CaseFormatError(
      `${where}: needs exactly one of markup and markupFile`,
    );
  for (const field of ["markup", "markupFile", "svg", "svgFile"])
    textField(raw, field, where);
  if ("options" in raw) {
    const options = raw["options"];
    if (op === "expand" || !isObject(options))
      throw new CaseFormatError(`${where}: options are for valid and drawing`);
    for (const [key, value] of Object.entries(options))
      if ((key !== "ink" && key !== "font") || typeof value !== "string")
        throw new CaseFormatError(`${where}: bad option ${key}`);
  }
  if ("budget" in raw && op !== "expand")
    throw new CaseFormatError(`${where}: budget is for expand only`);
  if (
    "reviewed" in raw &&
    (typeof raw["reviewed"] !== "boolean" || !("svgFile" in raw))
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
      for (const field of ["markupFile", "svgFile"]) {
        const name = loaded.raw[field];
        if (typeof name !== "string") continue;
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

/**
 * How a case's template or expression is run: the library's public functions.
 * An implementation with no renderer yet leaves out the three template
 * functions; a template case then fails rather than being skipped.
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
  ) => string;

  /** Finishes literal markup, for `valid` cases. */
  readonly toValidSvg?: (
    svg: string,
    options: { ink?: string; font?: string },
  ) => string;

  /** Does both, for `drawing` cases. */
  readonly genuiSvgToSvg?: (
    markup: string,
    options: { ink?: string; font?: string },
  ) => string;

  /** The class of its refusals, which tells them from its bugs. */
  readonly ExprError: new (
    message: string,
    code: RefusalCode,
  ) => Error & { readonly code: RefusalCode };
}

/** What running a case gave: a value or SVG, or a refusal. */
export type Outcome =
  | { readonly refused: false; readonly output: unknown }
  | { readonly refused: true; readonly code: RefusalCode };

/**
 * Runs one case against an implementation.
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
    steps: 2_000_000,
    size: 2_000_000,
    depth: 0,
    // checkCase let nothing but these two counts through.
    ...(raw["budget"] as { steps?: number; size?: number } | undefined),
  };
  // checkTemplateFields let nothing but these two texts through.
  const options = (raw["options"] ?? {}) as { ink?: string; font?: string };
  try {
    if ("expr" in raw)
      return {
        refused: false,
        output: library.evalExpr(
          // checkCase made sure that this is a text, and the scope an object.
          decode(raw["expr"]) as string,
          // As above.
          decode(raw["scope"] ?? {}) as Record<string, unknown>,
          budget,
        ),
      };
    const markup =
      typeof raw["markupFile"] === "string"
        ? readFileSync(
            caseFilePath(folder, loaded, raw["markupFile"]),
            "utf8",
          ).trim()
        : // checkTemplateFields made sure that this is a text.
          (decode(raw["markup"]) as string);
    const { expandTemplate, toValidSvg, genuiSvgToSvg } = library;
    if (!expandTemplate || !toValidSvg || !genuiSvgToSvg)
      throw new CaseFormatError(`${loaded.name}: there is no renderer to run`);
    const output =
      raw["op"] === "expand"
        ? expandTemplate(markup, budget)
        : raw["op"] === "valid"
          ? toValidSvg(markup, options)
          : genuiSvgToSvg(markup, options);
    return { refused: false, output };
  } catch (error) {
    if (!(error instanceof library.ExprError)) throw error;
    return { refused: true, code: error.code };
  }
}

/**
 * What a case says running it must give.
 *
 * @param folder - The cases folder, for an `svgFile`.
 * @param loaded - A case that has its expected result.
 * @returns The expected outcome.
 */
export function expectedOutcome(folder: string, loaded: LoadedCase): Outcome {
  const { raw } = loaded;
  if ("refuses" in raw)
    // checkCase let nothing but a known code through.
    return { refused: true, code: raw["refuses"] as RefusalCode };
  if (typeof raw["svgFile"] === "string")
    return {
      refused: false,
      output: readFileSync(
        caseFilePath(folder, loaded, raw["svgFile"]),
        "utf8",
      ),
    };
  return {
    refused: false,
    output: decode("value" in raw ? raw["value"] : raw["svg"]),
  };
}
