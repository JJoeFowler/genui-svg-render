/**
 * Checks the expected results in `cases/` against the source the library was
 * copied from, or writes them from it, so none is ever written by hand.
 *
 *   node scripts/upstream-cases.js <ai-chat-exporter checkout> [--write]
 *
 * The checkout is only read, with `git show` at the pinned commit; its working
 * tree and branches are not touched. Without `--write`, every case whose
 * result differs is listed and the script exits with 1. With `--write`, those
 * results are rewritten; a changed drawing is marked as not yet reviewed.
 *
 * Cases in files named `fixes.jsonl` are left out: they hold what this library
 * changed on purpose since it was copied. So are the files about abilities the
 * source doesn't have, those in `answers/` and `gallery/` among them, and the
 * cases in `suites/` and in `drawings/typical.jsonl`, which were made with this
 * library.
 *
 * Needs Node.js 22.18 or newer, which runs the `.ts` helper it imports.
 */
import { execFileSync } from "node:child_process";
import {
  existsSync,
  mkdtempSync,
  readFileSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import process from "node:process";
import { pathToFileURL } from "node:url";
import { isDeepStrictEqual } from "node:util";
import ts from "typescript";
import {
  caseFilePath,
  expectedOutcome,
  loadCases,
  runCase,
} from "../tests/case-format.ts";

/**
 * The ai-chat-exporter commit the library was copied from: its version 0.11.2.
 */
const UPSTREAM_COMMIT = "3fd3e0cf055cf4c31b3b1ef7bec38fe9b31864a7";

/**
 * What each upstream message means, tried in order, since some patterns are
 * narrower than others (`Unexpected {` before `Unexpected`). Upstream has no
 * refusal codes, so its reason has to be read from the wording. That is safe
 * only because the commit above never changes.
 */
const UPSTREAM_MESSAGES = [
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
 * The refusal code for an upstream message. One that upstream didn't write
 * comes from a built-in function the drawing called.
 *
 * @param message - The message of an upstream `ExprError`.
 * @returns The code this library gives for the same refusal.
 */
const upstreamCode = (message) =>
  UPSTREAM_MESSAGES.find(([pattern]) => pattern.test(message))?.[1] ??
  "native-error";

/** The repository's shared cases folder. */
const CASES_FOLDER = join(import.meta.dirname, "..", "..", "cases");

/**
 * The upstream evaluator and renderer, compiled into a temporary folder and
 * imported.
 *
 * @param checkout - The folder of an ai-chat-exporter checkout that has the
 *   pinned commit.
 * @returns Both modules' exports in one object. The temporary folder is gone by
 *   then.
 */
async function loadUpstream(checkout) {
  const folder = mkdtempSync(join(tmpdir(), "genui-upstream-"));
  try {
    for (const name of ["expr", "svg"]) {
      const source = execFileSync(
        "git",
        [
          "-C",
          checkout,
          "show",
          `${UPSTREAM_COMMIT}:src/adapters/chatgpt/genui/${name}.ts`,
        ],
        { encoding: "utf8" },
      );
      const { outputText } = ts.transpileModule(source, {
        compilerOptions: {
          module: ts.ModuleKind.ESNext,
          target: ts.ScriptTarget.ES2022,
        },
      });
      writeFileSync(
        join(folder, `${name}.mjs`),
        outputText.replace(/from ["']\.\/expr["']/, 'from "./expr.mjs"'),
      );
    }
    /**
     * Import one of the compiled modules by its name, without its extension.
     *
     * @param name - The module, `expr` or `svg`.
     * @returns Its exports.
     */
    const load = (name) =>
      import(pathToFileURL(join(folder, `${name}.mjs`)).href);
    const upstream = { ...(await load("expr")), ...(await load("svg")) };

    // Give upstream's errors the code that the case runner reads.
    Object.defineProperty(upstream.ExprError.prototype, "code", {
      /**
       * Works the code out each time, as upstream's errors only have a message.
       *
       * @returns The code this library gives.
       */
      get() {
        return upstreamCode(this.message);
      },
    });
    return upstream;
  } finally {
    rmSync(folder, { recursive: true, force: true });
  }
}

/**
 * A value as case JSON: the reverse of `decode`, for the tags a result needs.
 *
 * @param value - What upstream gave for a case.
 * @returns The JSON.
 * @throws Error for a function, which no case can hold.
 */
function encode(value) {
  if (value === undefined) return { $undefined: true };
  if (typeof value === "number") {
    if (Object.is(value, -0)) return { $number: "-0" };
    return Number.isFinite(value) ? value : { $number: String(value) };
  }
  if (typeof value === "function")
    throw new Error("A case cannot expect a function");
  if (Array.isArray(value)) return value.map(encode);
  if (value === null || typeof value !== "object") return value;
  return Object.fromEntries(
    Object.entries(value).map(([key, item]) => [key, encode(item)]),
  );
}

/**
 * The case's JSON with its expected result replaced by `outcome`.
 *
 * @param loaded - The case.
 * @param outcome - What upstream gave for it.
 * @returns The new JSON. When the result is in a file of its own, that file is
 *   rewritten here.
 */
function withOutcome(loaded, outcome) {
  const raw = { ...loaded.raw };
  const svgFile = raw.svgFile;
  delete raw.value;
  delete raw.svg;
  delete raw.refuses;
  if (outcome.refused) return { ...raw, refuses: outcome.code };
  if ("expr" in raw) return { ...raw, value: encode(outcome.output) };
  if (svgFile === undefined) return { ...raw, svg: outcome.output };
  writeFileSync(
    caseFilePath(CASES_FOLDER, loaded, svgFile),
    outcome.output,
    "utf8",
  );
  return { ...raw, reviewed: false };
}

// Both from the command line; the second may be left out.
const [checkout, flag] = process.argv.slice(2);
if (!checkout || (flag !== undefined && flag !== "--write")) {
  process.stderr.write(
    "Usage: node scripts/upstream-cases.js <ai-chat-exporter checkout> [--write]\n",
  );
  process.exit(2);
}
/** Whether to write the differing results instead of listing them. */
const write = flag === "--write";

/** The original evaluator and renderer. */
const upstream = await loadUpstream(checkout);

/** The cases that must still come out as upstream has them. */
const cases = loadCases(CASES_FOLDER, !write).filter(
  ({ file }) =>
    !/^(suites|answers|gallery)\/|\/(building|definitions|fixes|statements|typical)\.jsonl$/.test(
      file,
    ),
);

/** The rewritten lines of each file that has a changed case. */
const changedFiles = new Map();

/** How many cases differ, written or only listed. */
let differences = 0;
for (const loaded of cases) {
  const actual = runCase(CASES_FOLDER, loaded, upstream);
  const hasResult =
    "refuses" in loaded.raw ||
    "value" in loaded.raw ||
    "svg" in loaded.raw ||
    ("svgFile" in loaded.raw &&
      existsSync(
        caseFilePath(CASES_FOLDER, loaded, String(loaded.raw.svgFile)),
      ));
  if (
    hasResult &&
    isDeepStrictEqual(actual, expectedOutcome(CASES_FOLDER, loaded))
  )
    continue;
  differences++;
  if (!write) {
    process.stdout.write(
      `differs: ${loaded.file}:${String(loaded.line)} ${loaded.name}\n`,
    );
    continue;
  }
  let lines = changedFiles.get(loaded.file);
  if (!lines) {
    lines = readFileSync(join(CASES_FOLDER, loaded.file), "utf8").split("\n");
    changedFiles.set(loaded.file, lines);
  }
  lines[loaded.line - 1] = JSON.stringify(withOutcome(loaded, actual));
}
for (const [file, lines] of changedFiles)
  writeFileSync(join(CASES_FOLDER, file), lines.join("\n"), "utf8");
process.stdout.write(
  `${String(cases.length)} cases, ${String(differences)} ${write ? "written" : "different"}\n`,
);
process.exitCode = !write && differences > 0 ? 1 : 0;
