/**
 * Reading the shared cases in `cases/`, as `cases/README.md` describes them:
 * loading and checking the files, decoding the values JSON cannot hold, and
 * naming the reason of a refusal. It imports nothing from the library, so the
 * runner and `scripts/upstream-cases.js` can both use it; it keeps to syntax
 * Node can strip, so that script can import it directly.
 */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join, relative, resolve, sep } from "node:path";

/** A case file that breaks the format; its message names the file and line. */
export class CaseFormatError extends Error {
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
export const REFUSAL_CODES = [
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
] as const;

/** One refusal code. */
export type RefusalCode = (typeof REFUSAL_CODES)[number];

/**
 * How this library's messages map to codes, tried in order, since some codes'
 * patterns are narrower than others' (`Unexpected {` before `Unexpected`).
 */
const REFUSAL_MESSAGES: readonly (readonly [RegExp, RefusalCode])[] = [
  [/needs too much work/, "too-much-work"],
  [/drawing is too large/, "too-large"],
  [/nested too deeply/, "too-deep"],
  [/^Unknown name /, "unknown-name"],
  [/^(Blocked |The method \w+ can only be called$)/, "blocked"],
  [/^Unsupported property /, "unsupported-property"],
  [/^Bad (Unicode|\\[ux]) escape/, "bad-escape"],
  [
    /^(Unclosed|A branch after|Bad #each|Unexpected \{|\{#each\})/,
    "bad-template",
  ],
  [
    /^(Unexpected|Expected|Unterminated|Unbalanced|Bad object key|Spread outside|Unsupported operator)/,
    "syntax",
  ],
  [
    /^(Cannot read|Not a function|Array\.from needs|Bad Array\.from|Only arrays and strings|An object cannot)/,
    "bad-type",
  ],
];

/**
 * The code for a refusal's message. A message the library did not write itself
 * comes from a built-in method the expression called, so it is
 * `native-error`.
 *
 * @param message - The message of the `ExprError` that refused the input.
 * @returns The reason's code.
 */
export const refusalCode = (message: string): RefusalCode =>
  REFUSAL_MESSAGES.find(([pattern]) => pattern.test(message))?.[1] ??
  "native-error";

/** A JSON object, before any of its fields is checked. */
type JsonObject = Readonly<Record<string, unknown>>;

/** Whether a value is a JSON object, and not a list or null, which JavaScript also calls objects. */
const isObject = (value: unknown): value is JsonObject =>
  typeof value === "object" && value !== null && !Array.isArray(value);

/** A count in a `$repeat` or `$fill`, or an error. */
const count = (value: unknown): number => {
  if (!Number.isSafeInteger(value) || (value as number) < 0)
    throw new CaseFormatError(`Bad count ${JSON.stringify(value)}`);
  return value as number;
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

/** A field that must be a string when present, decoded. */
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

/** The checks only a template case needs. */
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

/** Every file under `folder`, as paths relative to it with `/`, sorted. */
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
 * file each throw. The top `README.md` is not read.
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
  readonly evalExpr: (
    source: string,
    scope: Record<string, unknown>,
    budget: { steps: number; size: number; depth: number },
  ) => unknown;
  readonly expandTemplate?: (
    markup: string,
    budget: { steps: number; size: number; depth: number },
  ) => string;
  readonly toValidSvg?: (
    svg: string,
    options: { ink?: string; font?: string },
  ) => string;
  readonly genuiSvgToSvg?: (
    markup: string,
    options: { ink?: string; font?: string },
  ) => string;
  readonly ExprError: new (message: string) => Error;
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
    ...(raw["budget"] as { steps?: number; size?: number } | undefined),
  };
  const options = (raw["options"] ?? {}) as { ink?: string; font?: string };
  try {
    if ("expr" in raw)
      return {
        refused: false,
        output: library.evalExpr(
          decode(raw["expr"]) as string,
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
        : (decode(raw["markup"]) as string);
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
    return { refused: true, code: refusalCode(error.message) };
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
