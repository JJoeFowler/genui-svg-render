/**
 * A second, much smaller way to run a drawing, to compare the library with. It
 * turns the template into a JavaScript program and lets Node.js run it, so what
 * an expression means is decided by a real JavaScript engine and not by anyone's
 * reading of the rules.
 *
 * It has no limits and no protection, so it is only for the drawings in this
 * repository. It knows the template language only as far as those use it, and
 * throws on anything else.
 */
import { Script } from "node:vm";

/** Where one piece of a template ends, and the program text it becomes. */
interface Piece {
  readonly end: number;
  readonly code: string;
}

/** Whether Node.js accepts this text as one expression. */
function isExpression(source: string): boolean {
  try {
    new Script(`(${source}\n)`);
    return source.trim() !== "";
  } catch {
    return false;
  }
}

/**
 * The expression that starts at `from` and ends before a `}`. The right `}` is
 * the first one that leaves an expression Node.js accepts, so strings, braces,
 * and comments need no rules of their own here.
 */
function expressionAt(
  template: string,
  from: number,
): { source: string; end: number } {
  let close = template.indexOf("}", from);
  while (close >= 0) {
    const source = template.slice(from, close);
    if (isExpression(source)) return { source, end: close + 1 };
    close = template.indexOf("}", close + 1);
  }
  throw new Error(`No expression at ${template.slice(from, from + 60)}`);
}

/** The piece for an `{#each LIST as item, index}`, whose list is an expression. */
function eachAt(template: string, at: number): Piece {
  const names = /\sas\s+(\w+)(?:\s*,\s*(\w+))?\s*(?:\([^()]*\)\s*)?\}/g;
  names.lastIndex = at;
  for (let head = names.exec(template); head; head = names.exec(template)) {
    const [, item = "", index] = head;
    const source = template.slice(at + "{#each".length, head.index);
    if (isExpression(source))
      return {
        end: names.lastIndex,
        code: `Array.from((${source}\n) ?? []).forEach((${item}, ${index ?? "_"}) => {`,
      };
  }
  throw new Error(`No list at ${template.slice(at, at + 60)}`);
}

/** The piece that starts with the `{` at `at`. */
function pieceAt(template: string, at: number): Piece {
  /** Whether the template goes on with this text. */
  const has = (text: string) => template.startsWith(text, at);
  /** The piece for a condition that follows `opener`. */
  const condition = (opener: string, start: string): Piece => {
    const { source, end } = expressionAt(template, at + opener.length);
    return { end, code: `${start}if (${source}\n) {` };
  };

  if (has("{#each")) return eachAt(template, at);
  if (has("{#if")) return condition("{#if", "");
  if (has("{:else if")) return condition("{:else if", "} else ");
  if (has("{:else}")) return { end: at + "{:else}".length, code: "} else {" };
  if (has("{/if}")) return { end: at + "{/if}".length, code: "}" };
  if (has("{/each}")) return { end: at + "{/each}".length, code: "});" };

  const comment = /\{\s*\/\*[\s\S]*?\*\/\s*\}/y;
  comment.lastIndex = at;
  if (comment.test(template)) return { end: comment.lastIndex, code: "" };

  const { source, end } = expressionAt(template, at + 1);
  return { end, code: `show((${source}\n));` };
}

/** Text as it is written in markup, with the characters that mean something there escaped. */
const escape = (text: string) =>
  text.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");

/** A value as text the way JSX shows it, with `separator` between a list's items. */
function shown(value: unknown, separator: string): string {
  if (Array.isArray(value))
    return value.map((item) => shown(item, separator)).join(separator);
  if (value === null || value === undefined || value === false) return "";
  const simple = value as string | number | true;
  return String(simple);
}

/** A `style` object as CSS. The only plain number with a unit in these drawings is a font's size. */
const css = (style: object) =>
  Object.entries(style)
    .map(
      ([name, value]) =>
        `${name.replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`)}:${shown(value, "")}` +
        (name === "fontSize" && typeof value === "number" ? "px" : ""),
    )
    .join(";");

/** The next `{` or CDATA section from `at` on, or -1. */
function nextBrace(template: string, at: number): number {
  const next = template.slice(at).search(/\{|<!\[CDATA\[/);
  return next < 0 ? -1 : at + next;
}

/**
 * Runs a drawing's template with Node.js.
 *
 * @param template - A drawing that this repository holds.
 * @returns The markup it gives, which `expandTemplate` must give too.
 * @throws Error for template text this reference doesn't know, and whatever the
 *   drawing's own expressions throw.
 */
export function expandWithNode(template: string): string {
  let program = "";

  // The program names its texts by their place in this list. No text from the
  // drawing has to be written into it as code, only the expressions.
  const literals: string[] = [];
  const addText = (literal: string) => {
    program += `text(${String(literals.length)});\n`;
    literals.push(literal);
  };

  let at = 0;
  while (at < template.length) {
    // CDATA is copied as it stands: the braces in it belong to CSS.
    if (template.startsWith("<![CDATA[", at)) {
      const end = template.indexOf("]]>", at);
      addText(template.slice(at, end));
      at = end;
    }
    const brace = nextBrace(template, at);
    const text = template.slice(at, brace < 0 ? template.length : brace);
    addText(text);
    if (brace < 0) break;
    if (template[brace] === "<") {
      at = brace;
      continue;
    }
    const piece = pieceAt(template, brace);
    program += `${piece.code}\n`;
    at = piece.end;
  }

  let output = "";
  const run = new Script(
    `((text, show) => {${program}})`,
  ).runInThisContext() as (
    text: (place: number) => void,
    show: (value: unknown) => void,
  ) => void;
  run(
    (place) => {
      output += literals[place] ?? "";
    },
    (value) => {
      // It is an attribute's value when the output so far ends inside a tag.
      if (!/<[^<>]*\s[\w:-]+=$/.test(output)) {
        output += escape(shown(value, ""));
        return;
      }

      // An attribute with nothing for a value is not written, with its name.
      if (value === null || value === undefined || value === false) {
        output = output.replace(/\s[\w:-]+=$/, "");
        return;
      }
      const isStyle = output.endsWith(" style=") && typeof value === "object";
      const written = isStyle ? css(value) : shown(value, " ");
      output += `"${escape(written).replaceAll('"', "&quot;")}"`;
    },
  );
  return output;
}
