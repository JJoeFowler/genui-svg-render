/**
 * Writes the shared cases made from the SVG files in `cases/suites/resvg/`:
 *
 *   npm run build && node scripts/suite-cases.js
 *
 * Each file gives two cases with one expected result. The first is the file as
 * it is. The second is the file rewritten in the drawing language, with JSX
 * names, expressions and blocks, which must come out exactly the same.
 *
 * The expected results come from this library, so on their own they only show
 * that nothing changed. `tools/cases/tests/test_expected_svg.py` checks with
 * another XML parser that each still means what the original file does.
 */
import {
  mkdirSync,
  readdirSync,
  readFileSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { dirname, join, sep } from "node:path";
import process from "node:process";
import { ExprError, genuiSvgToSvg } from "../dist/index.js";

const SUITES = join(import.meta.dirname, "..", "..", "cases", "suites");

/** A comment, CDATA, declaration or doctype, taken whole, or an opening tag. */
const MARKUP =
  /<!--[\s\S]*?-->|<!\[CDATA\[[\s\S]*?\]\]>|<\?[\s\S]*?\?>|<!DOCTYPE[^[>]*(?:\[[\s\S]*?\])?\s*>|<[a-zA-Z](?:[^<>"']|"[^"]*"|'[^']*')*>/g;

/** One attribute in double quotes. */
const ATTRIBUTE = /(\s)([A-Za-z_][\w:-]*)="([^"]*)"/g;

/** The JSX spelling of an SVG attribute name. */
const jsxName = (name) => {
  if (name === "class") return "className";
  if (name.includes(":") || /^(data|aria)-/.test(name)) return name;
  return name.replace(/-([a-z])/g, (_match, letter) => letter.toUpperCase());
};

/** An attribute value as an expression, or in quotes when it cannot be one. */
const jsxValue = (name, value) => {
  if (/^-?\d+$/.test(value) && String(Number(value)) === value)
    return `{${String(Number(value) - 1)} + 1}`;
  if (String(Number(value)) === value) return `{${value}}`;
  if (name.startsWith("xmlns") || /[&\\\n\r\t]/.test(value))
    return `"${value}"`;
  return name === "id"
    ? `{\`${value}\`}`
    : `{true ? ${JSON.stringify(value)} : ""}`;
};

/** An SVG file rewritten as a drawing that must give the same result. */
function asDrawing(svg) {
  let rootSeen = false;
  const drawing = svg.replace(MARKUP, (markup) => {
    if (!/^<[a-zA-Z]/.test(markup)) return markup;
    const tag = markup.replace(
      ATTRIBUTE,
      (_match, space, name, value) =>
        `${space}${jsxName(name)}=${jsxValue(name, value)}`,
    );
    if (rootSeen) return tag;
    rootSeen = true;
    return `${tag}{#if 1 < 2}{#each [0] as item}`;
  });
  const end = drawing.lastIndexOf("</");
  return `${drawing.slice(0, end)}{/each}{:else}never shown{/if}${drawing.slice(end)}`;
}

/** The result of a drawing: its SVG, or the code of its refusal. */
const run = (markup) => {
  try {
    return { svg: genuiSvgToSvg(markup.trim()) };
  } catch (error) {
    if (!(error instanceof ExprError)) throw error;
    return { refuses: error.code };
  }
};

/** Write one file in the suites folder, making its folder first. */
const write = (path, text) => {
  mkdirSync(dirname(join(SUITES, path)), { recursive: true });
  writeFileSync(join(SUITES, path), text, "utf8");
};

rmSync(join(SUITES, "resvg-expected"), { recursive: true, force: true });
rmSync(join(SUITES, "resvg-drawings"), { recursive: true, force: true });
const files = readdirSync(join(SUITES, "resvg"), {
  recursive: true,
  encoding: "utf8",
})
  .map((path) => path.split(sep).join("/"))
  .filter((path) => path.endsWith(".svg"))
  .sort();

const lines = [];
let different = 0;
for (const file of files) {
  const source = readFileSync(join(SUITES, "resvg", file), "utf8");
  const path = file.slice(0, -".svg".length);
  const name = `resvg-${path.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;
  const { svg, refuses } = run(source);
  if (svg !== undefined) write(`resvg-expected/${file}`, svg);
  lines.push({
    name,
    guards:
      svg === undefined
        ? "braces in CSS are read as something other than an expression"
        : "plain SVG no longer keeps its meaning",
    op: "drawing",
    markupFile: `resvg/${file}`,
    ...(svg === undefined
      ? { refuses }
      : { svgFile: `resvg-expected/${file}` }),
  });
  if (svg === undefined) continue;

  const drawing = asDrawing(source);
  const outcome = run(drawing);
  if (outcome.svg !== svg) {
    different++;
    process.stderr.write(`${file}: the drawing gives another result\n`);
  }
  write(`resvg-drawings/${path}.genui`, drawing);
  lines.push({
    name: `${name}-as-a-drawing`,
    guards: "the same picture written as a drawing comes out differently",
    op: "drawing",
    markupFile: `resvg-drawings/${path}.genui`,
    svgFile: `resvg-expected/${file}`,
  });
}

write("resvg.jsonl", lines.map((line) => `${JSON.stringify(line)}\n`).join(""));
process.stdout.write(
  `${String(lines.length)} cases from ${String(files.length)} files, ${String(different)} different\n`,
);
process.exitCode = different > 0 ? 1 : 0;
