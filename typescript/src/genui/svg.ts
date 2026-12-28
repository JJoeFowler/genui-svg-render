/**
 * The `<svg>` drawings ChatGPT writes inside its generative-UI markup, made
 * into plain SVG. The markup is JSX with Svelte-style blocks:
 *
 *   {#each [64,160,256] as x, i} … {/each}
 *   {#if i===0} … {:else if i===1} … {:else} … {/if}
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
  boundedFrom,
  chargeNames,
  drawingBudget,
  ExprError,
  evalExpr,
  LINE_BREAK,
  matchBrace,
  skipComment,
  spend,
  type Budget,
} from "./expr.js";
import { NAMED_CHARACTERS } from "./entities.js";
import { rawSections } from "./raw-sections.js";

/** The names an expression can see: the variables of the `#each` blocks around it. */
type Scope = Record<string, unknown>;

/**
 * The start of an attribute whose value is an expression: its name, and its
 * text up to that value, such as ` cx=`. It is kept apart from the text before
 * it, since an attribute whose value comes out empty is not written at all.
 */
interface OpenAttribute {
  name: string;
  text: string;
}

/**
 * One piece of the markup: plain text, an `{expression}` (with the attribute
 * it is the value of, when it is one), or one of the block tags
 * `{#each …}`, `{#if …}`, `{:else if …}`, `{:else}`, `{/each}`, `{/if}`.
 */
type TemplateToken =
  | { t: "text"; s: string }
  | { t: "expr"; src: string; attribute: OpenAttribute | null; quoted: boolean }
  | { t: "each"; src: string; item: string; index: string | null }
  | { t: "if"; src: string }
  | { t: "elseif"; src: string }
  | { t: "else" }
  | { t: "endeach" }
  | { t: "endif" };

/**
 * The markup as a tree: text, an expression, an `#each` with the body it
 * repeats, or an `#if` with its branches in order (the `:else` branch has a
 * null condition).
 */
type TemplateNode =
  | { type: "text"; s: string }
  | {
      type: "expr";
      src: string;
      attribute: OpenAttribute | null;
      quoted: boolean;
    }
  | {
      type: "each";
      src: string;
      item: string;
      index: string | null;
      body: TemplateNode[];
    }
  | { type: "if"; branches: { src: string | null; body: TemplateNode[] }[] };

/** A block tag's inside: `#each`, `#if`, `:else` or `/each`, and whatever follows the word. */
const BLOCK_TAG = /^([#:/])(\w+)\s*([\s\S]*)$/;

/** The `if …` after `:else`, which makes it an `{:else if …}`; `if(…)` needs no space. */
const ELSE_IF = /^if\b\s*([\s\S]+)$/;

/** An `#each` head: the list, then the last `as` with any space around it, then the names. */
const EACH_HEAD = /^([\s\S]*)\sas\s([\s\S]*)$/;

/**
 * The attribute at the end of the text before an expression, as in ` cx=`
 * before `{x}`, with one space before it when there is one. A match may only
 * start where a name does: tried from every letter of a long word, the search
 * takes the square of the word's length.
 */
const ATTRIBUTE_BEFORE = /\s?(?<![\w:-])([\w:-]+)=\s*$/;

/** A drawing's markup past this many characters is refused rather than built. */
const MAX_MARKUP = 2_000_000;

/** `{#each}` and `{#if}` blocks nested deeper than this are refused; real drawings nest two or three. */
const MAX_BLOCKS = 64;

/**
 * Where the markup read so far has left off: inside a tag or not, and inside
 * a quoted attribute value (the quote character) or not. A `>` inside a
 * quoted value (`aria-label="a > b"`) does not end the tag.
 */
interface TagState {
  inTag: boolean;
  quote: '"' | "'" | null;
}

/** Moves `state` past one character of plain markup text. */
function stepTag(state: TagState, ch: string): void {
  if (state.quote) {
    if (ch === state.quote) state.quote = null;
  } else if (state.inTag && (ch === '"' || ch === "'")) state.quote = ch;
  else if (ch === "<") state.inTag = true;
  else if (ch === ">") state.inTag = false;
}

/**
 * An `#each` head's names without the key in parentheses at the end,
 * `(item.id)`, which only matters for re-rendering. The key starts at the first
 * `(` of the last line. Found by looking once from each end, not with a
 * pattern, which tries every `(` in turn and takes the square of the length.
 */
function withoutKey(names: string): string {
  const trimmed = names.trimEnd();
  if (!trimmed.endsWith(")")) return names;
  let lineStart = trimmed.length;
  while (lineStart > 0 && !LINE_BREAK.test(trimmed[lineStart - 1] ?? ""))
    lineStart--;
  const open = trimmed.indexOf("(", lineStart);
  return open < 0 ? names : names.slice(0, open);
}

/**
 * The parts of an `#each` head, `EXPR as item, index`: the list's expression,
 * the item's name and the index's name (null when there is none). The last
 * `as` is the separator, since the expression itself could contain one in a
 * string.
 */
function eachHead(head: string): {
  src: string;
  item: string;
  index: string | null;
} {
  const [, src, names] = EACH_HEAD.exec(head) ?? [];
  if (src === undefined || names === undefined)
    throw new ExprError(`Bad #each: ${head}`, "bad-template");
  const [item, index] = withoutKey(names)
    .split(",")
    .map((s) => s.trim());
  if (!item) throw new ExprError(`Bad #each: ${head}`, "bad-template");
  return {
    src,
    item,
    // Nothing after the comma means no index, the same as no comma.
    index: index === undefined || index === "" ? null : index,
  };
}

/** Whether the inside of a `{…}` is only comments and space, which show nothing. */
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
 * The token for a block tag, such as `{#each …}` or `{/if}`. A word this does
 * not know, such as Svelte's `{#key}` or a mistyped `{:elseif}`, is an
 * `ExprError`: shown as text, it would leave its source in the middle of the
 * picture, and both branches of an `{#if}` beside each other.
 *
 * @param tag - The whole tag, for the message.
 * @param word - Its sigil and word, such as `#each`.
 * @param rest - What follows the word.
 */
function blockToken(tag: string, word: string, rest: string): TemplateToken {
  switch (word) {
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
  throw new ExprError(`Unknown block ${tag}`, "bad-template");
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
 * it is part of the text of the value).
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
    if (ch !== "{") {
      stepTag(state, ch);
      text += ch;
      i++;
      continue;
    }
    const end = matchBrace(src, i);
    const inner = src.slice(i + 1, end).trim();
    i = end + 1;

    // An attribute this is the value of takes its name from the text before.
    const quoted = state.inTag && state.quote !== null;
    const opened = state.inTag && !quoted ? ATTRIBUTE_BEFORE.exec(text) : null;

    // Between tags a comment shows nothing. As a value it is refused below, as an
    // empty expression: the attribute would be left without one.
    if (!opened && isOnlyComments(inner)) continue;
    const [, sigil, word, rest = ""] = BLOCK_TAG.exec(inner) ?? [];
    if (sigil !== undefined && word !== undefined) {
      if (text) out.push({ t: "text", s: text });
      text = "";
      out.push(blockToken(`{${inner}}`, sigil + word, rest));
      continue;
    }

    if (opened) text = text.slice(0, opened.index);
    if (text) out.push({ t: "text", s: text });
    text = "";
    out.push({
      t: "expr",
      src: inner,
      attribute: opened ? { name: opened[1] ?? "", text: opened[0] } : null,
      quoted,
    });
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
 */
function buildTree(tokens: TemplateToken[]): TemplateNode[] {
  let k = 0;
  let depth = 0;

  /** Nodes up to, not including, the first token whose kind is in `stops`. */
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
            quoted: tok.quoted,
          });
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

/** Text made safe inside an element: `&`, `<` and `>` as entities. */
const escText = (s: string) =>
  s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

/** Text made safe inside a double-quoted attribute value: as for an element, plus `"`. */
const escAttr = (s: string) => escText(s).replace(/"/g, "&quot;");

/** `strokeWidth` → `stroke-width`: a dash and the lowercase letter before each capital. */
const kebab = (s: string) => s.replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`);

/** CSS properties whose plain numbers have no unit, as React leaves them; others get `px`. */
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
]);

/**
 * The markup a drawing builds, written piece by piece. Each piece is checked
 * against `MAX_MARKUP` before it is added, so no single piece can take the
 * drawing past it, and every value a piece is made from spends a step of the
 * budget: an array shown many times costs each time it is walked.
 */
class Writer {
  private readonly parts: string[] = [];
  private length = 0;
  constructor(private readonly budget: Budget) {}

  /** Adds `text`, refusing the drawing when it would grow past `MAX_MARKUP`. */
  add(text: string): void {
    if (this.length + text.length > MAX_MARKUP)
      throw new ExprError("The drawing is too large", "too-large");
    this.length += text.length;
    this.parts.push(text);
  }

  /**
   * Adds an expression's value as text, the way JSX shows it: an array's items
   * one after another, nothing for null, undefined or false, strings, numbers
   * and booleans as text, each escaped with `escape`. An object has no text
   * form in a drawing (React refuses it too), so it is an `ExprError` rather
   * than a JSON dump of whatever it holds. `separator` goes between the items
   * of an array (a space in an attribute value, as for a class list).
   */
  value(v: unknown, escape: (s: string) => string, separator = ""): void {
    spend(this.budget);
    if (Array.isArray(v)) {
      v.forEach((item, i) => {
        if (i && separator) this.add(separator);
        this.value(item, escape, separator);
      });
    } else if (v === null || v === undefined || v === false) return;
    else if (typeof v === "string") this.add(escape(v));
    else if (
      typeof v === "number" ||
      typeof v === "boolean" ||
      typeof v === "bigint"
    )
      this.add(String(v));
    else if (typeof v === "object")
      throw new ExprError("An object cannot be shown as text", "bad-type");
  }

  /** Everything written so far. */
  toString(): string {
    return this.parts.join("");
  }
}

/** A `style` object's value as CSS: a nonzero number gets `px` unless the property is unitless, as in React. */
function cssValue(prop: string, v: unknown, budget: Budget): string {
  if (typeof v === "number" && v !== 0 && !UNITLESS.has(prop))
    return `${String(v)}px`;
  const out = new Writer(budget);
  out.value(v, (s) => s);
  return out.toString();
}

/**
 * The tree run into plain markup, written to `out`. An expression in text is
 * escaped; inside a quoted attribute value it is escaped for the quotes too;
 * as an unquoted attribute value it is quoted and escaped, a `style` object
 * becomes CSS, and an attribute with an empty value is left out. An `#each` renders its body once per item of an array,
 * a string or anything with a `length` (Svelte's `{#each {length: 5} as _, i}`),
 * with the item and its index added to a fresh scope; null or undefined
 * render nothing, as in Svelte. An `#if` renders its first branch whose
 * condition holds. Every expression and loop round spends from `budget`.
 */
function render(
  nodes: TemplateNode[],
  scope: Scope,
  budget: Budget,
  out: Writer,
): void {
  for (const n of nodes) {
    if (n.type === "text") out.add(n.s);
    else if (n.type === "expr") {
      const v = evalExpr(n.src, scope, budget);
      if (!n.attribute) {
        out.value(v, n.quoted ? escAttr : escText);
        continue;
      }
      if (v === null || v === undefined || v === false) continue;
      out.add(`${n.attribute.text}"`);
      if (
        n.attribute.name === "style" &&
        typeof v === "object" &&
        !Array.isArray(v)
      ) {
        const css = Object.entries(v as Scope).map(([k, val]) => {
          spend(budget);
          return `${kebab(k)}:${cssValue(kebab(k), val, budget)}`;
        });
        out.add(escAttr(css.join(";")));
      } else out.value(v, escAttr, " ");
      out.add('"');
    } else if (n.type === "each") {
      const list = evalExpr(n.src, scope, budget);
      if (list === null || list === undefined) continue;
      const listLike =
        typeof list === "string" ||
        Array.isArray(list) ||
        (typeof list === "object" &&
          typeof (list as { length?: unknown }).length === "number");
      if (!listLike)
        throw new ExprError("{#each} needs a list", "bad-template");
      const items: unknown[] = Array.isArray(list)
        ? (list as unknown[])
        : boundedFrom(budget)(list);
      // Each round copies the names around it, and its own two, into its scope.
      const names = Object.keys(scope).length + 2;
      for (const [i, item] of items.entries()) {
        spend(budget);
        chargeNames(budget, names);
        const inner: Scope = Object.assign(
          Object.create(null) as Scope,
          scope,
          { [n.item]: item },
        );
        if (n.index) inner[n.index] = i;
        render(n.body, inner, budget, out);
      }
    } else {
      const branch = n.branches.find(
        (b) => b.src === null || evalExpr(b.src, scope, budget),
      );
      if (branch) render(branch.body, scope, budget, out);
    }
  }
}

/**
 * Runs the template blocks and `{expressions}`; what is left holds literal
 * values only. An attribute whose value is empty is left out with the space
 * before it, so `<rect fill={null} x="1"/>` becomes `<rect x="1"/>`.
 */
export function expandTemplate(
  markup: string,
  budget: Budget = drawingBudget(),
): string {
  const out = new Writer(budget);
  render(buildTree(tokenizeTemplate(markup)), {}, budget, out);
  return out.toString();
}

/** SVG attributes that really are camelCase; any other camelCase name is JSX for a kebab-case one. */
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
 * JSX names whose SVG name is not just the kebab-case form. A Map, since a plain
 * object also has names of its own, such as `constructor`.
 */
const RENAMED = new Map([
  ["className", "class"],
  ["htmlFor", "for"],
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

/** A lowercase letter followed by a capital: the sign of a camelCase name. */
const CAMEL_CASE = /[a-z][A-Z]/;

/**
 * The SVG name for an attribute the markup wrote in JSX: renamed, left as it
 * is, or made kebab-case. A name with a prefix, such as an editor's
 * `inkscape:connectorCurvature`, is another format's and always left as it is.
 */
const svgAttributeName = (name: string) =>
  RENAMED.get(name) ??
  (SVG_CAMEL.has(name) || name.includes(":") || !CAMEL_CASE.test(name)
    ? name
    : kebab(name));

/**
 * An opening or self-closing tag at one position: its name, then everything up
 * to its `>`. A quoted value is taken whole, so a `>` inside one (a title like
 * "a > b") does not end the tag. Closing tags (`</g>`) do not match, as they
 * have no attributes.
 */
const TAG = /<([a-zA-Z][\w:-]*)(?![\w:-])((?:[^<>"']|"[^"]*"|'[^']*')*)>/y;

/**
 * One attribute at one position: the space before it, its name, and its value
 * when it has one, in either quotes or none. Taking the value too means a word
 * inside it that looks like an attribute (`aria-label="use strokeWidth=2"`) is
 * never mistaken for one.
 */
const ATTRIBUTE =
  /(\s*)([^\s=/"'<>]+)(?:(\s*=\s*)(?:"([^"]*)"|'([^']*)'|([^\s=/"'<>]+)))?/y;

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

/** A character that XML allows nowhere, not even as a `&#…;`. */
const FORBIDDEN_IN_XML =
  // eslint-disable-next-line no-control-regex -- control characters are the point
  /[\0-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]/g;

/** Half of a character that takes two code units, such as one half of an emoji. */
const HALF_CHARACTER = /\p{Surrogate}/gu;

/** Shown in place of half a character, as a browser does. */
const REPLACEMENT_CHARACTER = "\ufffd";

/** Text without the characters XML forbids, and with half characters replaced. */
const onlyXmlCharacters = (text: string) =>
  text
    .replace(FORBIDDEN_IN_XML, "")
    .replace(HALF_CHARACTER, REPLACEMENT_CHARACTER);

/** An `&`, with the rest of the `&#176;`, `&#xb0;` or `&deg;` it starts, if it does. */
const AMPERSAND = /&(?:#(\d+);|#x([0-9a-fA-F]+);|([A-Za-z_][\w.:-]*);)?/g;

/** The names every XML reader knows, which stay as they are. */
const XML_NAMES = new Set(["amp", "lt", "gt", "quot", "apos"]);

/** A name that a document type gives a meaning of its own. */
const ENTITY_DECLARATION = /<!ENTITY\s+([^\s%"']+)/g;

/** The name of a root, which may have a prefix, as in `<svg:svg>`. */
const ROOT_NAME = /^(?:.*:)?svg$/;

/** A `width` or `height` in percent, which only meant something in the page around the drawing. */
const PERCENT = /^\s*[\d.]*%\s*$/;

/** Whether XML allows the character with this code. */
function isAllowedInXml(code: number): boolean {
  if (code > 0x10ffff) return false;
  const character = String.fromCodePoint(code);
  return onlyXmlCharacters(character) === character;
}

/**
 * Text or an attribute value with every `&` made right for XML. HTML's named
 * characters, which JSX allows, become the character itself. An `&` that starts
 * nothing XML knows is escaped, and a number XML forbids is left out.
 *
 * @param text - The text, as the markup has it.
 * @param declared - The names the drawing's own document type declares.
 */
const withXmlEntities = (text: string, declared: ReadonlySet<string>) =>
  text.replace(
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
 * replaces an `href`, as SVG 2 says.
 *
 * @param source - What the tag has between its name and its end.
 * @param declared - The names the drawing's own document type declares.
 */
function readAttributes(
  source: string,
  declared: ReadonlySet<string>,
): Map<string, Attribute> {
  const attributes = new Map<string, Attribute>();
  let at = 0;
  while (at < source.length) {
    ATTRIBUTE.lastIndex = at;
    const match = ATTRIBUTE.exec(source);
    if (!match) {
      // A stray mark, such as a quote with no name: it can't be kept in XML. The
      // space before it goes too, or it would be read again for each of its characters.
      STRAY_MARK.lastIndex = at;
      STRAY_MARK.exec(source);
      at = STRAY_MARK.lastIndex;
      continue;
    }
    at = ATTRIBUTE.lastIndex;
    const [, space = "", writtenAs = "", equals = "=", double, single, bare] =
      match;
    const quote = single === undefined ? '"' : "'";
    // A `<` inside a quoted value is fine in JSX and HTML but not in XML.
    const value = withXmlEntities(
      double ?? single ?? bare ?? "true",
      declared,
    ).replace(/</g, "&lt;");

    const name = svgAttributeName(writtenAs);
    const earlier = attributes.get(name);
    if (earlier && writtenAs === "xlinkHref") continue;
    attributes.set(name, {
      // One written right after another's value needs the space XML asks for.
      space: earlier?.space ?? (space || " "),
      name,
      equals,
      quoted: quote + value + quote,
    });
  }
  return attributes;
}

/** Attributes as a tag's text. */
const writeAttributes = (attributes: ReadonlyMap<string, Attribute>) =>
  Array.from(
    attributes.values(),
    ({ space, name, equals, quoted }) => space + name + equals + quoted,
  ).join("");

/** How a drawing that stands on its own should look in place of the chat page. */
export interface SvgOptions {
  /** What `currentColor` was on the page: the colour of its text. */
  ink?: string | undefined;

  /** The page's font, which a drawing on its own would not have. */
  font?: string | undefined;
}

/** Dark grey for `currentColor`: readable on the white background the PNG gets. */
export const DEFAULT_INK = "#1f2937";

/** A system sans-serif stack, close to the chat page's font; without it SVG text falls back to Times. */
export const DEFAULT_FONT =
  "system-ui, -apple-system, Segoe UI, Roboto, Helvetica, Arial, sans-serif";

/**
 * Makes markup an SVG file of its own, one that every XML reader accepts:
 *
 * - JSX attribute names become SVG ones, and each tag has a name only once.
 * - HTML's named characters, such as `&deg;`, become the character itself. Any
 *   other `&`, and a `<` inside a value, is escaped.
 * - Characters XML forbids are left out.
 * - The root, the first `<svg>`, gets a namespace (and the xlink one when an
 *   attribute uses it), a color and a font, and loses a size in percent. The
 *   color and font are set only when the drawing did not set its own, so
 *   nothing it chose is changed.
 *
 * Comments, CDATA, processing instructions and a document type are kept as they
 * are. Tags that don't match each other are not repaired.
 */
export function toValidSvg(
  svg: string,
  { ink = DEFAULT_INK, font = DEFAULT_FONT }: SvgOptions = {},
): string {
  const source = onlyXmlCharacters(svg);
  const afterRaw = rawSections(source);
  const out: string[] = [];
  const declared = new Set<string>();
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
      out.push(withXmlEntities(source.slice(i, end), declared));
      i = end;
      continue;
    }

    const rawEnd = afterRaw(i);
    if (rawEnd > i) {
      const raw = source.slice(i, rawEnd);
      if (raw.startsWith("<!DOCTYPE"))
        for (const [, name = ""] of raw.matchAll(ENTITY_DECLARATION))
          declared.add(name);
      out.push(raw);
      i = rawEnd;
      continue;
    }

    TAG.lastIndex = i;
    const tag = TAG.exec(source);
    if (!tag) {
      // A closing tag, or a `<` that starts no tag: kept as it is.
      out.push("<");
      i++;
      continue;
    }
    i = TAG.lastIndex;
    const [, name = "", inside = ""] = tag;
    // The space and `/` at the end stay after whatever is added. They are not found
    // with a pattern, which would try every space of a long run in turn.
    const written = inside.replace(/\/$/, "").trimEnd();
    const trailing = inside.slice(written.length);
    const attributes = readAttributes(written, declared);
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

    /** Gives the root an attribute that the drawing did not set itself. */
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
 */
export function genuiSvgToSvg(markup: string, options?: SvgOptions): string {
  return toValidSvg(expandTemplate(markup), options);
}
