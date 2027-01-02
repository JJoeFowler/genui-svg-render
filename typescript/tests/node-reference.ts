/**
 * A second, much smaller way to run a drawing, to compare the library with. It
 * turns the template into a JavaScript program and lets Node.js run it, so what
 * an expression means is decided by a real JavaScript engine and not by
 * anyone's reading of the rules.
 *
 * It has no limits and no protection, so it is only for the drawings in this
 * repository. It knows the template language only as far as those use it, and
 * throws on anything else.
 */
import { Script } from "node:vm";

/**
 * What the chat's page gives a drawing's code and Node.js doesn't have, as a
 * page does it when it is first shown.
 */
export const PAGE = {
  /**
   * A state of the page.
   *
   * @param initial - Its first value, or a function that gives it.
   * @returns The value, and a function that would change it.
   */
  useState: (initial: unknown) => [
    // Only a function without parameters is given here, so nothing else about
    // its type matters.
    typeof initial === "function" ? (initial as () => unknown)() : initial,
    () => undefined,
  ],

  /**
   * A value worked out once.
   *
   * @param make - What works it out.
   * @returns The value.
   */
  useMemo: (make: () => unknown) => make(),
};

/** Where one piece of a template ends, and the program text it becomes. */
interface Piece {
  /** The position in the template right after the piece. */
  readonly end: number;

  /** A part of a program, which need not be whole on its own. */
  readonly code: string;
}

/**
 * Whether Node.js accepts this text as one expression.
 *
 * @param source - The text to try. It is compiled, not run.
 * @returns False for an empty text too.
 */
function isExpression(source: string): boolean {
  try {
    new Script(`(${source}\n)`);
    return source.trim() !== "";
  } catch {
    return false;
  }
}

/**
 * Whether Node.js accepts this text as statements of their own.
 *
 * @param source - The text to try. It is compiled, not run.
 * @returns True for an empty text too, which no definition is.
 */
function isStatement(source: string): boolean {
  try {
    // In a block, a name that this process already has can be defined again.
    new Script(`{${source}\n}`);
    return true;
  } catch {
    return false;
  }
}

/**
 * The expression that starts at `from` and ends before a `}`. The right `}` is
 * the first one that leaves an expression Node.js accepts, so strings, braces,
 * and comments need no rules of their own here.
 *
 * @param template - The whole template.
 * @param from - Where the expression starts.
 * @returns Its source, and the position after its `}`.
 * @throws Error when no `}` leaves an expression.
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

/**
 * The piece for an `{#each LIST as item, index}`, whose list is an expression.
 *
 * @param template - The whole template.
 * @param at - Where the `{` is.
 * @returns The piece that opens the loop.
 * @throws Error when nothing before an `as` is an expression.
 */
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

/**
 * The piece for a definition: `{@body const name = value}`, or the same with
 * `@module`.
 *
 * It becomes a plain `const` in the program. The braces of the loops around it
 * are the program's own, so JavaScript decides what can see the name. A
 * definition must come before its first use, as all of these drawings have it;
 * the library also takes the other order, which its own cases check.
 *
 * As for an expression, the right `}` is the first one that leaves something
 * Node.js accepts, so the braces of a function's body need no rules here.
 *
 * @param template - The whole template.
 * @param at - Where the `{` is.
 * @returns The piece, or undefined when no definition stands there.
 * @throws Error when no `}` leaves a definition.
 */
function definitionAt(template: string, at: number): Piece | undefined {
  // The words up to `const`, which stays in the program.
  const opener = /\{@(?:body|module)\s+(?=const\s)/y;
  opener.lastIndex = at;
  if (!opener.test(template)) return undefined;
  const start = opener.lastIndex;

  let close = template.indexOf("}", start);
  while (close >= 0) {
    const source = template.slice(start, close);
    if (isStatement(source)) return { end: close + 1, code: `${source}\n;` };
    close = template.indexOf("}", close + 1);
  }
  throw new Error(`No definition at ${template.slice(at, at + 60)}`);
}

/**
 * The piece that starts with the `{` at `at`.
 *
 * @param template - The whole template.
 * @param at - Where the `{` is.
 * @returns The piece, up to and with its `}`.
 * @throws Error for a block this reference doesn't know.
 */
function pieceAt(template: string, at: number): Piece {
  /**
   * Whether the template goes on with this text.
   *
   * @param text - The start of a block tag.
   * @returns Whether it stands at `at`.
   */
  const has = (text: string) => template.startsWith(text, at);
  /**
   * The piece for a condition that follows `opener`.
   *
   * @param opener - The tag up to its condition.
   * @param start - Program text to put before the `if`.
   * @returns The piece.
   */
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

  const definition = definitionAt(template, at);
  if (definition) return definition;

  const { source, end } = expressionAt(template, at + 1);
  return { end, code: `show((${source}\n));` };
}

/**
 * Text as it is written in markup, with the characters that mean something
 * there escaped.
 *
 * @param text - A value as text.
 * @returns The text as markup.
 */
const escape = (text: string) =>
  text.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");

/**
 * A value as text the way JSX shows it, with `separator` between a list's
 * items.
 *
 * @param value - What an expression gave.
 * @param separator - What goes between a list's items.
 * @returns The text; empty for null, undefined and false.
 */
function shown(value: unknown, separator: string): string {
  if (Array.isArray(value))
    return value.map((item) => shown(item, separator)).join(separator);
  if (value === null || value === undefined || value === false) return "";
  // An object or a function would be shown wrong. No drawing here shows one,
  // and the comparison with the library would find it.
  const simple = value as string | number | true;
  return String(simple);
}

/**
 * A `style` object as CSS. The only plain number with a unit in these drawings
 * is a font's size.
 *
 * @param style - The object a `style` attribute was given.
 * @returns The declarations, with a `;` between them.
 */
const css = (style: object) =>
  Object.entries(style)
    .map(
      ([name, value]) =>
        `${name.replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`)}:${shown(value, "")}` +
        (name === "fontSize" && typeof value === "number" ? "px" : ""),
    )
    .join(";");

/**
 * The next `{` or CDATA section from `at` on, or -1.
 *
 * @param template - The whole template.
 * @param at - Where to start looking.
 * @returns The position.
 */
function nextBrace(template: string, at: number): number {
  const next = template.slice(at).search(/\{|<!\[CDATA\[/);
  return next < 0 ? -1 : at + next;
}

/**
 * Runs a drawing's template with Node.js, or a whole answer as if it were one.
 *
 * @param template - A drawing or an answer that this repository holds.
 * @returns The markup it gives, which `expandTemplate` must give too.
 * @throws Error for template text this reference doesn't know, and whatever the
 *   drawing's own expressions throw.
 */
export function expandWithNode(template: string): string {
  let program = "";

  // The program names its texts by their place in this list. No text from the
  // drawing has to be written into it as code, only the expressions.
  const literals: string[] = [];

  /**
   * Adds a piece of plain markup to the program.
   *
   * @param literal - The markup.
   */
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
  // A script's result has no type; this one is the function written in it.
  const run = new Script(
    `((text, show, DIL) => {${program}})`,
  ).runInThisContext() as (
    text: (place: number) => void,
    show: (value: unknown) => void,
    page: typeof PAGE,
  ) => void;
  run(
    (place) => {
      output += literals[place] ?? "";
    },
    (value) => {
      // It is an attribute's value when the output so far ends inside a tag.
      // Only the last tag can be open. Searching all of the output for every
      // value took seconds for a drawing with thousands of them.
      const lastTag = output.slice(output.lastIndexOf("<"));
      if (!/^<[^<>]*\s[\w:-]+=$/.test(lastTag)) {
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
    PAGE,
  );
  return output;
}

/**
 * Runs a whole answer with Node.js and cuts the drawings out of what it gives.
 *
 * The answer runs as one program, and the drawings are looked for afterwards.
 * So a loop or a definition around a drawing needs no rules: a drawing in a
 * loop is simply there once for each round. That is the other way round from
 * the library, which finds the drawings first.
 *
 * @param answer - An answer that this repository holds. Everything in it is
 *   run, so what stands around its drawings may only use what this reference
 *   knows.
 * @returns The markup of each outermost `<svg>`, in order. The step that makes
 *   an SVG file of it is still to be done.
 */
export function drawingsWithNode(answer: string): string[] {
  const output = expandWithNode(answer);
  const drawings: string[] = [];

  // An `<svg>` inside another belongs to it, so the open ones are counted.
  let open = 0;
  let start = 0;
  for (const tag of output.matchAll(/<svg[\s>]|<\/svg>/g)) {
    if (tag[0] !== "</svg>") {
      if (open === 0) start = tag.index;
      open += 1;
      continue;
    }
    open -= 1;
    if (open === 0)
      drawings.push(output.slice(start, tag.index + "</svg>".length));
  }
  return drawings;
}

/** A number as it is written in a drawing, such as `48`, `-0.5` or `1e-7`. */
const WRITTEN_NUMBER = /-?(?:\d+(?:\.\d*)?|\.\d+)(?:e[-+]?\d+)?/gi;

/**
 * The same, or a name: an attribute that holds one, or a reference to one. A name
 * can have a number in it, and must be the same whatever that is.
 */
const NUMBER_OR_NAME = new RegExp(
  `\\b(?:id|href|class)="[^"]*"|url\\([^)]*\\)|${WRITTEN_NUMBER.source}`,
  "gi",
);

/**
 * How many steps apart two numbers may be when only an engine's rounding differs.
 * A step is the distance to the next number a computer can hold. In the gallery,
 * Node.js 22 needs up to 4 on Linux, and newer versions none at all. A few more
 * are allowed because the next drawing may add up more of them.
 */
const ROUNDING_STEPS = 16n;

/**
 * Gives a number its place among all numbers a computer can hold.
 *
 * @param value - A number.
 * @returns Its bits, read as a whole number: one more for the next number away
 *   from 0.
 */
function placeOf(value: number): bigint {
  const bytes = new DataView(new ArrayBuffer(8));
  bytes.setFloat64(0, Math.abs(value));
  return bytes.getBigUint64(0);
}

/**
 * Whether two numbers differ by no more than an engine's rounding.
 *
 * Node.js leaves `a ** b` to the computer's own mathematical library, and the
 * one on Linux gives another last digit than the one on Windows for some
 * values. So do older versions of Node.js. The library under test works powers
 * out itself and gives the same digits everywhere, so a comparison with Node.js
 * can't ask for them.
 *
 * A whole number must be exactly the same, because it may be a label, an index
 * or a part of a name. So must the sign: a shape on the other side of 0 is no
 * rounding, and neither is a 0 that became something else.
 *
 * @param a - A number.
 * @param b - Another one.
 * @returns True when they are the same but for rounding.
 */
function isRounding(a: number, b: number): boolean {
  if (Object.is(a, b)) return true;
  if (Number.isInteger(a) || Number.isInteger(b)) return false;
  if (!Number.isFinite(a) || !Number.isFinite(b)) return false;
  if (Math.sign(a) !== Math.sign(b)) return false;
  const distance = placeOf(a) - placeOf(b);
  return distance <= ROUNDING_STEPS && distance >= -ROUNDING_STEPS;
}

/**
 * Takes the last digits of the numbers in a drawing from another one, so that
 * both can be compared as texts although an engine rounded differently.
 *
 * The numbers of both texts are paired in the order they stand in. Where a pair
 * differs by no more than rounding (`isRounding`), the result has the one from
 * `reference`. Everything else stays as it is in `text`: other characters, whole
 * numbers, numbers in an `id` or a reference, numbers that really differ, and the
 * same number written in another way. So the comparison still shows each true
 * difference, and a number too many or too few shows as well, because the pairs
 * after it no longer match.
 *
 * @param text - The drawing whose last digits may differ.
 * @param reference - The drawing to take the last digits from.
 * @returns `text`, with the last digits of `reference` where only they differ.
 */
export function withLastDigitsOf(text: string, reference: string): string {
  const wanted = reference.match(NUMBER_OR_NAME) ?? [];
  let position = 0;

  return text.replace(NUMBER_OR_NAME, (written) => {
    const other = wanted[position++];
    // Only a number ends in a digit or its point.
    if (other === undefined || /[")]$/.test(written)) return written;
    const [a, b] = [Number(written), Number(other)];
    return a !== b && isRounding(a, b) ? other : written;
  });
}

/**
 * The same for the value of an expression: takes the last digits of its numbers
 * from another value, at any depth of a list.
 *
 * @param value - The value whose last digits may differ.
 * @param reference - The value to take the last digits from.
 * @returns `value`, with the numbers of `reference` where only rounding differs.
 */
export function withRoundingOf(value: unknown, reference: unknown): unknown {
  if (Array.isArray(value) && Array.isArray(reference)) {
    const others: unknown[] = reference;
    return value.map((item, index) => withRoundingOf(item, others[index]));
  }
  const areNumbers = typeof value === "number" && typeof reference === "number";
  return areNumbers && isRounding(value, reference) ? reference : value;
}
