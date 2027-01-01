/**
 * The `<svg>` drawings ChatGPT writes inside its generative-UI markup, made
 * into plain SVG. The markup is JSX with Svelte-style blocks:
 *
 *   {#each [64,160,256] as x, i} … {/each}
 *   {#if i===0} … {:else if i===1} … {:else} … {/if}
 *   {@body const x = 5}
 *   cx={x}   d={`M${x-20} 65`}   <text>{i}</text>   strokeWidth="2"
 *
 * and it leans on the page around it: `currentColor`, `width="100%"`, the
 * page's font. `genuiSvgToSvg` runs the blocks and expressions and fixes all
 * of that, so the drawing renders on its own. Pure string work: no DOM.
 *
 * The template is handled in three steps: `tokenizeTemplate` cuts the markup
 * into text, `{expression}` and block tokens, `buildTree` nests the blocks,
 * and `render` runs them into plain markup. `toValidSvg` then fixes the names
 * and the root element. One `Budget` covers a whole drawing, every expression
 * and loop round included, and the markup it builds is capped at
 * `MAX_MARKUP` characters.
 */
import {
  chargeNames,
  chargePlaces,
  chargeScan,
  drawingBudget,
  ExprError,
  logicalSize,
  refusing,
  spend,
  type Budget,
} from "./budget.js";
import { DrawingSet, ListIterator, share, type Scope } from "./containers.js";
import {
  LazyDefinition,
  readDefinition,
  type WrittenDefinition,
} from "./definitions.js";
import {
  bindItem,
  boundedFrom,
  callerScope,
  canNameValue,
  closingBracket,
  evalInDrawing,
  loopAs,
  matchBrace,
  parsePattern,
  skipComment,
  useDefinitions,
  type Pattern,
  type Resolver,
} from "./expr.js";
import { NAMED_CHARACTERS } from "./entities.js";
import { rawSections, readDoctype } from "./raw-sections.js";

/**
 * The start of an attribute whose value is an expression: its name, and its
 * text up to that value, such as ` cx=`. It is kept apart from the text before
 * it, since an attribute whose value comes out empty is not written at all.
 */
interface OpenAttribute {
  /** Its name, as the markup has it. */
  name: string;

  /** Its text up to the value, with at most one space before it. */
  text: string;
}

/** The marks an attribute's value can stand between. */
type Quote = '"' | "'";

/** What an `#each` tag says. */
interface EachHead {
  /** The list's source. */
  src: string;

  /** What each item goes to: a name, or a pattern that takes it apart. */
  item: Pattern;

  /** The names in `item`. */
  names: string[];

  /** The name of the item's place, or null for none. */
  index: string | null;
}

/**
 * One piece of the markup: plain text, an `{expression}` (with the attribute it
 * is the value of, or the quotes it stands between, when there are any), or one
 * of the block tags `{#each …}`, `{#if …}`, `{:else if …}`, `{:else}`,
 * `{/each}`, `{/if}`, or a definition, `{@body const …}`.
 */
type TemplateToken =
  | { t: "text"; s: string }
  | {
      t: "expr";
      src: string;
      attribute: OpenAttribute | null;
      quote: Quote | null;
    }
  | ({ t: "each" } & EachHead)
  | { t: "define"; written: WrittenDefinition }
  | { t: "if"; src: string }
  | { t: "elseif"; src: string }
  | { t: "else" }
  | { t: "endeach" }
  | { t: "endif" };

/**
 * The markup as a tree: text, an expression, a definition for the nodes beside
 * it, an `#each` with the body it repeats, or an `#if` with its branches in
 * order (the `:else` branch has a null condition).
 */
type TemplateNode =
  | { type: "text"; s: string }
  | {
      type: "expr";
      src: string;
      attribute: OpenAttribute | null;
      quote: Quote | null;
    }
  | { type: "define"; written: WrittenDefinition }
  | ({ type: "each"; body: TemplateNode[] } & EachHead)
  | { type: "if"; branches: { src: string | null; body: TemplateNode[] }[] };

/**
 * A block tag's inside: `#each`, `#if`, `:else` or `/each`, and whatever
 * follows the word.
 */
const BLOCK_TAG = /^([#:/])(\w+)\s*([\s\S]*)$/;

/**
 * The `if …` after `:else`, which makes it an `{:else if …}`; `if(…)` needs no
 * space.
 */
const ELSE_IF = /^if\b\s*([\s\S]+)$/;

/**
 * What follows the `as` of an `#each`: the item's name, the index's name when
 * there is one, and a key in parentheses. Nothing after the comma means no
 * index, the same as no comma.
 */
const EACH_NAMES =
  /^\s*([A-Za-z_$][\w$]*)\s*(?:,\s*(?:([A-Za-z_$][\w$]*)\s*)?)?(?:\([\s\S]*\)\s*)?$/;

/**
 * What follows the pattern of an `#each`, `{x, y}, i (key)`: the index's name
 * and the key, each of them optional.
 */
const AFTER_PATTERN =
  /^\s*(?:,\s*(?:([A-Za-z_$][\w$]*)\s*)?)?(?:\([\s\S]*\)\s*)?$/;

/**
 * A definition's tag. ChatGPT writes `{@body const …}` and `{@module const …}`,
 * Svelte `{@const …}`.
 */
const DEFINITION = /^@(?:(?:body|module)\b|(?=const\b))\s*([\s\S]*)$/;

/**
 * What can start a name in XML, for a pattern's character class. The ranges are
 * those of XML 1.0, without the `:` that sets a prefix apart, and without the
 * two characters that are space in JSX, U+1680 and U+FEFF. They hold the
 * letters of every script, so a pattern that uses them needs the `u` flag.
 */
const NAME_START_CLASS = String.raw`A-Za-z_\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u02ff\u0370-\u037d\u037f-\u167f\u1681-\u1fff\u200c-\u200d\u2070-\u218f\u2c00-\u2fef\u3001-\ud7ff\uf900-\ufdcf\ufdf0-\ufefe\uff00-\ufffd\u{10000}-\u{effff}`;

/** What else a name in XML can go on with, for a pattern's character class. */
const NAME_CLASS = String.raw`\u0300-\u036f${NAME_START_CLASS}0-9.\-\u00b7\u203f\u2040`;

/**
 * The attribute at the end of the text before an expression, as in ` cx=`
 * before `{x}`, with one space before it when there is one and any around the
 * `=`. A match may only start where a name does: tried from every letter of a
 * long word, the search takes the square of the word's length.
 */
const ATTRIBUTE_BEFORE = new RegExp(
  `\\s?(?<![${NAME_CLASS}:])([${NAME_CLASS}:]+)\\s*=\\s*$`,
  "u",
);

/**
 * Markup past this many characters is refused: a drawing's, what it runs into,
 * and what `toValidSvg` is given.
 */
const MAX_MARKUP = 2_000_000;

/**
 * `{#each}` and `{#if}` blocks nested deeper than this are refused; real
 * drawings nest two or three.
 */
const MAX_BLOCKS = 64;

/**
 * Where the markup read so far has left off: inside a tag or not, and inside
 * a quoted attribute value (the quote character) or not. A `>` inside a
 * quoted value (`aria-label="a > b"`) does not end the tag.
 */
interface TagState {
  /** Whether a tag has opened and not yet ended. */
  inTag: boolean;

  /** The quote around the value it is in, or null outside a quoted value. */
  quote: Quote | null;
}

/**
 * What makes the `<` before it start a tag, a comment or the like. Any other
 * `<` is text, as in `a < b`. A brace counts, so that `<{name}>` is refused as
 * a tag without a name and not shown as text.
 */
const STARTS_TAG = /[A-Za-z/!?{]/;

/**
 * What can follow an attribute's value in a tag, so that no space has to be
 * added.
 */
const AFTER_VALUE = /[\s/>]/;

/**
 * Moves `state` past `ch`, one character of plain markup text with `next` after
 * it.
 *
 * @param state - Where the text before `ch` left off, which this changes.
 * @param ch - The character.
 * @param next - The one after it; empty at the end of the text.
 */
function stepTag(state: TagState, ch: string, next: string): void {
  if (state.quote) {
    if (ch === state.quote) state.quote = null;
  } else if (state.inTag && (ch === '"' || ch === "'")) state.quote = ch;
  else if (ch === "<") state.inTag ||= STARTS_TAG.test(next);
  else if (ch === ">") state.inTag = false;
}

/**
 * The parts of an `#each` head, `EXPR as item, index (key)`: the list's
 * expression, the item's name or pattern and the index's name (null when there
 * is none).
 * The key only matters for re-rendering, so it is left out unread. Without an
 * `as`, or with a name no expression could use, such as `if`, it is an
 * `ExprError`.
 *
 * @param head - What follows `#each`, without the braces.
 * @returns The list's source, what each item goes to, and the index's name.
 * @throws {ExprError} With `bad-template` for a head it cannot read, or
 *   `syntax` when a string or comment in it never ends.
 */
function eachHead(head: string): EachHead {
  const as = loopAs(head);
  const bad = new ExprError(`Bad #each: ${head}`, "bad-template");
  if (as < 0) throw bad;
  const src = head.slice(0, as);
  const rest = head.slice(as + 4);
  const [, item, index] = EACH_NAMES.exec(rest) ?? [];
  if (item !== undefined) {
    if (!canNameValue(item) || !canNameValue(index ?? "")) throw bad;
    return { src, item, names: [item], index: index ?? null };
  }

  const start = rest.search(/\S/);
  if (start < 0 || !"[{".includes(rest.charAt(start))) throw bad;
  const end = closingBracket(rest, start) + 1;
  const after = end > 0 ? AFTER_PATTERN.exec(rest.slice(end)) : null;
  if (!after || !canNameValue(after[1] ?? "")) throw bad;
  try {
    const { pattern, names } = parsePattern(
      rest.slice(start, end),
      drawingBudget(),
    );
    return { src, item: pattern, names, index: after[1] ?? null };
  } catch {
    throw bad;
  }
}

/**
 * Whether the inside of a `{…}` is only comments and space, which show nothing.
 *
 * @param inner - What the braces hold, trimmed.
 * @returns True for nothing at all, too.
 * @throws {ExprError} With `syntax` for a comment that never closes.
 */
function isOnlyComments(inner: string): boolean {
  let i = 0;
  while (i < inner.length) {
    const next = /\s/.test(inner.charAt(i)) ? i + 1 : skipComment(inner, i);
    if (next === i) return false;
    i = next;
  }
  return true;
}

/**
 * The token for a block tag, such as `{#each …}`, `{/if}` or `{@body …}`. A
 * word this does
 * not know, such as Svelte's `{#key}` or a mistyped `{:elseif}`, is an
 * `ExprError`: shown as text, it would leave its source in the middle of the
 * picture, and both branches of an `{#if}` beside each other.
 *
 * @param inner - What the braces of the tag hold, trimmed.
 * @returns The token, or null when this is no block tag but an expression.
 * @throws {ExprError} With `bad-template` for an unknown word, or as `eachHead`
 *   does.
 */
export function blockToken(inner: string): TemplateToken | null {
  const definition = DEFINITION.exec(inner)?.[1];
  if (definition !== undefined)
    return { t: "define", written: readDefinition(definition) };
  const [, sigil, word, rest = ""] = BLOCK_TAG.exec(inner) ?? [];
  if (sigil === undefined || word === undefined) return null;
  switch (sigil + word) {
    case "#each":
      return { t: "each", ...eachHead(rest) };
    case "#if":
      return { t: "if", src: rest };
    case ":else": {
      if (rest === "") return { t: "else" };
      const condition = ELSE_IF.exec(rest)?.[1];
      if (condition !== undefined) return { t: "elseif", src: condition };
      break;
    }
    case "/each":
      return { t: "endeach" };
    case "/if":
      return { t: "endif" };
  }
  throw new ExprError(`Unknown block {${inner}}`, "bad-template");
}

/**
 * The markup's tokens. Text runs up to each `{`, and the matching `}` (found
 * with `matchBrace`, so braces inside strings do not count) ends a block tag
 * or an expression. A `{` with no matching `}` is an `ExprError`, as it is in
 * JSX: the drawing is broken, and finding that out at once keeps the scan
 * linear. A comment, CDATA or document type is text as it stands: a brace or an
 * apostrophe in one means nothing.
 *
 * The tag state is followed through the plain text, so an expression knows
 * whether it is an attribute value: unquoted after `name=` inside a tag
 * (`cx={x}`, JSX), or inside a quoted value (`class="a {b}"`, Svelte, where
 * it is part of the text of the value). Any other place in a tag is an
 * `ExprError`: the value would become a name, as `{cx}` would write `5` for
 * Svelte's `cx={cx}`.
 *
 * Two things that only mean something on a page are left out here: the tags
 * `<>` and `</>`, which group elements in JSX, and what an event such as
 * `onClick` runs. Such a function is not even read, so that it can't cause a
 * refusal.
 *
 * @param src - The markup.
 * @returns The tokens in order. Put together again, their texts are the whole
 *   markup but for its comments in braces and what is left out.
 * @throws {ExprError} With `too-large` past `MAX_MARKUP`, `syntax` for a `{`
 *   without its `}`, or `bad-template` for an unknown block or a value where a
 *   tag can have none.
 */
function tokenizeTemplate(src: string): TemplateToken[] {
  if (src.length > MAX_MARKUP)
    throw new ExprError("The drawing is too large", "too-large");
  const out: TemplateToken[] = [];
  let text = "";
  const state: TagState = { inTag: false, quote: null };
  const afterRaw = rawSections(src);
  let i = 0;
  while (i < src.length) {
    const ch = src.charAt(i);
    const rawEnd = ch === "<" && !state.inTag ? afterRaw(i) : i;
    if (rawEnd > i) {
      text += src.slice(i, rawEnd);
      i = rawEnd;
      continue;
    }
    if (ch === "<" && !state.inTag) {
      const group = src.startsWith("<>", i) || src.startsWith("</>", i);
      if (group) {
        // The text before it is a node of its own, as before a comment. Nodes
        // are charged, so both packages have to count them alike.
        if (text) out.push({ t: "text", s: text });
        text = "";
        i = src.indexOf(">", i) + 1;
        continue;
      }
    }
    if (ch !== "{") {
      stepTag(state, ch, src.charAt(i + 1));
      text += ch;
      i++;
      continue;
    }
    const end = matchBrace(src, i);
    const inner = src.slice(i + 1, end).trim();
    i = end + 1;

    // An attribute this is the value of takes its name from the text before.
    const quote = state.inTag ? state.quote : null;
    const opened = state.inTag && !quote ? ATTRIBUTE_BEFORE.exec(text) : null;

    // Between tags a comment shows nothing. As a value it is refused below, as
    // an empty expression: the attribute would be left without one.
    if (!opened && isOnlyComments(inner)) {
      // The text before it is done, or every further comment would search it
      // again.
      if (text) out.push({ t: "text", s: text });
      text = "";
      continue;
    }
    // A definition inside a tag is refused below, as a value without a name.
    const block =
      state.inTag && inner.startsWith("@") ? null : blockToken(inner);
    if (block) {
      if (text) out.push({ t: "text", s: text });
      text = "";
      out.push(block);
      continue;
    }

    if (state.inTag && !opened && !quote)
      throw new ExprError(`A value without a name: {${inner}}`, "bad-template");

    if (opened) text = text.slice(0, opened.index);
    if (text) out.push({ t: "text", s: text });
    text = "";
    if (!opened || !EVENT_NAME.test(opened[1] ?? ""))
      out.push({
        t: "expr",
        src: inner,
        attribute: opened ? { name: opened[1] ?? "", text: opened[0] } : null,
        quote,
      });
    // JSX needs no space after a value in braces. If this attribute is left
    // out, the space before it goes too, and the next name would run into the
    // one before.
    if (opened && !AFTER_VALUE.test(src.charAt(i)))
      out.push({ t: "text", s: " " });
  }
  if (text) out.push({ t: "text", s: text });
  return out;
}

/**
 * The tokens nested into a tree: an `#each` holds everything up to its
 * `{/each}`, an `#if` holds each branch up to the next `{:else …}` or its
 * `{/if}`. A closing or `:else` tag with nothing open, a block that never
 * closes (a reply cut off mid-drawing), a branch after `{:else}` and blocks
 * nested past `MAX_BLOCKS` are each an `ExprError`, so a broken template is
 * kept as its source rather than drawn wrong.
 *
 * @param tokens - The tokens, as `tokenizeTemplate` gives them.
 * @returns The outermost nodes, in order.
 * @throws {ExprError} With `bad-template` for blocks that do not match each
 *   other, or `too-deep` past `MAX_BLOCKS`.
 */
function buildTree(tokens: TemplateToken[]): TemplateNode[] {
  let k = 0;
  let depth = 0;

  /**
   * Nodes up to, not including, the first token whose kind is in `stops`.
   *
   * It calls itself for the body of a block, with the tags that may end it, and
   * checks that the right one is there.
   *
   * @param stops - The kinds of token that end the block; none for the
   *   outermost one.
   * @returns The nodes. The token that ended them is still to be read, or there
   *   is none left.
   * @throws {ExprError} As `buildTree` does.
   */
  const block = (stops: TemplateToken["t"][]): TemplateNode[] => {
    if (++depth > MAX_BLOCKS)
      throw new ExprError("Blocks nested too deeply", "too-deep");
    const nodes: TemplateNode[] = [];
    for (let tok = tokens[k]; tok && !stops.includes(tok.t); tok = tokens[k]) {
      k++;
      switch (tok.t) {
        case "text":
          nodes.push({ type: "text", s: tok.s });
          break;
        case "expr":
          nodes.push({
            type: "expr",
            src: tok.src,
            attribute: tok.attribute,
            quote: tok.quote,
          });
          break;
        case "define":
          nodes.push({ type: "define", written: tok.written });
          break;
        case "each": {
          const body = block(["endeach"]);
          if (tokens[k]?.t !== "endeach")
            throw new ExprError("Unclosed {#each}", "bad-template");
          k++;
          nodes.push({
            type: "each",
            src: tok.src,
            item: tok.item,
            names: tok.names,
            index: tok.index,
            body,
          });
          break;
        }
        case "if": {
          const branches: { src: string | null; body: TemplateNode[] }[] = [
            { src: tok.src, body: block(["elseif", "else", "endif"]) },
          ];
          for (let b = tokens[k]; b && b.t !== "endif"; b = tokens[k]) {
            if (branches.at(-1)?.src === null)
              throw new ExprError("A branch after {:else}", "bad-template");
            k++;
            branches.push({
              src: b.t === "elseif" ? b.src : null,
              body: block(["elseif", "else", "endif"]),
            });
          }
          if (tokens[k]?.t !== "endif")
            throw new ExprError("Unclosed {#if}", "bad-template");
          k++;
          nodes.push({ type: "if", branches });
          break;
        }
        default:
          throw new ExprError(`Unexpected {${tok.t}}`, "bad-template");
      }
    }
    depth--;
    return nodes;
  };
  return block([]);
}

/**
 * Text made safe inside an element: `&`, `<` and `>` as entities.
 *
 * @param s - Any text.
 * @returns The text as markup.
 */
const escText = (s: string) =>
  s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

/**
 * Text made safe inside a double-quoted attribute value: as for an element,
 * plus `"`.
 *
 * @param s - Any text.
 * @returns The text as it stands between two `"`.
 */
const escAttr = (s: string) => escText(s).replace(/"/g, "&quot;");

/**
 * How to make a value safe where it stands: inside the quotes given, or in
 * text.
 */
const ESCAPES = {
  '"': escAttr,
  /**
   * As between two `"`, and with `'` made safe, which would end the value.
   *
   * @param s - Any text.
   * @returns The text as it stands between two `'`.
   */
  "'": (s: string) => escAttr(s).replace(/'/g, "&apos;"),
};

/**
 * `strokeWidth` → `stroke-width`: a dash and the lowercase letter for each
 * capital.
 *
 * @param s - A name as JSX writes it.
 * @returns The name with dashes, and unchanged without a capital from A to Z.
 */
const kebab = (s: string) => s.replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`);

/**
 * CSS properties whose plain numbers have no unit, as React leaves them; others
 * get `px`. A custom property of the drawing's own, such as `--scale`, has none
 * either.
 */
const UNITLESS = new Set([
  "opacity",
  "fill-opacity",
  "stroke-opacity",
  "stop-opacity",
  "flood-opacity",
  "font-weight",
  "line-height",
  "z-index",
  "flex",
  "flex-grow",
  "flex-shrink",
  "order",
  "stroke-width",
  "stroke-miterlimit",
  "stroke-dashoffset",
  "stroke-dasharray",
  "animation-iteration-count",
  "aspect-ratio",
  "border-image-outset",
  "border-image-slice",
  "border-image-width",
  "column-count",
  "columns",
  "grid-area",
  "grid-column",
  "grid-column-end",
  "grid-column-start",
  "grid-row",
  "grid-row-end",
  "grid-row-start",
  "line-clamp",
  "orphans",
  "scale",
  "tab-size",
  "widows",
  "zoom",
]);

/** What a browser puts before the name of a property that is only its own. */
const BROWSER_PREFIX = /^-(?:webkit|moz|ms|o)-/;

/**
 * A style's name in CSS. `ms` is the one browser prefix that JSX writes without
 * a capital, so `kebab` alone would leave out its first dash.
 *
 * @param name - The name as a `style` object has it.
 * @returns The name CSS knows.
 */
const cssName = (name: string) =>
  isCustomProperty(name) ? name : kebab(name).replace(/^ms-/, "-ms-");

/**
 * A custom property's name keeps its capitals, and its number has no unit.
 *
 * @param name - A style's name.
 * @returns Whether it starts with two dashes.
 */
const isCustomProperty = (name: string) => name.startsWith("--");

/**
 * The refusal of a drawing that writes more than `MAX_MARKUP`, charged like one
 * that was finished with that much.
 *
 * Writing it took as long, and a loop around a drawing can do it thousands of
 * times: a text of `<` alone is four times as long once it is escaped.
 *
 * @param budget - The drawing's budget.
 * @returns The error, to be thrown.
 * @throws {ExprError} With `too-much-work` when the budget has less left.
 */
function tooLarge(budget: Budget): ExprError {
  spend(budget, MAX_MARKUP);
  return new ExprError("The drawing is too large", "too-large");
}

/**
 * The markup a drawing builds, written piece by piece. Each piece is checked
 * against `MAX_MARKUP` before it is added, so no single piece can take the
 * drawing past it, and every value a piece is made from spends a step of the
 * budget: an array shown many times costs each time it is walked.
 */
class Writer {
  /** The pieces in order, joined only at the end. */
  private readonly parts: string[] = [];

  /** The characters in all of them together. */
  private length = 0;

  /**
   * Starts with nothing written.
   *
   * @param budget - The drawing's budget, which each value shown spends.
   */
  constructor(private readonly budget: Budget) {}

  /**
   * Adds `text`, refusing the drawing when it would grow past `MAX_MARKUP`. An
   * empty one is not kept: a loop can show millions of them, which take memory
   * and never reach that limit.
   *
   * @param text - Markup, already escaped.
   * @throws {ExprError} As `tooLarge` gives it when the markup would become too
   *   long. Nothing is added then.
   */
  add(text: string): void {
    if (this.length + text.length > MAX_MARKUP) throw tooLarge(this.budget);
    if (text === "") return;
    this.length += text.length;
    this.parts.push(text);
  }

  /**
   * Adds an expression's value as text, the way JSX shows it: an array's items
   * one after another, nothing for null, undefined or false, strings, numbers
   * and booleans as text, each escaped with `escape`. An object has no text
   * form in a drawing (React refuses it too), so it is an `ExprError` rather
   * than a JSON dump of whatever it holds. `separator` goes between the items
   * of an array (a space in an attribute value, as for a class list). It keeps
   * the arrays it is in the middle of in a list of its own and doesn't call
   * itself, so arrays inside each other can't fill the call stack.
   *
   * An array is measured before its first item is shown, and a long text is
   * charged before it is escaped. Both can come from a loop around the drawing,
   * where thousands of drawings show the same value, and a drawing that is then
   * refused would otherwise have paid for nothing.
   *
   * @param v - The value. Functions show nothing.
   * @param escape - What makes a text safe where it goes.
   * @param separator - What goes between an array's items, at every depth.
   * @throws {ExprError} With `bad-type` for an object, `too-large` past
   *   `MAX_MARKUP`, or `too-much-work` when the budget runs out.
   */
  value(v: unknown, escape: (s: string) => string, separator = ""): void {
    /** The arrays begun, each with the place of its next item. */
    const open: { items: unknown[]; place: number }[] = [];

    /**
     * Adds one value that is no array, or begins an array.
     *
     * Null, undefined, false and a function show nothing, but count as a step
     * like any other value, since a long list of them takes time as well.
     *
     * @param item - The value.
     */
    const show = (item: unknown) => {
      spend(this.budget);
      if (Array.isArray(item)) {
        // Measuring it refuses an array that holds itself. Its size is not
        // charged, so the walk is.
        logicalSize(item, this.budget, false);
        // isArray gives any[]; its items may be anything.
        open.push({ items: item as unknown[], place: 0 });
      } else if (item === null || item === undefined || item === false) return;
      else if (typeof item === "string") {
        chargeScan(this.budget, item.length);
        this.add(escape(item));
      } else if (
        typeof item === "number" ||
        typeof item === "boolean" ||
        typeof item === "bigint"
      )
        this.add(String(item));
      else if (typeof item === "object")
        throw new ExprError("An object cannot be shown as text", "bad-type");
    };

    show(v);
    for (let array = open.at(-1); array; array = open.at(-1)) {
      if (array.place >= array.items.length) {
        open.pop();
        continue;
      }
      if (array.place > 0 && separator) this.add(separator);
      show(array.items[array.place++]);
    }
  }

  /**
   * Everything written so far.
   *
   * @returns The whole markup, in the order it was added.
   */
  toString(): string {
    return this.parts.join("");
  }
}

/**
 * A `style` object's value as CSS, as in React: a nonzero number gets `px`
 * unless the property is unitless, and an array's items are joined with commas.
 * The result is empty for a value that means "not set": null, undefined, true,
 * false or a function.
 *
 * @param prop - The property's name in CSS.
 * @param v - Its value from the `style` object.
 * @param budget - The drawing's budget.
 * @returns The value, not yet escaped for the attribute; empty when the
 *   property is to be left out.
 * @throws {ExprError} As `Writer.value` does.
 */
function cssValue(prop: string, v: unknown, budget: Budget): string {
  if (
    typeof v === "number" &&
    v !== 0 &&
    !UNITLESS.has(prop.replace(BROWSER_PREFIX, "")) &&
    !isCustomProperty(prop)
  )
    return `${String(v)}px`;
  const out = new Writer(budget);
  out.value(v === true ? null : v, (s) => s, ",");
  return out.toString();
}

/**
 * A `style` object as the text of its attribute, without the properties that
 * are not set.
 *
 * The object's own list of properties is charged before it is made, and the
 * text has the limit of the whole markup while it grows. The same object can be
 * the style of thousands of drawings, and one long text the value of each of
 * its properties.
 *
 * @param style - The object.
 * @param budget - The drawing's budget.
 * @returns The text, not yet escaped for the attribute.
 * @throws {ExprError} With `too-large` past `MAX_MARKUP`, and as `cssValue`
 *   does.
 */
function cssText(style: Scope, budget: Budget): string {
  chargePlaces(budget, Object.keys(style).length);
  const css: string[] = [];
  let length = 0;
  for (const [name, value] of Object.entries(style)) {
    // Its name is read letter by letter, also when the value is not set and
    // nothing is written.
    spend(budget, name.length);
    const property = cssName(name);
    const text = cssValue(property, value, budget);
    if (text === "") continue;
    const part = `${property}:${text}`;
    length += part.length;
    if (length > MAX_MARKUP) throw tooLarge(budget);
    css.push(part);
  }
  return css.join(";");
}

/**
 * What goes between the items of an array that is an attribute's value: a comma
 * in a list of fonts, whose names can hold spaces, and a space in any other
 * list, such as one of classes or points.
 *
 * @param attribute - The attribute's name, as the markup has it.
 * @returns The separator.
 */
const listSeparator = (attribute: string) =>
  attribute === "fontFamily" || attribute === "font-family" ? "," : " ";

/**
 * The items an `#each` repeats its body for.
 *
 * A list, a text, a set and an iterator count as one, and so does an object
 * with a number as its `length`; `Array(5)` has one. The copy means that the
 * loop goes through what the list held when it started.
 *
 * @param list - The value of its list.
 * @param budget - The drawing's budget, charged for each item before the list
 *   is copied: loops inside each other keep one copy each.
 * @returns The items in an array of their own; none for null or undefined.
 * @throws {ExprError} With `bad-template` when it is no list.
 */
export function listItems(list: unknown, budget: Budget): unknown[] {
  if (list === null || list === undefined) return [];
  const isListLike =
    Array.isArray(list) ||
    typeof list === "string" ||
    list instanceof DrawingSet ||
    list instanceof ListIterator ||
    (typeof list === "object" &&
      // The type is asked here, so nothing is claimed about it.
      typeof (list as { length?: unknown }).length === "number");
  if (!isListLike) throw new ExprError("{#each} needs a list", "bad-template");
  return boundedFrom(budget)(list);
}

/**
 * The scope of a block with the names its definitions give.
 *
 * Setting up a definition is charged like copying a name, whether it gives a
 * name or not: a line that can't be read gives none, and a loop could hold
 * thousands of those.
 *
 * @param definitions - The definitions in the block, in order. When two give
 *   the same name, the last one counts.
 * @param scope - The names around it.
 * @param budget - The drawing's budget, charged for the names copied and the
 *   definitions.
 * @returns A new scope, or the same one when nothing is defined.
 */
export function defineIn(
  definitions: WrittenDefinition[],
  scope: Scope,
  budget: Budget,
): Scope {
  if (definitions.length === 0) return scope;
  chargeNames(budget, Object.keys(scope).length + setUpCount(definitions));
  // As in `render`.
  const inner: Scope = Object.assign(Object.create(null) as Scope, scope);
  for (const written of definitions) {
    const definition = new LazyDefinition(written, inner, budget);
    for (const name of written.names) inner[name] = definition;
  }
  return inner;
}

/**
 * What setting up some definitions counts for, in names.
 *
 * @param definitions - The definitions.
 * @returns One for each and one for each name it gives.
 */
const setUpCount = (definitions: WrittenDefinition[]): number =>
  definitions.reduce((sum, { names }) => sum + 1 + names.length, 0);

/**
 * A scope without the names that definitions inside it give again: those are
 * looked up last, and would be hidden by the names from further out.
 *
 * @param names - The names the definitions give.
 * @param scope - The names from further out.
 * @param budget - The drawing's budget, charged for a copy.
 * @returns A new scope, or the same one when no name is in both.
 */
export function withoutNames(
  names: string[],
  scope: Scope,
  budget: Budget,
): Scope {
  const hidden = new Set(names.filter((name) => name in scope));
  if (hidden.size === 0) return scope;
  chargeNames(budget, Object.keys(scope).length);
  // As in `render`.
  const left: Scope = Object.assign(Object.create(null) as Scope, scope);
  for (const name of hidden) Reflect.deleteProperty(left, name);
  return left;
}

/**
 * The definitions among some nodes, without those in blocks inside.
 *
 * @param nodes - The nodes.
 * @returns The definitions, in order.
 */
const definitionsIn = (nodes: TemplateNode[]): WrittenDefinition[] =>
  nodes.flatMap((node) => (node.type === "define" ? [node.written] : []));

/**
 * Runs the body of a block: its definitions are set up, and then its nodes run.
 *
 * Its nodes are charged each time, all at once. Text and definitions cost no
 * step when they are passed, and a loop could go past any number of them.
 *
 * @param nodes - What the block holds.
 * @param scope - The names around it.
 * @param budget - The drawing's budget.
 * @param out - Where the markup goes.
 * @throws {ExprError} As `render` does.
 */
function runBody(
  nodes: TemplateNode[],
  scope: Scope,
  budget: Budget,
  out: Writer,
): void {
  chargePlaces(budget, nodes.length);
  render(nodes, defineIn(definitionsIn(nodes), scope, budget), budget, out);
}

/**
 * The tree run into plain markup, written to `out`. An expression in text is
 * escaped; inside a quoted attribute value it is escaped for the quotes too; as
 * an unquoted attribute value it is quoted and escaped, and a `style` object
 * becomes CSS without the properties that are not set. An attribute whose value
 * is null, undefined, false or a function is left out. A definition gives its
 * names to everything beside it and inside that, wherever it stands. An `#each`
 * renders its body once per item of an array, a set, a string or anything
 * with a `length` (Svelte's `{#each {length: 5} as _, i}`), with the item and
 * its index added to a fresh scope; null or undefined render nothing, as in
 * Svelte. An `#if` renders its first branch whose condition holds. Every
 * expression and loop round spends from `budget`.
 *
 * @param nodes - The nodes to run, in order.
 * @param scope - The names of the blocks around them.
 * @param budget - The drawing's budget.
 * @param out - Where the markup goes.
 * @throws {ExprError} With `bad-template` when an `#each` is given no list, and
 *   as `evalInDrawing` and `Writer` do.
 */
function render(
  nodes: TemplateNode[],
  scope: Scope,
  budget: Budget,
  out: Writer,
): void {
  for (const n of nodes) {
    if (n.type === "define") continue;
    if (n.type === "text") out.add(n.s);
    else if (n.type === "expr") {
      const v = evalInDrawing(n.src, scope, budget);
      if (!n.attribute) {
        out.value(v, n.quote ? ESCAPES[n.quote] : escText);
        continue;
      }
      if (
        v === null ||
        v === undefined ||
        v === false ||
        typeof v === "function"
      )
        continue;
      out.add(`${n.attribute.text}"`);
      if (
        n.attribute.name === "style" &&
        typeof v === "object" &&
        !Array.isArray(v)
      )
        // Null was left out above, so an object that is no array is read by
        // name.
        out.add(escAttr(cssText(v as Scope, budget)));
      else out.value(v, escAttr, listSeparator(n.attribute.name));
      out.add('"');
    } else if (n.type === "each") {
      const list = evalInDrawing(n.src, scope, budget);
      if (list === null || list === undefined) continue;
      const items = listItems(list, budget);
      // Counting the names takes time, too, which only a round pays for.
      if (items.length === 0) continue;
      // Each round copies the names around it, and its own, into its scope.
      const count = Object.keys(scope).length + n.names.length + 1;
      for (const [i, item] of items.entries()) {
        spend(budget);
        chargeNames(budget, count);
        // No names but its own, as for a function's scope in expr.ts; create
        // gives any.
        const inner: Scope = Object.assign(Object.create(null) as Scope, scope);
        // Every part of the body sees the item, and none may change it for the
        // next.
        share(item);
        bindItem(n.item, item, inner, budget);
        for (const name of n.names) share(inner[name]);
        if (n.index) inner[n.index] = i;
        runBody(n.body, inner, budget, out);
      }
    } else {
      const branch = n.branches.find(
        (b) => b.src === null || evalInDrawing(b.src, scope, budget),
      );
      if (branch) runBody(branch.body, scope, budget, out);
    }
  }
}

/**
 * Runs the template blocks and `{expressions}`; what is left holds literal
 * values only. An attribute whose value is empty is left out with the space
 * before it, so `<rect fill={null} x="1"/>` becomes `<rect x="1"/>`.
 *
 * @param markup - The drawing's template.
 * @param budget - How much work it may do, which running it uses up; a fresh
 *   `drawingBudget()` when left out.
 * @param scope - Names the drawing can use that it doesn't define itself, with
 *   their values, as for `evalExpr`. They are copied and never changed.
 * @returns The markup.
 * @throws {ExprError} When the template is broken, an expression in it is
 *   refused, or it is too large or needs too much work. The code says which.
 * @throws {TypeError} When the scope holds a value a drawing can't use.
 */
export const expandTemplate = (
  markup: string,
  budget: Budget = drawingBudget(),
  scope: Scope = {},
): string => {
  const names = callerScope(scope);
  return refusing(() => runTemplate(readTemplate(markup), budget, names));
};

/**
 * Reads a template, for `runTemplate`.
 *
 * @param markup - The drawing's template.
 * @returns Its tree.
 * @throws {ExprError} When the template is broken or too large.
 */
export const readTemplate = (markup: string): TemplateNode[] =>
  buildTree(tokenizeTemplate(markup));

/**
 * Runs a template that has been read.
 *
 * The definitions around the drawing see each other and not the drawing's own,
 * which are written inside it (`LazyDefinition`).
 *
 * @param nodes - Its tree.
 * @param budget - The drawing's budget.
 * @param scope - The names it can see. Unlike `expandTemplate`, this trusts
 *   them.
 * @param outside - Finds the definitions around the drawing. Its own come
 *   first.
 * @returns The markup.
 * @throws {ExprError} As `expandTemplate` does.
 */
export function runTemplate(
  nodes: TemplateNode[],
  budget: Budget,
  scope: Scope,
  outside: Resolver = () => undefined,
): string {
  // These are looked up and not put into the scope, which each function call
  // copies: an answer can have a hundred of them.
  const own = new Map<string, LazyDefinition>();

  /**
   * Finds a definition: the drawing's own first, then one from around it.
   *
   * @param name - The name.
   * @returns The definition, or undefined when neither has the name.
   */
  const visible: Resolver = (name) => own.get(name) ?? outside(name);

  // An answer can run the same drawing thousands of times, so its nodes and
  // definitions are charged as those of a block are.
  chargePlaces(budget, nodes.length);
  const definitions = definitionsIn(nodes);
  chargeNames(budget, setUpCount(definitions));
  const seen = withoutNames(
    definitions.flatMap(({ names }) => names),
    scope,
    budget,
  );
  for (const written of definitions) {
    const definition = new LazyDefinition(written, seen, budget, visible);
    for (const name of written.names) own.set(name, definition);
  }
  useDefinitions(budget, visible);
  const out = new Writer(budget);
  render(nodes, seen, budget, out);
  return out.toString();
}

/**
 * Runs a template that has been read and makes the markup an SVG of its own.
 *
 * Finishing reads the whole markup once more, and what it leaves out, such as
 * attributes no reader accepts, is in no result that could be charged. So the
 * markup costs its length before it is finished.
 *
 * @param nodes - The template's tree.
 * @param budget - The drawing's budget.
 * @param scope - The names it can see, as for `runTemplate`.
 * @param options - The color and font of the page.
 * @param outside - Finds the definitions around the drawing.
 * @returns The SVG.
 * @throws {ExprError} As `runTemplate` and `toValidSvg` do.
 */
export function drawTemplate(
  nodes: TemplateNode[],
  budget: Budget,
  scope: Scope,
  options: SvgOptions,
  outside?: Resolver,
): string {
  const markup = runTemplate(nodes, budget, scope, outside);
  spend(budget, markup.length);
  return toValidSvg(markup, options);
}

/**
 * SVG attributes that really are camelCase; any other camelCase name is JSX for
 * a kebab-case one.
 */
const SVG_CAMEL = new Set([
  "viewBox",
  "preserveAspectRatio",
  "gradientUnits",
  "gradientTransform",
  "patternUnits",
  "patternContentUnits",
  "patternTransform",
  "markerWidth",
  "markerHeight",
  "markerUnits",
  "refX",
  "refY",
  "clipPathUnits",
  "maskUnits",
  "maskContentUnits",
  "spreadMethod",
  "startOffset",
  "textLength",
  "lengthAdjust",
  "pathLength",
  "stdDeviation",
  "baseFrequency",
  "numOctaves",
  "kernelMatrix",
  "kernelUnitLength",
  "tableValues",
  "filterUnits",
  "primitiveUnits",
  "attributeName",
  "attributeType",
  "calcMode",
  "keyTimes",
  "keySplines",
  "keyPoints",
  "repeatCount",
  "repeatDur",
  "diffuseConstant",
  "specularConstant",
  "specularExponent",
  "surfaceScale",
  "targetX",
  "targetY",
  "xChannelSelector",
  "yChannelSelector",
  "limitingConeAngle",
  "pointsAtX",
  "pointsAtY",
  "pointsAtZ",
  "edgeMode",
  "stitchTiles",
  "requiredExtensions",
  "systemLanguage",
  // In SVG 1.1 and SVG Tiny 1.2; SVG 2 dropped most of these.
  "baseProfile",
  "contentScriptType",
  "contentStyleType",
  "externalResourcesRequired",
  "filterRes",
  "glyphRef",
  "preserveAlpha",
  "requiredFeatures",
  "requiredFonts",
  "requiredFormats",
  "viewTarget",
  "zoomAndPan",
]);

/**
 * JSX names whose SVG name is not just the kebab-case form. A Map, since a
 * plain object also has names of its own, such as `constructor`.
 */
const RENAMED = new Map([
  ["className", "class"],
  ["htmlFor", "for"],
  ["onDoubleClick", "ondblclick"],
  ["panose1", "panose-1"],
  ["xlinkActuate", "xlink:actuate"],
  ["xlinkArcrole", "xlink:arcrole"],
  ["xlinkHref", "href"],
  ["xlinkRole", "xlink:role"],
  ["xlinkShow", "xlink:show"],
  ["xlinkTitle", "xlink:title"],
  ["xlinkType", "xlink:type"],
  ["xmlBase", "xml:base"],
  ["xmlLang", "xml:lang"],
  ["xmlSpace", "xml:space"],
  ["xmlnsXlink", "xmlns:xlink"],
]);

/**
 * JSX names that HTML writes as one lowercase word, with no dash. SVG's
 * elements share the first few; the others are for HTML in a `<foreignObject>`.
 */
const ONE_WORD = new Set([
  "autoFocus",
  "crossOrigin",
  "fetchPriority",
  "hrefLang",
  "referrerPolicy",
  "tabIndex",
  "accessKey",
  "autoComplete",
  "autoPlay",
  "cellPadding",
  "cellSpacing",
  "colSpan",
  "contentEditable",
  "dateTime",
  "inputMode",
  "maxLength",
  "minLength",
  "noValidate",
  "playsInline",
  "readOnly",
  "rowSpan",
  "spellCheck",
  "srcDoc",
  "srcSet",
  "useMap",
]);

/**
 * An event's name in JSX, such as `onClick`, or as HTML and SVG write it, in
 * lowercase. The shortest of those are `oncut` and `onend`; `one` is none.
 * Svelte writes a colon, `on:click`.
 */
const EVENT_NAME = /^on(?:[A-Z]|[a-z]{3,}$|:)/;

/** A lowercase letter followed by a capital: the sign of a camelCase name. */
const CAMEL_CASE = /[a-z][A-Z]/;

/**
 * The SVG name for an attribute the markup wrote in JSX: renamed, left as it
 * is, or made one lowercase word or kebab-case. A name with a prefix, such as
 * an editor's `inkscape:connectorCurvature`, is another format's and always
 * left as it is.
 *
 * @param name - The name as the markup has it.
 * @returns The name to write.
 */
function svgAttributeName(name: string): string {
  // First of all, as a prefix may look like an event: `onFoo:keepMe`.
  if (name.includes(":")) return name;
  const renamed = RENAMED.get(name);
  if (renamed !== undefined) return renamed;
  if (ONE_WORD.has(name) || EVENT_NAME.test(name)) return name.toLowerCase();
  return SVG_CAMEL.has(name) || !CAMEL_CASE.test(name) ? name : kebab(name);
}

/**
 * An opening or self-closing tag at one position: its name, then everything up
 * to its `>`. A quoted value is taken whole, so a `>` inside one (a title like
 * "a > b") does not end the tag. Closing tags (`</g>`) do not match, as they
 * have no attributes.
 */
const TAG = new RegExp(
  `<([${NAME_START_CLASS}][${NAME_CLASS}:]*)(?![${NAME_CLASS}:])` +
    `((?:[^<>"']|"[^"]*"|'[^']*')*)>`,
  "uy",
);

/** A closing tag at one position: its name, and the space after it. */
const CLOSING_TAG = new RegExp(
  `</([${NAME_START_CLASS}][${NAME_CLASS}:]*)(\\s*)>`,
  "uy",
);

/**
 * What JavaScript, and so JSX, takes for space in a tag and XML does not, such
 * as the no-break space that some keyboards and web pages put in by accident.
 */
const SPACE_XML_LACKS = /[^\S\t\n\r ]/g;

/**
 * The space in a tag as XML allows it.
 *
 * @param space - Space from between the parts of a tag, perhaps with an `=` or
 *   a `/`. Never a value, where such a character is part of what it says.
 * @returns It with an ordinary space for each character XML doesn't take for
 *   one.
 */
const xmlSpace = (space: string) => space.replace(SPACE_XML_LACKS, " ");

/**
 * One attribute at one position: the space before it, its name, and its value
 * when it has one, in either quotes or none. Taking the value too means a word
 * inside it that looks like an attribute (`aria-label="use strokeWidth=2"`) is
 * never mistaken for one.
 */
const ATTRIBUTE =
  /(\s*)([^\s=/"'<>]+)(?:(\s*=\s*)(?:"([^"]*)"|'([^']*)'|([^\s=/"'<>]+)))?/y;

/**
 * A name XML allows for an attribute, with the prefix before its `:` when it
 * has one.
 */
const XML_NAME = new RegExp(
  `^(?:([${NAME_START_CLASS}][${NAME_CLASS}]*):)?` +
    `[${NAME_START_CLASS}][${NAME_CLASS}]*$`,
  "u",
);

/** Where markup says what a prefix stands for, as in `xmlns:inkscape="…"`. */
const PREFIX_DECLARATION = new RegExp(`\\sxmlns:([${NAME_CLASS}]+)\\s*=`, "gu");

/**
 * The prefixes that need no declaration in the markup: XML's own, and the one
 * `toValidSvg` adds.
 */
const KNOWN_PREFIXES = ["xml", "xmlns", "xlink"];

/** What can't start an attribute, with the space before it. */
const STRAY_MARK = /\s*[\s\S]/y;

/** One attribute, in the parts it is written from. */
interface Attribute {
  /** The space before it, kept so that a drawing keeps its layout. */
  space: string;
  /** Its SVG name. */
  name: string;
  /** The `=` with any space around it. */
  equals: string;
  /** Its value with the quotes around it, ready to write. */
  quoted: string;
}

/**
 * A form feed or vertical tab. XML allows neither, but both are space, so they
 * stay until a tag's parts are known: taken out before, two attributes would
 * run together.
 */
const OLD_LINE_BREAK = /[\f\v]/g;

/** Any other character that XML allows nowhere, not even as a `&#…;`. */
const FORBIDDEN_IN_XML =
  // eslint-disable-next-line no-control-regex -- control characters are the point
  /[\0-\x08\x0e-\x1f\ufffe\uffff]/g;

/**
 * Half of a character that takes two code units, such as one half of an emoji.
 */
const HALF_CHARACTER = /\p{Surrogate}/gu;

/** Shown in place of half a character, as a browser does. */
const REPLACEMENT_CHARACTER = "\ufffd";

/**
 * Text without the characters XML forbids, but for form feeds and vertical
 * tabs, and with half characters replaced.
 *
 * @param text - Any text.
 * @returns A text that can be written as UTF-8, and that XML accepts once its
 *   `OLD_LINE_BREAK`s are gone too.
 */
const nearlyXmlCharacters = (text: string) =>
  text
    .replace(FORBIDDEN_IN_XML, "")
    .replace(HALF_CHARACTER, REPLACEMENT_CHARACTER);

/**
 * An `&`, with the rest of the `&#176;`, `&#xb0;` or `&deg;` it starts, if it
 * does.
 */
const AMPERSAND = new RegExp(
  `&(?:#(\\d+);|#x([0-9a-fA-F]+);|([${NAME_START_CLASS}][${NAME_CLASS}:]*);)?`,
  "gu",
);

/** The names every XML reader knows, which stay as they are. */
const XML_NAMES = new Set(["amp", "lt", "gt", "quot", "apos"]);

/** The name of a root, which may have a prefix, as in `<svg:svg>`. */
const ROOT_NAME = /^(?:.*:)?svg$/;

/**
 * A `width` or `height` in percent, which only meant something in the page
 * around the drawing.
 */
const PERCENT = /^\s*[\d.]*%\s*$/;

/**
 * Whether XML allows the character with this code.
 *
 * @param code - The number of a `&#…;`, of any size.
 * @returns False past the last code point, for half a character, and for a
 *   control character other than tab, line feed and carriage return.
 */
function isAllowedInXml(code: number): boolean {
  if (code > 0x10ffff) return false;
  const character = String.fromCodePoint(code);
  return (
    nearlyXmlCharacters(character).replace(OLD_LINE_BREAK, "") === character
  );
}

/**
 * Text or an attribute value with every `&` made right for XML. HTML's named
 * characters, which JSX allows, become the character itself. An `&` that starts
 * nothing XML knows is escaped, and a number XML forbids is left out, as is an
 * `OLD_LINE_BREAK`.
 *
 * @param text - The text, as the markup has it.
 * @param declared - The names the drawing's own document type declares.
 * @returns The text. `<` is left to the caller, as it means something else in a
 *   value than in text.
 */
const withXmlEntities = (text: string, declared: ReadonlySet<string>) =>
  text
    .replace(OLD_LINE_BREAK, "")
    .replace(
      AMPERSAND,
      (
        whole: string,
        decimal: string | undefined,
        hexadecimal: string | undefined,
        name: string | undefined,
      ) => {
        if (decimal !== undefined || hexadecimal !== undefined) {
          const code = Number(decimal ?? `0x${hexadecimal ?? ""}`);
          return isAllowedInXml(code) ? whole : "";
        }
        if (name !== undefined && (XML_NAMES.has(name) || declared.has(name)))
          return whole;
        return NAMED_CHARACTERS.get(name ?? "") ?? `&amp;${whole.slice(1)}`;
      },
    );

/**
 * A tag's attributes with SVG names and values XML accepts, by their SVG name.
 * One without a value means true, as in JSX. When two have the same name, which
 * XML forbids, the last wins, also as in JSX; but the old `xlinkHref` never
 * replaces an `href`, as SVG 2 says. One whose name XML cannot read is left
 * out: a single `5="a"`, `@click` or prefix that nothing declares would keep
 * every reader from opening the whole file, and none of them means anything in
 * SVG.
 *
 * @param source - What the tag has between its name and its end.
 * @param declared - The names the drawing's own document type declares.
 * @param prefixes - The prefixes an attribute may have.
 * @returns The attributes, in the order their names first came.
 */
function readAttributes(
  source: string,
  declared: ReadonlySet<string>,
  prefixes: ReadonlySet<string>,
): Map<string, Attribute> {
  const attributes = new Map<string, Attribute>();
  // An `xlinkHref` is stored as `href` too, so what is stored can't tell them
  // apart.
  let hasModernHref = false;
  let at = 0;
  while (at < source.length) {
    ATTRIBUTE.lastIndex = at;
    const match = ATTRIBUTE.exec(source);
    if (!match) {
      // A stray mark, such as a quote with no name: it can't be kept in XML.
      // The space before it goes too, or it would be read again for each of its
      // characters.
      STRAY_MARK.lastIndex = at;
      STRAY_MARK.exec(source);
      at = STRAY_MARK.lastIndex;
      continue;
    }
    at = ATTRIBUTE.lastIndex;
    const [, space = "", writtenAs = "", equals = "=", double, single, bare] =
      match;
    const name = svgAttributeName(writtenAs);
    const [isName, prefix = "xml"] = XML_NAME.exec(name) ?? [];
    if (isName === undefined || !prefixes.has(prefix)) continue;

    const quote = single === undefined ? '"' : "'";
    // A `<` inside a quoted value is fine in JSX and HTML but not in XML.
    const value = withXmlEntities(
      double ?? single ?? bare ?? "true",
      declared,
    ).replace(/</g, "&lt;");

    if (hasModernHref && writtenAs === "xlinkHref") continue;
    hasModernHref ||= writtenAs === "href";
    const earlier = attributes.get(name);
    attributes.set(name, {
      // One written right after another's value needs the space XML asks for.
      space: earlier?.space ?? (xmlSpace(space) || " "),
      name,
      equals: xmlSpace(equals),
      quoted: quote + value + quote,
    });
  }
  return attributes;
}

/**
 * Attributes as a tag's text.
 *
 * @param attributes - The attributes, by their SVG name.
 * @returns Their text, starting with the space before the first one; empty for
 *   none.
 */
const writeAttributes = (attributes: ReadonlyMap<string, Attribute>) =>
  Array.from(
    attributes.values(),
    ({ space, name, equals, quoted }) => space + name + equals + quoted,
  ).join("");

/**
 * A comment as XML allows it: no two dashes together in it, and none at its
 * end. HTML and JSX don't mind them, so a heading such as `<!-- ---- axes ----
 * -->` is common.
 *
 * @param comment - The whole comment, with its `<!--` and `-->`.
 * @returns The comment, unchanged when XML allows it already.
 */
const xmlComment = (comment: string) =>
  `<!--${comment.slice("<!--".length, -"-->".length).replace(/-(?=-|$)/g, "- ")}-->`;

/**
 * How a drawing that stands on its own should look in place of the chat page.
 */
export interface SvgOptions {
  /** What `currentColor` was on the page: the colour of its text. */
  ink?: string | undefined;

  /** The page's font, which a drawing on its own would not have. */
  font?: string | undefined;
}

/** What a whole drawing can be given. */
export interface DrawingOptions extends SvgOptions {
  /**
   * Names the drawing uses that it doesn't define itself, with their values.
   * They may be simple values, arrays and plain objects. They are copied, so
   * the drawing can't change them.
   */
  scope?: Scope | undefined;

  /**
   * How many steps of work each drawing may take before it is refused with
   * `too-much-work`: a whole number from 1 up, 85,000,000 when left out. All
   * drawings of one answer together may take twice as many. Lower it where a
   * drawing must be done soon, and raise it for one that needs more.
   */
  maxSteps?: number | undefined;
}

/**
 * Dark grey for `currentColor`: readable on the white background the PNG gets.
 */
export const DEFAULT_INK = "#1f2937";

/**
 * A system sans-serif stack, close to the chat page's font; without it SVG text
 * falls back to Times.
 */
export const DEFAULT_FONT =
  "system-ui, -apple-system, Segoe UI, Roboto, Helvetica, Arial, sans-serif";

/**
 * Makes markup an SVG file of its own, one that every XML reader accepts:
 *
 * - JSX attribute names become SVG ones, and each tag has a name only once. An
 *   attribute whose name XML cannot read is left out.
 * - HTML's named characters, such as `&deg;`, become the character itself. Any
 *   other `&`, a `<` that starts no tag, and a `]]>` in text are escaped.
 * - Characters XML forbids are left out. Space in a tag that XML doesn't take
 *   for space, such as a no-break space, becomes an ordinary one.
 * - The root, the first `<svg>`, gets a namespace (and the xlink one when an
 *   attribute uses it), a color and a font, and loses a size in percent. The
 *   color and font are set only when the drawing did not set its own, so
 *   nothing it chose is changed.
 *
 * CDATA, processing instructions and a document type are kept as they are, and
 * a comment too, but for a space between two dashes. Space before an XML
 * declaration is taken away. Tags that don't match each other, or whose names
 * have a prefix nothing declares, are not repaired. Throws `ExprError` for more
 * than `MAX_MARKUP` characters; the result can be a few times longer than the
 * markup, since an `&` alone becomes five characters.
 *
 * @param svg - The markup, with no expressions or blocks left in it.
 * @param options - What to use for the color and font of the page.
 * @returns The SVG. It is not sanitized: a script or a link in it stays.
 * @throws {ExprError} With `too-large` past `MAX_MARKUP`.
 */
export function toValidSvg(
  svg: string,
  { ink = DEFAULT_INK, font = DEFAULT_FONT }: SvgOptions = {},
): string {
  if (svg.length > MAX_MARKUP)
    throw new ExprError("The drawing is too large", "too-large");
  // XML allows nothing before its declaration, not even an empty line.
  const source = nearlyXmlCharacters(svg).replace(/^\s+(?=<\?xml\s)/, "");
  const afterRaw = rawSections(source);
  const out: string[] = [];
  const declared = new Set<string>();
  const prefixes = new Set(KNOWN_PREFIXES);
  for (const [, prefix = ""] of source.matchAll(PREFIX_DECLARATION))
    prefixes.add(prefix);
  let root:
    | {
        at: number;
        name: string;
        attributes: Map<string, Attribute>;
        end: string;
      }
    | undefined;
  let usesXlink = false;

  let i = 0;
  while (i < source.length) {
    if (source[i] !== "<") {
      const next = source.indexOf("<", i);
      const end = next < 0 ? source.length : next;
      const text = withXmlEntities(source.slice(i, end), declared);
      out.push(text.replace(/]]>/g, "]]&gt;"));
      i = end;
      continue;
    }

    const rawEnd = afterRaw(i);
    if (rawEnd > i) {
      const raw = source.slice(i, rawEnd).replace(OLD_LINE_BREAK, "");
      if (raw.startsWith("<!DOCTYPE"))
        for (const name of readDoctype(raw, 0).entities) declared.add(name);
      out.push(raw.startsWith("<!--") ? xmlComment(raw) : raw);
      i = rawEnd;
      continue;
    }

    TAG.lastIndex = i;
    const tag = TAG.exec(source);
    if (!tag) {
      CLOSING_TAG.lastIndex = i;
      const closing = CLOSING_TAG.exec(source);
      if (closing) {
        const [, name = "", space = ""] = closing;
        out.push(`</${name}${xmlSpace(space)}>`);
        i = CLOSING_TAG.lastIndex;
        continue;
      }

      // A tag that never ends is kept as it is. Any other `<` is text.
      out.push(STARTS_TAG.test(source.charAt(i + 1)) ? "<" : "&lt;");
      i++;
      continue;
    }
    i = TAG.lastIndex;
    const [, name = "", inside = ""] = tag;
    // The space and `/` at the end stay after whatever is added. They are not
    // found with a pattern, which would try every space of a long run in turn.
    const written = inside.replace(/\/$/, "").trimEnd();
    const trailing = xmlSpace(inside.slice(written.length));
    const attributes = readAttributes(written, declared, prefixes);
    for (const attribute of attributes.keys())
      usesXlink ||= attribute.startsWith("xlink:");

    // The root is finished at the end, once every tag has been seen.
    if (ROOT_NAME.test(name))
      root ??= { at: out.length, name, attributes, end: trailing };
    out.push(`<${name}${writeAttributes(attributes)}${trailing}>`);
  }

  if (root) {
    const { at, name, attributes, end } = root;
    for (const size of ["width", "height"])
      if (PERCENT.test(attributes.get(size)?.quoted.slice(1, -1) ?? ""))
        attributes.delete(size);

    /**
     * Gives the root an attribute that the drawing did not set itself.
     *
     * @param attribute - Its name.
     * @param value - Its value, not yet escaped.
     */
    const complete = (attribute: string, value: string) => {
      if (!attributes.has(attribute))
        attributes.set(attribute, {
          space: " ",
          name: attribute,
          equals: "=",
          quoted: `"${escAttr(value)}"`,
        });
    };
    complete("xmlns", "http://www.w3.org/2000/svg");
    if (usesXlink) complete("xmlns:xlink", "http://www.w3.org/1999/xlink");
    complete("color", ink);
    complete("font-family", font);
    out[at] = `<${name}${writeAttributes(attributes)}${end}>`;
  }
  return out.join("");
}

/**
 * A GenUI drawing as plain SVG: the template run, then the names and the root
 * fixed. Throws `ExprError` for markup it cannot evaluate, which callers take
 * as a sign to keep the drawing as it was.
 *
 * @param markup - The template, from its `<svg` to its `</svg>`. The
 *   `{@body const …}` lines it needs may stand before it.
 * @param options - What to use for the color and font of the page, and names
 *   the drawing can see; the defaults and none when left out.
 * @returns The SVG. It is not sanitized: a script or a link in it stays.
 * @throws {ExprError} When the drawing is broken, uses something that is not
 *   supported, or needs too much work.
 * @throws {TypeError} When the scope holds a value a drawing can't use.
 */
export function genuiSvgToSvg(
  markup: string,
  { scope, maxSteps, ...options }: DrawingOptions = {},
): string {
  const budget = drawingBudget(maxSteps);
  const names = callerScope(scope ?? {});
  return refusing(() =>
    drawTemplate(readTemplate(markup), budget, names, options),
  );
}
