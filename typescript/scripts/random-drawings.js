/**
 * Writes random expressions and drawings with what this library makes of them,
 * for `python/scripts/compare_with_typescript.py` to compare with Python:
 *
 *   npm run build && node scripts/random-drawings.js <seed> <count>
 *
 * The first line holds the names every expression can see. Each other line is
 * one input: its source, its budget, its result or refusal code, and the budget
 * left over. The same seed gives the same inputs. About a quarter are damaged
 * on purpose, since a broken drawing must be refused for the same reason too.
 */
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import {
  evalExpr,
  ExprError,
  expandTemplate,
  toValidSvg,
} from "../dist/index.js";

/**
 * What a drawing gets as `Math`: the library's own object, not the engine's.
 */
const DRAWING_MATH = evalExpr("Math");

/** The folder of real drawings, a few of which are damaged and compared too. */
const DRAWINGS = join(import.meta.dirname, "..", "..", "cases", "drawings");

/** What the names in the expressions stand for, as JavaScript source. */
const NAMES = {
  x: "3.5",
  i: "2",
  neg: "-7",
  zero: "0",
  big: "1e21",
  nan: "NaN",
  yes: "true",
  nul: "null",
  und: "undefined",
  s: "'héllo, wörld'",
  e: "'a😀b'",
  t: "'12'",
  em: "''",
  long: "Array.from({length: 200}, () => 'ab').join('')",
  arr: "[5, 1, 4, 2]",
  strs: "['b', 'a', 'c', '10']",
  nest: "[[1, 2], [3, [4, [5]]], 'z']",
  o: "{a: 1, b: 'two', c: [1, 2], 2: 'n', 1: 'm'}",
  objs: "[{id: 1, w: 2.5}, {id: 2, w: 0.1}]",
};

// The words that expressions are made of. Each list has the ordinary ones and
// those where the two languages could most easily differ, such as -0, NaN and
// halves of an emoji. An item is picked with equal chance, so one written twice
// comes twice as often.

/** Values written out. No item may hold a space, which separates them. */
const LITERALS =
  `0 1 2 3 10 0.5 1.5 .25 1e3 1e21 1e-7 0x1F 255 0.1 true false null undefined
  NaN Infinity [] {} 'a' "b,c" '' '12' '0x10' '\\u03c0' '\\x41\\n' '\\b\\v' 'a-b-c'
  '\\u{1F600}' 'length' '1'`.split(/\s+/);

/** The binary operators, with `+` twice: it adds numbers and joins texts. */
const OPERATORS = "+ + - * / % ** == != === !== < > <= >= && || ??".split(" ");

/** The functions of `Math` that take one number. */
const MATH =
  `sin cos tan abs floor ceil round sqrt sign trunc log exp cbrt atan asin acos
  sinh tanh log2 log10 fround clz32`.split(/\s+/);

/**
 * The array methods that take a function, but for `reduce`, which takes more.
 */
const CALLBACK_METHODS = "every filter find findIndex flatMap map some".split(
  " ",
);

/** The other array methods. */
const ARRAY_METHODS =
  "at concat flat includes indexOf join lastIndexOf slice toString".split(" ");

/** The methods of a text. */
const STRING_METHODS =
  `at charAt charCodeAt endsWith includes indexOf lastIndexOf slice split
  startsWith substring toLowerCase toString toUpperCase trim trimEnd
  trimStart`.split(/\s+/);

/** The methods of a number. */
const NUMBER_METHODS = "toFixed toPrecision toString".split(" ");

/** Properties that are blocked, unsupported, missing or not callable. */
const OTHER_PROPERTIES =
  `push sort constructor __proto__ call repeat hasOwnProperty foo length name
  valueOf PI max raw toFixed map prototype keys toLocaleString`.split(/\s+/);

/** The functions an expression can name, to be called or handed to a method. */
const BUILT_INS =
  `Math.max Math.min Math.hypot Number String Boolean parseInt parseFloat isNaN
  isFinite Math.abs Array.isArray Array.of Object.keys Object.values
  Object.entries Number.isInteger String.fromCharCode String.fromCodePoint
  JSON.stringify Array.from Math.pow Math.imul Math.atan2`.split(/\s+/);

/**
 * Keys for an object: ordinary, sorted specially, and ones JavaScript would
 * call.
 */
const OBJECT_KEYS =
  "a b 'k-1' 3 1 toString valueOf length toJSON constructor".split(" ");

/**
 * Expressions with a mistake, or with a comment where one is easily misread.
 */
const BROKEN = [
  "nope",
  "(",
  "a b",
  '"abc',
  "{a:}",
  "[1,,2]",
  "1 +",
  "@",
  "'\\u12'",
  "x?.5:1",
  "1 /* c",
  "1 // c",
  "/* it's */ x",
  "'a\\\nb'",
];

/** Attribute names in the spellings of JSX, SVG, HTML and an editor. */
const ATTRIBUTES =
  `cx strokeWidth className viewBox d style fill aria-label inkscape:labelText
  xlinkHref href xlinkTitle xmlSpace width color font-family xmlns stdDeviation
  htmlFor xlink:href`.split(/\s+/);

/** Attribute values with characters that XML and HTML treat differently. */
const QUOTED_VALUES = [
  "1",
  "a > b",
  "100%",
  "x<y",
  "a&b",
  "a&amp;b",
  "",
  "&deg;&foo;",
  "&#0;&#xe9;",
  "\u0001a",
  "<!--",
];

/** Text between tags: the same kinds of characters, and what is not markup. */
const TEXTS = [
  "hi ",
  "a & b",
  " > ",
  "\n",
  "&lt;",
  "&#38;",
  "é😀",
  '"',
  "'",
  "&nbsp;&e;",
  "&#xD800;",
  "\u0007",
  "😀"[0],
  "<!-- it's {x} & -->",
  "<![CDATA[{ & <a b>]]>",
  "<!DOCTYPE svg [<!ENTITY e 'x'>]>",
  "<!--",
  "<?a {?>",
];

/** Comments and blocks with something odd or missing about them. */
const ODD_BLOCKS =
  "{/* c } */}|{// c\n}|{/* a */ x /* b */}|{#key x}|{:elseif x}|{#if x}1{:else if(i)}2{/if}|{#if x}1{:else if}2{/if}|{:else}|{/if}|{|}|{/each}|<!-- {i} -->|{ }".split(
    "|",
  );

/** What damaging a source puts in it. */
const DAMAGE = "()[]{}<>.,?:+-*/%=!&|`$\"'\\#ux0189eE \n\u00a0π";

/** A budget, in steps and in size, that no input here needs. */
const ENOUGH = 200_000;

/** The largest of the small budgets, which many inputs run out of. */
const SCARCE = 600;

// Both from the command line. One left out becomes NaN, which is refused below.
const [seed, count] = process.argv.slice(2).map(Number);
if (!Number.isSafeInteger(seed) || !Number.isSafeInteger(count))
  throw new Error("Usage: node scripts/random-drawings.js <seed> <count>");

/** The state of the random numbers, 64 bits that must not all be zero. */
let state = BigInt.asUintN(64, BigInt(seed) * 0x9e3779b97f4a7c15n) || 1n;

/**
 * The next random number from 0 up to 1, by the xorshift method.
 *
 * @returns The number. The same seed gives the same ones in the same order.
 */
const random = () => {
  state = BigInt.asUintN(64, state ^ (state << 13n));
  state ^= state >> 7n;
  state = BigInt.asUintN(64, state ^ (state << 17n));
  return Number(state >> 11n) / 2 ** 53;
};

/**
 * A random whole number below `limit`.
 *
 * @param limit - A whole number from 1 up.
 * @returns A number from 0 to `limit - 1`.
 */
const below = (limit) => Math.floor(random() * limit);
/**
 * A random item of a list or text.
 *
 * @param items - The list or text, which must not be empty.
 * @returns One item, or one UTF-16 unit of a text.
 */
const pick = (items) => items[below(items.length)];
/**
 * Up to `most` pieces, each made by `make`.
 *
 * @param most - The largest number of pieces.
 * @param make - Makes one piece.
 * @returns The pieces, possibly none.
 */
const some = (most, make) => Array.from({ length: below(most + 1) }, make);

/**
 * The arguments of a call or items of an array, some of them spread.
 *
 * @param depth - How many levels of expressions may still open.
 * @param names - The parameters the items can see.
 * @param most - The largest number of items.
 * @returns The source of the items, with commas between them.
 */
const list = (depth, names, most = 3) =>
  some(
    most,
    () => (random() < 0.08 ? "..." : "") + expression(depth - 1, names),
  ).join(", ");

/**
 * A function: a built-in one, or an arrow function that can see `names`.
 *
 * @param depth - How many levels of expressions may still open.
 * @param names - The parameters around it.
 * @param most - The largest number of parameters it takes.
 * @returns Its source.
 */
const callback = (depth, names, most = 2) => {
  if (random() < 0.25) return pick(BUILT_INS);
  const parameters = ["v", "k"].slice(0, 1 + below(most));
  const body = expression(depth - 1, [...names, ...parameters]);
  return `(${parameters.join(", ")}) => (${body})`;
};

/**
 * A method call on a value that has the method, or sometimes does not.
 *
 * @param depth - How many levels of expressions may still open.
 * @param names - The parameters the call can see.
 * @returns Its source.
 */
const methodCall = (depth, names) => {
  /**
   * Any expression one level down.
   *
   * @returns Its source.
   */
  const inner = () => expression(depth - 1, names);
  const array = pick([
    "arr",
    "strs",
    "nest",
    "objs",
    `[${list(depth, names)}]`,
  ]);
  const text = pick(["s", "e", "t", "em", "long", `String(${inner()})`]);
  return pick([
    () => `${array}.${pick(CALLBACK_METHODS)}(${callback(depth, names)})`,
    () => `${array}.reduce(${callback(depth, names)}, ${inner()})`,
    () => `${array}.${pick(ARRAY_METHODS)}(${list(depth, names)})`,
    () => `${text}.${pick(STRING_METHODS)}(${list(depth, names)})`,
    () => `(${inner()}).${pick(NUMBER_METHODS)}(${below(40)})`,
    () => `(${inner()})?.${pick(OTHER_PROPERTIES)}(${list(depth, names)})`,
  ])();
};

/**
 * An expression up to `depth` levels deep that can also see `names`.
 *
 * @param depth - How many levels may still open; 0 gives a literal or a name.
 * @param names - The parameters it can see, besides `NAMES`.
 * @returns Its source.
 */
function expression(depth, names = []) {
  if (depth <= 0 || random() < 0.12)
    return pick([...LITERALS, ...Object.keys(NAMES), ...names, ...names]);

  /**
   * Any expression one level down.
   *
   * @returns Its source.
   */
  const inner = () => expression(depth - 1, names);

  /**
   * Two of them with an operator between, and no parentheses around it.
   *
   * @returns Its source.
   */
  const binary = () => `${inner()} ${pick(OPERATORS)} ${inner()}`;

  /**
   * One property of an object literal.
   *
   * @returns Its source.
   */
  const property = () => `${pick(OBJECT_KEYS)}: ${inner()}`;
  return pick([
    binary,
    binary,
    () => `(${binary()})`,
    () => `(${binary()})`,
    () => `(${inner()} ? ${inner()} : ${inner()})`,
    () => `${pick(["-", "+", "!", "typeof "])}${inner()}`,
    () => `typeof ${pick(["nope", "Array", "x", "Math"])}`,
    () => `[${list(depth, names)}]`,
    () => `({${some(3, property).join(", ")}})`,
    () => `\`${pick(["", "x\\n", "$"])}\${${inner()}}y\``,
    () => methodCall(depth, names),
    () => methodCall(depth, names),
    () => methodCall(depth, names),
    () => `Math.${pick(MATH)}(${inner()})`,
    () => `${pick(BUILT_INS)}(${list(depth, names)})`,
    () => `(${inner()})${pick([".", "?."])}${pick(OTHER_PROPERTIES)}`,
    () => `(${inner()})${pick(["", "?."])}[${inner()}]`,
    () => `(${callback(depth, names, 1)})(${inner()})`,
    () => `Array.from({length: ${below(5)}}, ${callback(depth, names)})`,
    () =>
      `JSON.stringify(${inner()}, ${pick(["null", callback(depth, names), "['a', 1]"])}, ${pick(["0", "2", "'--'", "99"])})`,
    () => (random() < 0.3 ? pick(BROKEN) : inner()),
  ])();
}

/**
 * Some attributes, as JSX or Svelte writes them.
 *
 * @param names - The loop variables they can see.
 * @returns Their source, each with the space before it.
 */
const attributes = (names) =>
  some(3, () => {
    const value = pick([
      () => `{${expression(2, names)}}`,
      () => `"${pick(QUOTED_VALUES)}"`,
      () => `"a {${expression(1, names)}} b"`,
      () => `'${pick(["2", '"', "q {i}"])}'`,
      () => `{{strokeWidth: ${expression(1, names)}, fontSize: 2}}`,
      () => pick(["{/* c */}", "bare", "&deg;"]),
    ])();
    // One without a value, a stray mark, or no space before the next one.
    if (random() < 0.05) return pick([" hidden", ' "', " =", ' x="1"y="2"']);
    return `${pick([" ", "\n"])}${pick(ATTRIBUTES)}${pick(["=", "= "])}${value}`;
  }).join("");

/**
 * Markup with blocks and tags up to `depth` levels deep.
 *
 * @param depth - How many levels may still open; 0 gives text or one value.
 * @param names - The loop variables it can see.
 * @returns Its source.
 */
function markup(depth, names = []) {
  /**
   * Markup one level down.
   *
   * @param more - Loop variables it can see besides `names`.
   * @returns Its source.
   */
  const inner = (more = []) =>
    some(3, () => markup(depth - 1, [...names, ...more])).join("");

  /**
   * An expression whose value stands in the text.
   *
   * @returns Its source, in braces.
   */
  const shown = () => `{${expression(2, names)}}`;
  if (depth <= 0) return pick([() => pick(TEXTS), shown])();
  return pick([
    () => pick(TEXTS),
    shown,
    shown,
    () => `<rect${attributes(names)}/>`,
    () => `<g${attributes(names)}>${inner()}</g>`,
    () =>
      `{#each ${pick(["arr", "{length: 3}", "e", "[' as ']", expression(2, names)])} as v, k${pick(["", " (v.id)"])}}${inner(["v", "k"])}{/each}`,
    () =>
      `{#if ${expression(2, names)}}${inner()}{:else if ${expression(1, names)}}${inner()}{:else}${inner()}{/if}`,
    () => (random() < 0.3 ? pick(ODD_BLOCKS) : inner()),
  ])();
}

/**
 * A whole drawing, inside loops that give its expressions their names.
 *
 * @returns Its source.
 */
const drawing = () =>
  Object.entries(NAMES).reduce(
    (body, [name, value]) => `{#each [${value}] as ${name}}${body}{/each}`,
    `<svg${attributes([])}>${markup(3)}${markup(3)}</svg>`,
  );

/**
 * The same source with a few characters added, lost or replaced.
 *
 * @param source - An expression or a drawing.
 * @returns The changed source, which may still be in order.
 */
const damaged = (source) => {
  let result = source;
  for (let round = below(3); round >= 0; round -= 1) {
    const at = below(result.length + 1);
    const added = pick(["", pick(DAMAGE), pick(DAMAGE)]);
    result = result.slice(0, at) + added + result.slice(at + below(4));
  }
  return result;
};

/**
 * A value as JSON, with a tag for what JSON cannot hold and keys in order.
 *
 * @param value - What an expression gave.
 * @returns Something `JSON.stringify` writes without losing any of it.
 */
function encode(value) {
  if (value === undefined) return { $undefined: true };
  if (typeof value === "function") return { $function: true };
  if (value === DRAWING_MATH) return { $math: true };
  if (typeof value === "number" && !Number.isFinite(value))
    return { $number: String(value) };
  if (Object.is(value, -0)) return { $number: "-0" };
  if (Array.isArray(value)) return value.map(encode);
  if (typeof value !== "object" || value === null) return value;
  return {
    $object: Object.entries(value).map(([key, item]) => [key, encode(item)]),
  };
}

/**
 * Runs one input and prints it with what came out. An input that fills
 * JavaScript's call stack is left out: how much fits differs by engine.
 *
 * @param kind - What the input is, `expression` or `template`.
 * @param source - The input.
 * @param run - Runs it with a budget and gives its result.
 * @throws Error for anything that is neither a refusal nor a full call stack:
 *   that is a bug to look at.
 */
function record(kind, source, run) {
  const limit = random() < 0.1 ? below(SCARCE) : ENOUGH;
  const budget = { steps: limit, size: limit, depth: 0 };
  let outcome;
  try {
    outcome = { result: encode(run(source, budget)) };
  } catch (error) {
    if (/call stack/.test(error.message)) return;
    if (!(error instanceof ExprError)) throw error;
    outcome = { refuses: error.code };
  }
  const left = [budget.steps, budget.size];
  process.stdout.write(
    `${JSON.stringify({ kind, source, limit, ...outcome, left })}\n`,
  );
}

/** The value of each of `NAMES`, made by the library itself. */
const scope = Object.fromEntries(
  Object.entries(NAMES).map(([name, value]) => [name, evalExpr(value)]),
);
process.stdout.write(`${JSON.stringify(encode(scope))}\n`);

/** Real drawings, the ones short enough to run many times. */
const realDrawings = readdirSync(DRAWINGS)
  .filter((name) => name.endsWith(".genui"))
  .map((name) => readFileSync(join(DRAWINGS, name), "utf8"))
  .filter((source) => source.length < 9000);

for (let index = 0; index < count; index += 1) {
  const source = expression(2 + below(4));
  record(
    "expression",
    random() < 0.25 ? damaged(source) : source,
    (text, budget) => evalExpr(text, scope, budget),
  );
  // A drawing takes far longer than an expression, so there are fewer.
  if (index % 5 === 0) {
    const template = random() < 0.3 ? damaged(pick(realDrawings)) : drawing();
    record("template", template, (text, budget) =>
      toValidSvg(expandTemplate(text, budget)),
    );
  }
}
