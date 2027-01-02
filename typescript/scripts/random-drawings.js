/**
 * Writes random expressions and drawings with what this library makes of them,
 * for `python/scripts/compare_with_typescript.py` to compare with Python:
 *
 *   npm run build && node scripts/random-drawings.js <seed> <count>
 *
 * The first line holds the names every expression can see. Each other line is
 * one input: its source, its budget, its result or refusal code, and the budget
 * left over. A whole answer has a limit on steps in place of the budget, and
 * nothing left over. The same seed gives the same inputs. About a quarter are
 * damaged on purpose, since a broken drawing must be refused for the same reason
 * too.
 */
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import {
  drawingsInAnswer,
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
const OPERATORS = "+ + - * / % ** == != === !== < > <= >= && || ?? & | ^".split(
  " ",
);

/** The functions of `Math` that take one number. */
const MATH =
  `sin cos tan abs floor ceil round sqrt sign trunc log exp cbrt atan asin acos
  sinh tanh log2 log10 fround clz32`.split(/\s+/);

/**
 * The array methods that take a function, but for `reduce`, which takes more.
 */
const CALLBACK_METHODS =
  "every filter find findIndex flatMap forEach map some sort toSorted".split(
    " ",
  );

/** The other array methods. */
const ARRAY_METHODS =
  `at concat entries fill flat includes indexOf join keys lastIndexOf pop push
  reverse shift slice sort toReversed toSorted toString values`.split(/\s+/);

/** The methods of a text. */
const STRING_METHODS =
  `at charAt charCodeAt endsWith includes indexOf lastIndexOf padEnd padStart
  repeat replace replaceAll slice split startsWith substring toLowerCase toString toUpperCase trim trimEnd
  trimStart`.split(/\s+/);

/** The methods of a number. */
const NUMBER_METHODS = "toExponential toFixed toPrecision toString".split(" ");

/** Properties that are blocked, unsupported, missing or not callable. */
const OTHER_PROPERTIES =
  `push splice constructor __proto__ call matchAll hasOwnProperty foo length name
  valueOf PI max raw toFixed map prototype keys toLocaleString add has size`.split(
    /\s+/,
  );

/** The functions an expression can name, to be called or handed to a method. */
const BUILT_INS =
  `Math.max Math.min Math.hypot Number String Boolean parseInt parseFloat isNaN
  isFinite Math.abs Array.isArray Array.of Object.keys Object.values
  Object.entries Number.isInteger String.fromCharCode String.fromCodePoint
  JSON.stringify Array.from Math.pow Math.imul Math.atan2 Array
  Object.fromEntries DIL.useState DIL.useMemo`.split(/\s+/);

/**
 * Keys for an object: ordinary, sorted specially, and ones JavaScript would
 * call.
 */
const OBJECT_KEYS =
  "a b 'k-1' 3 1 toString valueOf length toJSON constructor".split(" ");

/** Lengths and counts at and past the end of what can be counted or made. */
const ENDLESS = "Infinity -Infinity NaN 1e300 2**53 2**53-1 2**32 1e7".split(
  " ",
);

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

/** The operators that change a variable or an item. */
const ASSIGNMENTS = "= = = += -= *= /= %= **=".split(" ");

/** Patterns for the parameter `v` or the item of a loop, and `k` beside it. */
const PATTERNS = [
  "[v, k]",
  "{a: v, b: k}",
  "[v, ...k]",
  "{id: v, w: k = 3}",
  "[, v = 1]",
  "{length: v}",
  "[[v], k]",
];

/** Attribute names in the spellings of JSX, SVG, HTML and an editor. */
const ATTRIBUTES =
  `cx onClick strokeWidth className viewBox d style fill aria-label inkscape:labelText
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
  "<>",
  "</>",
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
  if (random() < 0.1)
    return `(${pick(PATTERNS)}) => (${expression(depth - 1, [...names, "v", "k"])})`;
  if (random() < 0.1)
    return `(v${pick(["", " = 2"])}, ...k) => { ${statements(depth - 1, [...names, "v", "k"])} }`;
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
 * A function that fills the places of `Array(n)`, all of them or a part, and
 * uses the array under two names before, between and after.
 *
 * @param depth - How many levels of expressions may still open.
 * @param names - The parameters it can see.
 * @returns Its source, as a call of a function with statements.
 */
const filledPlaces = (depth, names) => {
  /**
   * One thing to do with the array.
   *
   * @returns Its source.
   */
  const use = () =>
    pick([
      () => `places.fill(${expression(depth - 1, names)})`,
      () => `same.fill(${below(9)}, ${below(7) - 3}, ${below(7) - 3})`,
      () => `places.fill(${below(9)}, ${pick(["0", "1", "-1", "NaN", "x"])})`,
      () => `same.fill(same.length)`,
      () => `places.fill([])`,
      () => `seen.push(...places)`,
      () => `seen.push([places.length, Array.isArray(same), places === same])`,
      () => `for (const v of places) { seen.push(v); same.fill(1) }`,
      () => `seen.push(...places.${pick(["keys", "entries", "values"])}())`,
      () => `places${pick(["[0] = 1", "[1]++", ".length = 1", ".push(1)"])}`,
      () => `seen.push(same.${pick(ARRAY_METHODS)}(${list(depth, names, 2)}))`,
      () =>
        `seen.push([places, 1].${pick(["flat()", "join()", "concat(same)"])})`,
      () =>
        `seen.push(JSON.stringify(${pick(["places", "{a: 1}, same", "[same], (k, v) => v"])}))`,
      () => `seen.push(Array.from(same, (v, k) => v ?? k))`,
    ])();
  return `(() => { const places = Array(${below(5)}), same = places, seen = []; ${some(5, use).join("; ")}; return ${pick(["[seen, places]", "seen", "places", "same.length"])} })()`;
};

/**
 * A function that builds objects with numbers among their keys, in any order,
 * which may hold each other or themselves, and has them measured.
 *
 * @returns Its source, as a call of a function with statements.
 */
const linkedObjects = () => {
  /**
   * One property put on one of two objects.
   *
   * @returns Its source.
   */
  const link = () =>
    `${pick("op")}[${pick(["'a'", "'b'", "0", "1", "2", "10", "'x1'"])}] = ${pick(["o", "p", "[p]", "[[1], [2, 3]]", "{2: [1], a: [2]}", "1", "'text'"])}`;
  const links = Array.from({ length: 1 + below(5) }, link).join("; ");
  return `(() => { const o = {}, p = {}; ${links}; return ${pick(["[o]", "[o, p].length", "`${[[1], 2]}`.length + [p].length", "JSON.stringify(o)", "Object.values(o)", "[...Object.entries(p)]"])} })()`;
};

/**
 * A request for a length that can't be had, or only just.
 *
 * @returns Its source.
 */
const endlessRequest = () => {
  const length = pick(ENDLESS);
  return pick([
    `'ab'.${pick(["padEnd", "padStart"])}(${length}${pick(["", ", 'xy'", ", ''"])})`,
    `${pick(["'ab'", "''"])}.repeat(${length})`,
    `Array.from({length: ${length}})`,
    `Array(${length})`,
    `Array(3).fill(1, 0, ${length})`,
    `arr.slice(${length})`,
  ]);
};

/**
 * A whole power whose result is near the smallest or the largest number, where
 * a double has fewer digits or none left.
 *
 * @returns Its source.
 */
const extremePower = () => {
  const exponent = (2 + below(70)) * pick([1, -1]);
  const edge = pick([-1074, -1060, -1022, 1023]) + 4 * random() - 2;
  return `${String(2 ** Math.max(-1000, Math.min(1000, edge / exponent)))} ** ${String(exponent)}`;
};

/**
 * What an assignment or `++` can change: a variable, an item or a property.
 *
 * @param depth - How many levels of expressions may still open.
 * @param names - The names it can see.
 * @returns Its source.
 */
const place = (depth, names) =>
  pick([
    () => pick(["a", "b", "c", "n", "x", "v"]),
    () => `list[${pick(["0", "list.length", expression(depth - 1, names)])}]`,
    () => `made.${pick(["a", "b", "__proto__", "toString", "z"])}`,
    () => `made[${expression(depth - 1, names)}]`,
    () => `${pick(["arr", "o", "nest[1]", "Math"])}[${below(3)}]`,
  ])();

/**
 * One statement of a function's body.
 *
 * @param depth - How many levels may still open.
 * @param names - The names it can see.
 * @returns Its source.
 */
function statement(depth, names) {
  /**
   * An expression one level down.
   *
   * @returns Its source.
   */
  const inner = () => expression(depth - 1, names);

  /**
   * A block of statements one level down.
   *
   * @returns Its source, in braces.
   */
  const block = () =>
    `{ ${some(2, () => statement(depth - 1, names)).join("; ")} }`;

  /**
   * An assignment, such as `a += 1`.
   *
   * @returns Its source.
   */
  const change = () => `${place(depth, names)} ${pick(ASSIGNMENTS)} ${inner()}`;

  /**
   * A `++` or `--`, before or after what it changes.
   *
   * @returns Its source.
   */
  const step = () =>
    pick([
      `${place(depth, names)}${pick(["++", "--"])}`,
      `${pick(["++", "--"])}${place(depth, names)}`,
    ]);

  if (depth <= 0) return pick([change, step])();
  return pick([
    change,
    change,
    step,
    () => `list.${pick(["push", "pop", "sort", "reverse"])}(${inner()})`,
    () => `set.add(${inner()})`,
    () => `delete made.${pick(["a", "b", "z"])}`,
    () => `if (${inner()}) ${block()} else ${block()}`,
    () => `if (${inner()}) ${pick([change, step])()}`,
    () =>
      `for (let q = 0; q < ${below(5)}; q++) { ${pick(["", "if (q == 1) continue;", "if (q > 2) break;"])} list.push(() => q); ${block()} }`,
    () => `for (const ${pick(["v", ...PATTERNS])} of ${inner()}) ${block()}`,
    () =>
      `while (n${pick(["--", "++"])} ${pick(["> 0", "< 5"])}) { ${pick(["", "break;"])} ${block()} }`,
    () => `{ let a = ${inner()}; ${change()} }`,
    () => `return ${inner()}`,
    () => `const ${pick(PATTERNS)} = ${inner()}; ${change()}`,
  ])();
}

/**
 * The body of a function that has a few variables, changes them and returns
 * what became of them.
 *
 * @param depth - How many levels may still open.
 * @param names - The names around it.
 * @returns Its source, without the braces.
 */
function statements(depth, names) {
  const inside = [...names, "a", "b", "c", "n", "list", "made", "set"];
  const body = some(4, () => statement(depth, inside)).join(
    pick(["; ", "; ", "\n"]),
  );
  return `let a = ${expression(depth - 1, names)}, b, n = 3; const c = 1, list = [2, 1], made = {a: 1, b: [0]}, set = new Set(list); ${body}; return [a, b, c, n, list.map(q => typeof q === "function" ? q() : q), made, [...set]]`;
}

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
    () => `(() => { ${statements(depth - 1, names)} })()`,
    () => `(() => { ${statements(depth - 1, names)} })()`,
    () =>
      pick([
        () => filledPlaces(depth, names),
        linkedObjects,
        endlessRequest,
        extremePower,
      ])(),
    () => `({...${inner()}, ${some(2, property).join(", ")}})`,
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
      `{#each ${pick(["arr", "{length: 3}", "e", "[' as ']", expression(2, names)])} as ${pick(["v, k", "v, k", "v, k (v.id)", ...PATTERNS])}}${inner(["v", "k"])}{/each}`,
    () => `{${definition()}}${inner(["d0", "d1"])}`,
    () => repeatedDefinitions(names),
    () =>
      `{#if ${expression(2, names)}}${inner()}{:else if ${expression(1, names)}}${inner()}{:else}${inner()}{/if}`,
    () => (random() < 0.3 ? pick(ODD_BLOCKS) : inner()),
  ])();
}

/**
 * What a `{@body}` line holds. It defines `d0`, `d1` or both, perhaps by each
 * other.
 *
 * @returns Its source, without the braces.
 */
const definition = () => {
  const names = ["d0", "d1"];
  const name = pick(names);
  return `@${pick(["body ", "module ", ""])}${pick([
    () => `const ${name} = ${expression(2, names)}`,
    () => `const ${name} = v => { ${statements(1, ["v"])} }`,
    () => `const [d0, d1] = DIL.useState(${expression(1)})`,
    () => `const d0 = ${expression(1)}, d1 = d0`,
    () => `function ${name}(v) { ${statements(1, ["v"])} }`,
  ])()}`;
};

/**
 * A block that defines the same names several times and shows them in between,
 * also through functions made before and in a block inside.
 *
 * @param names - The loop variables it can see.
 * @param show - Gives the markup that shows some source: an expression in
 *   braces when left out, and for an answer a drawing with it.
 * @param between - Gives something else that can stand between them, such as
 *   the parts of a page; nothing when left out.
 * @returns Its source.
 */
function repeatedDefinitions(
  names,
  show = (source) => `{${source}}`,
  between = () => "",
) {
  /**
   * One definition or one use.
   *
   * @returns Its source.
   */
  const part = () =>
    pick([
      () => `{${definition()}}`,
      () => `{@body const ${pick(["d0", "d1"])} = ${below(100)}}`,
      () =>
        `{@body const ${pick(["d0", "d1", "f"])} = ${pick(["d0 + 1", "d1 * 2", "() => d0", "[d1]", "typeof d1"])}}`,
      () => show(pick(["d0", "d1", "typeof d0", "f()", "[d0, d1]"])),
      () => show(pick(["d0", "d1"])),
      () =>
        `{#if d0 !== d1}${show("d0")}{@body const d0 = d1}${show("d0")}{/if}`,
      () => `{#each [d0, 1] as d1}${show("[d0, d1]")}{/each}`,
      between,
      between,
    ])();
  const body = Array.from({ length: 3 + below(5) }, part).join("");
  return pick([
    body,
    `{#if 1}${body}{/if}`,
    `{#each [1, 2] as ${pick(["v", "d0", "v, d1"])}}${body}{/each}`,
    `{#if ${expression(1, names)}}${body}{:else}${body}{/if}`,
  ]);
}

/**
 * A list of functions for a loop around drawings. They use the answer's names,
 * and a drawing calls them later, so a mix-up of whose names or whose work
 * limit counts shows.
 */
const FUNCTIONS =
  "[() => d0, x => { let s = 0; for (const y of [x, d1]) s += y; return s }]";

/**
 * A drawing that defines a name the answer has, too, and calls what may be a
 * function of the answer or of a loop around it.
 *
 * @param names - The names an expression can see.
 * @returns Its source.
 */
const drawingWithOwnNames = (names) =>
  `<svg>{@const ${pick(["d0", "d1"])} = ${expression(1, names)}}{${pick(names)}(${pick(names)})}{d0}{d1}</svg>`;

/**
 * Parts of a page, whole and broken, whose texts and comments hold what means
 * something elsewhere.
 */
const PAGE_PARTS = [
  '<box title="<svg>t</svg>">',
  "<box title='} ? <svg>",
  "</box>",
  "{'<svg>t</svg>'}",
  "{`}${'`'}<svg>`}",
  "{/[/}'\"]/.test(x)}",
  "{/* } <svg>t</svg> */",
  "{f(x) // it's }\n}",
  '{[1].map(x => <p title="}">Don\'t {x}<svg>{x}</svg></p>)}',
  "{:other}",
  "{#await p}",
  "{/await}",
  "a <b",
  "don't",
  '"',
  "{",
  "}",
  "/>",
  "\\`",
  "</",
  "</b",
  "{elsewhere}",
  "{else <svg>t</svg>}",
  "{@else}",
  "{elsif x}",
  "{:}",
  "{:else it's}",
  "{:else if 'x}",
  "{:else ",
  "{#if it's}",
  "{#each ",
  "{#await it's}",
  "{/if}",
  "{# if 1}",
  "{# each [1, 2] as q}",
  "{# await p}",
  "{/ if}",
  "{/ each}",
  "{:a, {:1 b ",
];

/** What a condition of JSX starts with, or what only looks like one. */
const PAGE_CONDITIONS = [
  "'}' && ",
  "x /* } */ ? null : ",
  "x || /* c */ ",
  "x ?? // }\n",
  "this && ",
  "see this: ",
  "x, ",
];

/** What a line of Markdown can start with. */
const LINE_STARTS = ["", "", "- ", "1. ", "3) ", "> ", "  ", "    ", "\t"];

/** What can stand in a line of Markdown, as far as it is about code. */
const LINE_TEXTS = [
  "```",
  "~~~",
  "````svg",
  "<svg>l</svg>",
  "a ` b",
  "`<svg>l</svg>`",
  "# h",
  "---",
  "text",
  "",
];

/**
 * An answer with drawings, code, and loops and conditions around them.
 *
 * @param depth - How many blocks may still open.
 * @param names - The names an expression can see.
 * @returns Its source.
 */
function answer(depth, names = ["d0", "d1"]) {
  return some(4, () =>
    pick([
      () => pick(TEXTS),
      () => pick(["`", "```", "\n```\n", "\n\n", "<Card a={() => {}}>", "{x}"]),
      () => pick(PAGE_PARTS),
      () => `\n${pick(LINE_STARTS)}${pick(LINE_STARTS)}${pick(LINE_TEXTS)}\n`,
      () => `{${pick(PAGE_CONDITIONS)}(<svg>{${pick(names)}}</svg>)}`,
      () => `{${definition()}}`,
      () => `{${definition()}}`,
      () => `<svg${attributes(names)}>${markup(1, names)}</svg>`,
      () => `<svg>{${expression(1, names)}}</svg>`,
      () => drawingWithOwnNames(names),
      () =>
        repeatedDefinitions(
          names,
          (source) =>
            `<svg>{${source}}${pick(["", `{@body const d0 = 7}{d0}`])}</svg>`,
          pick([
            () => "",
            () =>
              pick([
                () => pick(PAGE_PARTS),
                () => `{${pick(PAGE_CONDITIONS)}(<svg>{d0}</svg>)}`,
                () =>
                  `\n${pick(LINE_STARTS)}\`\`\`\n{@body const d0 = 8}\n${pick(LINE_STARTS)}\`\`\`\n`,
                () => `{"{@body const d0 = 9}"}`,
                () => "<svg>{#if 1}",
              ])(),
          ]),
        ),
      () => `<svg>{${endlessRequest()}}</svg>`,
      () =>
        depth <= 0
          ? ""
          : `{#each ${pick(["[1, 2]", "[[1, 2]]", FUNCTIONS, expression(1, names)])} as ${pick(["v, k", ...PATTERNS])}}${answer(depth - 1, [...names, "v", "k"])}{/each}`,
      () =>
        depth <= 0
          ? ""
          : `{#if ${expression(1, names)}}${answer(depth - 1, names)}{:else}${answer(depth - 1, names)}{/if}`,
      () => pick(ODD_BLOCKS),
    ])(),
  ).join("");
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
  // A set, an iterator or Array(n), which mean nothing outside a drawing.
  if (
    typeof value === "object" &&
    value !== null &&
    value !== DRAWING_MATH &&
    ![Object.prototype, Array.prototype, null].includes(
      Object.getPrototypeOf(value),
    )
  )
    return { $other: true };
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

/**
 * Converts one answer and prints it with its drawings, each with its place and
 * its SVG or refusal code. One that fills the call stack is left out, as above.
 *
 * @param source - The answer.
 */
function recordAnswer(source) {
  const limit = 1 + (random() < 0.1 ? below(SCARCE) : ENOUGH);
  const drawings = drawingsInAnswer(source, { scope, maxSteps: limit });
  if (drawings.some(({ error }) => /call stack/.test(error?.message ?? "")))
    return;
  const result = drawings.map(({ start, end, svg, error }) => [
    start,
    end,
    svg ?? { refuses: error.code },
  ]);
  process.stdout.write(
    `${JSON.stringify({ kind: "answer", source, limit, result })}\n`,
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
    // By itself as well: among other markup, something else is often refused.
    record(
      "template",
      `<svg>${repeatedDefinitions([])}</svg>`,
      (source, budget) => toValidSvg(expandTemplate(source, budget)),
    );
    const text = answer(2);
    recordAnswer(random() < 0.2 ? damaged(text) : text);
  }
}
