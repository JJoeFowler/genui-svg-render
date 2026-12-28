/**
 * A small evaluator for the JavaScript expressions ChatGPT writes inside its
 * generative-UI markup: `{x}`, `{i===0 ? 5 : 3}`, ``{`M${x-20} 65`}``,
 * `{["a","b"][i]}`, `{Array.from({length:3})}`, `{Math.pow(j-3,2)*1.1}`,
 * `{arr.map((v,i) => v*i)}`.
 *
 * It never calls `eval` or `new Function`, which a browser extension's content
 * security policy forbids. What an expression can reach is an allowlist: the
 * template's scope, a few frozen globals and their own properties, and a listed
 * set of methods on arrays, strings and numbers that only read their value and
 * make a new one. One budget per drawing (`Budget`) bounds the work, the memory
 * and the call depth, so a runaway template is refused instead of stalling the
 * program that draws it.
 *
 * It works in three steps, each in its own section below: `tokenize` cuts the
 * source into tokens, `parseExpr` builds a syntax tree from them, and
 * `evaluate` walks the tree. Anything outside the supported subset, or past
 * the budget, throws `ExprError`, and so does any error a native method raises
 * on the expression's behalf: callers treat it as "keep this drawing as its
 * source".
 */

/**
 * Why a drawing was refused, for a program to act on: a message's wording may
 * change in any version, and these never do. `cases/README.md` says what each
 * one means.
 */
export type RefusalCode =
  | "too-much-work"
  | "too-large"
  | "too-deep"
  | "unknown-name"
  | "blocked"
  | "unsupported-property"
  | "syntax"
  | "bad-escape"
  | "bad-type"
  | "bad-template"
  | "native-error";

/**
 * Thrown for an expression this evaluator does not support or refuses to run.
 * Callers catch it to keep the drawing unchanged; any other error is a bug.
 */
export class ExprError extends Error {
  /**
   * The name shown before the message, which stays right when code is minified.
   */
  override name = "ExprError";

  /**
   * Makes the error for one refusal.
   *
   * @param message - What was refused, for a person.
   * @param code - Why, for a program.
   */
  constructor(
    message: string,
    readonly code: RefusalCode,
  ) {
    super(message);
  }
}

/** Any value an expression can produce: whatever JavaScript would give. */
type Value = unknown;

/**
 * A function an expression can call, once `typeof` has shown that it is one.
 */
type Callable = (...given: Value[]) => Value;

/** The names an expression can see: the template's loop variables, by name. */
type Scope = Record<string, Value>;

/**
 * Property names an expression may never read. Through them, code can reach
 * `Function` (`[].map.constructor`), change shared prototypes, or aim a method
 * at another object (`[].push.call(Math, 1)` would change `Math`).
 */
const BLOCKED = new Set([
  "constructor",
  "__proto__",
  "prototype",
  "__defineGetter__",
  "__defineSetter__",
  "__lookupGetter__",
  "__lookupSetter__",
  "call",
  "apply",
  "bind",
  "caller",
  "arguments",
]);

/**
 * The names JavaScript looks for when it turns an object into text, a number or
 * JSON. A drawing's object may not hold a function under one of them: `join`,
 * a template literal or `JSON.stringify` would call it once per item, and one
 * long text returned a thousand times is built before it can be charged.
 */
const CONVERSIONS = new Set(["toString", "valueOf", "toJSON"]);

/**
 * The inherited methods an expression may call on an array, a string or a
 * number: ones that only read their value and make a new one. Nothing that
 * changes a value in place (`push`, `sort`, `splice`) and nothing that
 * allocates by a count it is given (`repeat`, `padStart`, `fill`). They can be
 * called where they are read and nowhere else (`getProp`). Own data, such as
 * an item, a `length` or `Math.PI`, is read without this list.
 */
const METHODS = {
  array: new Set([
    "at",
    "concat",
    "every",
    "filter",
    "find",
    "findIndex",
    "flat",
    "flatMap",
    "includes",
    "indexOf",
    "join",
    "lastIndexOf",
    "map",
    "reduce",
    "slice",
    "some",
    "toString",
  ]),
  string: new Set([
    "at",
    "charAt",
    "charCodeAt",
    "endsWith",
    "includes",
    "indexOf",
    "lastIndexOf",
    "slice",
    "split",
    "startsWith",
    "substring",
    "toLowerCase",
    "toString",
    "toUpperCase",
    "trim",
    "trimEnd",
    "trimStart",
  ]),
  number: new Set(["toFixed", "toPrecision", "toString"]),
};

/**
 * How much work one drawing may do. One budget is shared by every expression
 * and loop of a drawing (svg.ts passes it along), so a template cannot get
 * round it by splitting the work into many small expressions.
 */
export interface Budget {
  /** Syntax-tree nodes and loop rounds still allowed. */
  steps: number;

  /** Array items and string characters still allowed to be made. */
  size: number;

  /** How deeply arrow functions are calling each other right now. */
  depth: number;
}

/**
 * A fresh budget: far above what real drawings need (the busiest one seen, a
 * spirograph of 4,000 computed points, used about a tenth of it), far below
 * what stalls a tab.
 *
 * @returns A new budget, which one drawing uses up.
 */
export const drawingBudget = (): Budget => ({
  steps: 2_000_000,
  size: 2_000_000,
  depth: 0,
});

/**
 * Arrow functions nested deeper than this are refused, long before the call
 * stack runs out.
 */
const MAX_DEPTH = 64;

/**
 * Brackets, operators and template literals nested deeper than this in one
 * expression are refused while it is parsed: real drawings nest a few levels,
 * and a deeper tree would only exhaust the call stack when it is walked.
 */
const MAX_NESTING = 200;

/**
 * How many values an array or object stands for: one for itself plus the size
 * of everything it holds, counted once per place it appears, so `[a, a, a]`
 * stands for three times `a`. An item counts for at least one, because an empty
 * text takes a place too. Cached per object, so working out the size of a
 * new array costs only its own items. Charging this when an array or object is
 * made keeps every value an expression holds within the budget, which bounds
 * the work of a native call that walks it (`JSON.stringify`, `flat`, `join`):
 * shared arrays nested inside each other can no longer stand for far more than
 * was paid for.
 */
const SIZES = new WeakMap<object, number>();

/**
 * The arrays among those in `SIZES` that hold a function, themselves or in an
 * array inside them. Their text would hold that function's source, which here
 * is this library's own compiled code and not what the drawing wrote.
 */
const HOLDS_FUNCTION = new WeakSet<object>();

/**
 * What a function held in an array or object counts for: as text it is its
 * source, hundreds of characters.
 */
const FUNCTION_SIZE = 32;

/**
 * How many values `v` stands for, as `SIZES` explains. It also notes in
 * `HOLDS_FUNCTION` whether an array holds a function.
 *
 * It calls itself for a container inside another, but not for one whose size is
 * known already. Everything an expression makes is measured as it is made, so
 * only a caller's own values can be nested so deeply that this fills the call
 * stack; `evalInDrawing` then refuses the drawing.
 *
 * @param v - Any value.
 * @returns A string's length, 1 for any other value that holds nothing, and for
 *   a container 1 more than all that is in it.
 */
function logicalSize(v: Value): number {
  if (typeof v === "string") return v.length;
  if (v === null || typeof v !== "object") return 1;
  const known = SIZES.get(v);
  if (known !== undefined) return known;
  let size = 1;
  // isArray gives any[]; as Value[] its items are checked like every other
  // value.
  const items = Array.isArray(v) ? (v as Value[]) : Object.values(v);
  for (const item of items)
    size +=
      typeof item === "function"
        ? FUNCTION_SIZE
        : Math.max(1, logicalSize(item));
  SIZES.set(v, size);
  if (Array.isArray(v) && v.some(isTextOfFunction)) HOLDS_FUNCTION.add(v);
  return size;
}

/**
 * Whether turning a value into text would write a function's source. An array
 * must have been through `logicalSize`, which looks for functions in it. An
 * object is always `[object Object]`, whatever it holds.
 *
 * @param v - Any value.
 * @returns True for a function, and for an array with one in it at any depth.
 */
const isTextOfFunction = (v: Value): boolean =>
  typeof v === "function" ||
  (typeof v === "object" && v !== null && HOLDS_FUNCTION.has(v));

/**
 * Refuses a value whose text would hold a function's source, with a `bad-type`
 * `ExprError`. The same precondition as `isTextOfFunction`.
 *
 * @param v - The value about to become text.
 * @throws {ExprError} With the code `bad-type` when `isTextOfFunction` says so.
 */
function refuseTextOfFunction(v: Value): void {
  if (isTextOfFunction(v))
    throw new ExprError("A function has no text or number", "bad-type");
}

/**
 * Charges converting `v` to a string or a number, before it happens: an array
 * becomes text by joining everything it holds, so it costs its logical size.
 * Other values convert in constant time. A function is refused, and so is an
 * array that holds one: its text would be this library's own compiled source,
 * which means nothing in a drawing.
 *
 * @param budget - The drawing's budget.
 * @param v - The value about to be converted.
 * @throws {ExprError} With `too-much-work` when the budget runs out, or
 *   `bad-type` for a function or an array that holds one.
 */
function chargeCoercion(budget: Budget, v: Value): void {
  if (v !== null && typeof v === "object") spend(budget, logicalSize(v));
  refuseTextOfFunction(v);
}

/**
 * Spends one step and `size` items or characters; past the budget the drawing
 * is refused. So is one whose budget is not a number, which is never past 0.
 *
 * @param budget - The drawing's budget, which this lowers.
 * @param size - Items or characters about to be made; 0 for a step that makes
 *   none.
 * @throws {ExprError} With `too-much-work` when nothing is left. The budget
 *   then stays below 0, so every later charge fails too.
 */
export function spend(budget: Budget, size = 0): void {
  budget.steps -= 1;
  budget.size -= size;
  if (!(budget.steps >= 0 && budget.size >= 0))
    throw new ExprError("The drawing needs too much work", "too-much-work");
}

/**
 * How many characters a built-in may compare, search or read as a number for
 * one unit of `size`. It does that natively, far faster than an expression
 * makes characters, so an ordinary label costs nothing extra; only long text
 * looked at over and over adds up.
 */
const CHARS_PER_UNIT = 64;

/**
 * Charges looking at `chars` characters without making any, before it happens.
 *
 * @param budget - The drawing's budget.
 * @param chars - How many characters may be looked at; fewer than
 *   `CHARS_PER_UNIT` cost nothing.
 * @throws {ExprError} With `too-much-work` when the budget runs out.
 */
function chargeScan(budget: Budget, chars: number): void {
  if (chars >= CHARS_PER_UNIT)
    spend(budget, Math.floor(chars / CHARS_PER_UNIT));
}

/**
 * How many names may be copied into a new scope for one unit of `size`; real
 * drawings have a few.
 */
const NAMES_PER_UNIT = 8;

/**
 * Charges copying `names` names into the scope of a function call or a loop
 * round, before it happens: a function may have hundreds of thousands of
 * parameters, and then every call copies them all.
 *
 * @param budget - The drawing's budget.
 * @param names - How many names the new scope will hold; fewer than
 *   `NAMES_PER_UNIT` cost nothing.
 * @throws {ExprError} With `too-much-work` when the budget runs out.
 */
export function chargeNames(budget: Budget, names: number): void {
  if (names >= NAMES_PER_UNIT)
    spend(budget, Math.floor(names / NAMES_PER_UNIT));
}

/**
 * `Array.from` for one drawing: the length is charged to the budget before
 * anything is allocated, so `Array.from({length: 1e9})` is refused at once.
 * The length is read once and that number is the one used: a `length` with its
 * own `valueOf` could otherwise be charged as 1 and allocated as a billion.
 * An endless length is past any budget.
 *
 * @param budget - The budget every array it makes is charged to.
 * @returns The function. It takes an array, a text (cut into whole characters)
 *   or an object with a `length`, and a function to run on each item, or none.
 * @throws {ExprError} From the function it returns: `bad-type` for null,
 *   undefined, a function in place of a list, or a second argument that is no
 *   function; `too-much-work` when the length is past the budget.
 */
export function boundedFrom(budget: Budget) {
  return (value: Value, map?: Value): Value[] => {
    // A function has a length, but one that says nothing about the drawing's
    // own.
    if (value === null || value === undefined || typeof value === "function")
      throw new ExprError("Array.from needs a list", "bad-type");
    // JavaScript rounds a length down, and takes NaN or a negative one as 0.
    // Reading a property of a number or a true is fine: it is undefined, so 0.
    const length =
      typeof value === "string" || Array.isArray(value)
        ? value.length
        : Math.max(
            0,
            // Not null or undefined, so it has properties, whatever its type.
            Math.trunc(Number((value as { length?: unknown }).length)) || 0,
          );
    spend(budget, length);
    // Only the items up to `length` are read: copying the object would cost all
    // its other properties too. Both assertions name what was just asked: a
    // list, or else an object or simple value whose items, if it has any, are
    // properties named by their position.
    const items: Value[] =
      typeof value === "string" || Array.isArray(value)
        ? Array.from(value as ArrayLike<Value>)
        : Array.from({ length }, (_, i) => (value as Record<number, Value>)[i]);
    if (map === undefined) return items;
    if (typeof map !== "function")
      throw new ExprError("Array.from needs a function", "bad-type");
    // `typeof` only shows that it is some Function; every one takes any values
    // here.
    const mapItem = chargedFunction(map as Callable, budget);
    return items.map((item, index) => mapItem(item, index));
  };
}

/**
 * The most characters one constant of `Math` takes with its name, a colon and a
 * comma.
 */
const MATH_ITEM_LENGTH = 32;

/**
 * The most spaces or characters `JSON.stringify` indents by, whatever it is
 * asked for.
 */
const MAX_INDENT = 10;

/**
 * `JSON.stringify` for one drawing: everything it writes is charged just before
 * it is written, because four things can make its text far longer than its
 * value, or take far longer to write: a replacer that returns the same long
 * text for every item, a long key on an object that appears many times,
 * indentation, which grows with the depth, and a long list of keys, each looked
 * up in every object. The text is what `JSON.stringify` itself gives for the
 * same arguments.
 *
 * @param budget - The budget the text is charged to.
 * @returns The function, with the arguments of `JSON.stringify`: a value, a
 *   replacer (a function or a list of keys) and an indent. It gives undefined
 *   for a value JSON cannot hold.
 * @throws {ExprError} From the function it returns: `blocked` for a listed key
 *   an expression may never read, and `too-much-work` when the budget runs out.
 */
export function boundedStringify(budget: Budget) {
  return (
    value: Value,
    replacer?: Value,
    space?: Value,
  ): string | undefined => {
    const indent =
      typeof space === "number"
        ? Math.min(MAX_INDENT, Math.max(0, Math.trunc(space) || 0))
        : typeof space === "string"
          ? Math.min(MAX_INDENT, space.length)
          : 0;

    /**
     * How deep each array or object being written is; `JSON.stringify` visits a
     * holder before its items.
     */
    const depths = new WeakMap<object, number>();

    /**
     * Charges one value, after giving it to the drawing's own replacer when
     * that is a function.
     *
     * @param key - The key or position of the item in its holder; empty for the
     *   outermost.
     * @param item - The value, after any `toJSON`.
     * @returns What is written in its place: what the drawing's replacer gave,
     *   or the item.
     */
    function charge(this: object, key: string, item: Value): Value {
      const written =
        typeof replacer === "function"
          ? // Any function will do; what it returns is checked as it is written.
            (replacer as Callable)(key, item)
          : item;
      const depth = (depths.get(this) ?? -1) + 1;
      if (written !== null && typeof written === "object")
        depths.set(written, depth);
      const keyLength = Array.isArray(this) ? 0 : key.length;
      const textLength = typeof written === "string" ? written.length : 0;
      // An array or object is indented twice: where it opens and where it
      // closes.
      spend(budget, keyLength + textLength + 2 * indent * depth);
      // Every key in a list is looked up in every object, whether the object
      // has it or not.
      if (
        Array.isArray(replacer) &&
        written !== null &&
        typeof written === "object"
      )
        chargeNames(budget, replacer.length);
      // The constants of Math are written only when they are listed.
      if (Array.isArray(replacer) && written === DRAWING_MATH)
        spend(budget, MATH_ITEM_LENGTH * replacer.length);
      return written;
    }
    // JavaScript would look each listed name up in what the object inherits
    // too.
    if (Array.isArray(replacer))
      // isArray gives any[]; as Value[] each name's type has to be asked.
      for (const name of replacer as Value[])
        if (typeof name === "string" && BLOCKED.has(name))
          throw new ExprError(`Blocked property ${name}`, "blocked");

    // JSON.stringify ignores an indent of any other type, so none has to be
    // refused.
    const indentWith = space as string | number | undefined;
    const text = JSON.stringify(value, charge, indentWith);
    // A list of keys only leaves some out, so its text is never longer than the
    // one just charged.
    // An item of the list that is no key is ignored, too, so any may be in it.
    return Array.isArray(replacer)
      ? // The list may hold more than strings: see above.
        JSON.stringify(value, replacer as string[], indentWith)
      : text;
  };
}

/**
 * What a drawing's `Math` has: everything in ES2024, and nothing an engine
 * added later.
 */
const MATH_NAMES = [
  "E",
  "LN10",
  "LN2",
  "LOG10E",
  "LOG2E",
  "PI",
  "SQRT1_2",
  "SQRT2",
  "abs",
  "acos",
  "acosh",
  "asin",
  "asinh",
  "atan",
  "atan2",
  "atanh",
  "cbrt",
  "ceil",
  "clz32",
  "cos",
  "cosh",
  "exp",
  "expm1",
  "floor",
  "fround",
  "hypot",
  "imul",
  "log",
  "log10",
  "log1p",
  "log2",
  "max",
  "min",
  "pow",
  "random",
  "round",
  "sign",
  "sin",
  "sinh",
  "sqrt",
  "tan",
  "tanh",
  "trunc",
  Symbol.toStringTag,
] as const;

/**
 * The `Math` a drawing sees. With the engine's own, a newer function such as
 * `f16round` would work in one browser and be refused in another. Its
 * properties are copied as they are, so they still can't be listed.
 */
const DRAWING_MATH: object = Object.freeze(
  Object.defineProperties(
    {},
    Object.fromEntries(
      MATH_NAMES.map((name) => [
        name,
        Object.getOwnPropertyDescriptor(Math, name) ?? {},
      ]),
    ),
  ),
);

/**
 * The globals an expression can name. `Array`, `Object` and `JSON` are cut
 * down to the harmless functions the drawings use; `window`, `document`,
 * `fetch` and the rest are simply absent, so naming them is an `ExprError`.
 * `Number` and `String` are the real ones: with `call`, `apply` and `bind`
 * blocked, all an expression can do with them is read their own constants and
 * call their own functions.
 */
const SAFE_GLOBALS: Scope = Object.freeze({
  Math: DRAWING_MATH,
  Number,
  String,
  Boolean,
  parseInt,
  parseFloat,
  isNaN,
  isFinite,
  Infinity,
  NaN,
  undefined,
  Object: Object.freeze({
    keys: Object.keys,
    values: Object.values,
    entries: Object.entries,
  }),
});

/**
 * The functions of `Array` that need no charge of their own; `from` is made per
 * drawing.
 */
const ARRAY_FUNCTIONS = Object.freeze({ isArray: Array.isArray, of: Array.of });

/**
 * The built-in functions that use every argument they are given; the others
 * ignore the extra ones.
 */
const VARIADIC = new Set<Value>([
  Math.max,
  Math.min,
  Math.hypot,
  String.fromCharCode,
  String.fromCodePoint,
  Array.of,
]);

/**
 * Every built-in function an expression can name and so hand to a method such
 * as `map`.
 */
const BUILT_INS = new Set<Value>(
  [
    SAFE_GLOBALS,
    DRAWING_MATH,
    Number,
    String,
    // Made above as an object; as part of a Scope its type is any value's.
    SAFE_GLOBALS["Object"] as object,
    ARRAY_FUNCTIONS,
  ]
    .flatMap((owner) => Object.values(Object.getOwnPropertyDescriptors(owner)))
    // A descriptor's value is any; as a Value it must be asked for its type.
    .map((property) => property.value as Value)
    .filter((value) => typeof value === "function"),
);

/**
 * Each drawing's globals, made once per budget rather than at every name an
 * expression reads.
 */
const GLOBALS = new WeakMap<Budget, Scope>();

/**
 * The safe globals with the `Array.from` and `JSON.stringify` that are charged
 * to this drawing's budget.
 *
 * @param budget - The drawing's budget.
 * @returns The same frozen object each time it is asked with one budget.
 */
function globalsFor(budget: Budget): Scope {
  let globals = GLOBALS.get(budget);
  if (!globals) {
    globals = Object.freeze({
      ...SAFE_GLOBALS,
      Array: Object.freeze({ from: boundedFrom(budget), ...ARRAY_FUNCTIONS }),
      JSON: Object.freeze({ stringify: boundedStringify(budget) }),
    });
    GLOBALS.set(budget, globals);
  }
  return globals;
}

// ---------- tokens ----------

/**
 * One token of an expression: a number, a quoted string, an identifier, a
 * template literal (its fixed text pieces and the source of each `${…}`,
 * parsed later), a piece of punctuation, or the end of the input.
 */
type Token =
  | { t: "num"; v: number }
  | { t: "str"; v: string }
  | { t: "id"; v: string }
  | { t: "tpl"; quasis: string[]; exprs: string[] }
  | { t: "p"; v: string }
  | { t: "eof" };

/**
 * Every operator and bracket the parser knows. Longer ones come first, because
 * the tokenizer takes the first one the text starts with: `===` must be tried
 * before `==` and `=`, `...` before `.`, `?.` before `?`.
 */
const PUNCT = [
  "===",
  "!==",
  "...",
  "++",
  "--",
  "**",
  "==",
  "!=",
  "<=",
  ">=",
  "&&",
  "||",
  "??",
  "?.",
  "=>",
  "+",
  "-",
  "*",
  "/",
  "%",
  "<",
  ">",
  "!",
  "?",
  ":",
  ".",
  ",",
  "(",
  ")",
  "[",
  "]",
  "{",
  "}",
];

/**
 * A number literal: hexadecimal (`0x1F`), or decimal with an optional
 * fraction and exponent (`12`, `1.5`, `.5`, `3e-2`). Anchored at the start of
 * the text still to be read.
 */
const NUMBER = /^(?:0[xX][0-9a-fA-F]+|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)/;

/**
 * A zero with a digit after it, at the start of a number. `010` is 8 in old
 * JavaScript and an error in the modules a drawing is written for, so reading
 * it as 10 would be a guess.
 */
const LEADING_ZERO = /^0\d/;

/**
 * The words JavaScript keeps for itself, so that none of them can name a value.
 * They are fine as the name of a property (`{ class: 1 }`). `true`, `false`,
 * `null` and `typeof` are read before this list is asked.
 */
const RESERVED = new Set(
  (
    "break case catch class const continue debugger default delete do else " +
    "enum export extends false finally for function if import in instanceof " +
    "new null return super switch this throw true try typeof var void while with"
  ).split(" "),
);

/**
 * Whether a drawing may give a value this name. The template code (svg.ts) asks
 * it for the variables of an `#each`.
 *
 * @param name - An identifier, as `IDENTIFIER` matches it.
 * @returns False for a word JavaScript keeps for itself.
 */
export const canNameValue = (name: string) => !RESERVED.has(name);

/** A character that ends a line, as `.` in a pattern sees it. */
export const LINE_BREAK = /[\n\r\u2028\u2029]/;

/**
 * An identifier as JavaScript allows it: a letter, `_` or `$`, then letters,
 * digits, `_` or `$`.
 */
export const IDENTIFIER = /^[A-Za-z_$][\w$]*/;

/**
 * A backslash and what it escapes: a Unicode escape (`\u03c0`, `\u{1F600}`),
 * a hexadecimal one (`\x41`), a zero with a digit after it (`\01`, which
 * `unescapeChar` refuses), or any single character. Anchored where a
 * backslash was found, for template literals; `ESCAPE` finds them all.
 */
const ESCAPE_AT =
  /\\(u\{[0-9a-fA-F]+\}|u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|0\d|\r\n|[\s\S])/y;

/** `ESCAPE_AT` for every escape in a text, wherever it is. */
const ESCAPE = new RegExp(ESCAPE_AT.source, "g");

/**
 * What a single character after a backslash stands for, when that is not
 * itself.
 */
const SINGLE_ESCAPES = new Map([
  ["n", "\n"],
  ["t", "\t"],
  ["r", "\r"],
  ["b", "\b"],
  ["f", "\f"],
  ["v", "\v"],
  ["0", "\0"],
  // A backslash at the end of a line, in each way a line can end.
  ["\n", ""],
  ["\r", ""],
  ["\r\n", ""],
  ["\u2028", ""],
  ["\u2029", ""],
]);

/**
 * The text an escape stands for, given what follows the backslash: a character
 * by its code for `\u` and `\x`, as in JavaScript, so `'\u03c0'` is π; `\n`,
 * `\t` and the other single letters as usual; nothing for the end of a line, so
 * a long text can go on in the next; any other character itself. A `\u` or `\x`
 * without its hexadecimal digits is an `ExprError`, and so is a code in octal
 * (`\101`), which JavaScript no longer allows. A drawing whose labels cannot be
 * read is kept as its source rather than drawn with the wrong text.
 *
 * @param escaped - What follows the backslash, as `ESCAPE` matched it;
 *   undefined for a backslash with nothing after it, which gives no text.
 * @returns The text to put in place of the escape.
 * @throws {ExprError} With `bad-escape` for an escape that JavaScript refuses.
 */
function unescapeChar(escaped: string | undefined): string {
  const code =
    /^u\{([0-9a-fA-F]+)\}$|^u([0-9a-fA-F]{4})$|^x([0-9a-fA-F]{2})$/.exec(
      escaped ?? "",
    );
  if (code) {
    const point = Number.parseInt(code[1] ?? code[2] ?? code[3] ?? "", 16);
    if (point > 0x10ffff)
      throw new ExprError("Bad Unicode escape", "bad-escape");
    return String.fromCodePoint(point);
  }
  if (
    escaped === "u" ||
    escaped === "x" ||
    /^(?:0\d|[1-9])$/.test(escaped ?? "")
  )
    throw new ExprError(`Bad \\${escaped ?? ""} escape`, "bad-escape");
  return SINGLE_ESCAPES.get(escaped ?? "") ?? escaped ?? "";
}

/**
 * The index of the quote that closes the string opening at `i`. A backslash
 * skips the character after it, so an escaped quote does not end the string.
 *
 * @param src - The source.
 * @param i - Where the opening quote is.
 * @param quote - That quote, `"` or `'`.
 * @returns The index of the closing quote.
 * @throws {ExprError} With `syntax` when the source ends first.
 */
function skipString(src: string, i: number, quote: string): number {
  for (let j = i + 1; j < src.length; j++) {
    if (src[j] === "\\") j++;
    else if (src[j] === quote) return j;
  }
  throw new ExprError("Unterminated string", "syntax");
}

/**
 * The index just after the comment that opens at `i`, or `i` itself when none
 * does. A `//` comment ends with its line. One opened with `/*` that never
 * closes is an `ExprError`.
 *
 * @param src - The source.
 * @param i - Any position in it.
 * @returns The position to read on from.
 * @throws {ExprError} With `syntax` when a comment never closes.
 */
export function skipComment(src: string, i: number): number {
  if (src.startsWith("//", i)) {
    let end = i;
    while (end < src.length && !LINE_BREAK.test(src.charAt(end))) end++;
    return end;
  }
  if (!src.startsWith("/*", i)) return i;
  const end = src.indexOf("*/", i + 2);
  if (end < 0) throw new ExprError("Unterminated comment", "syntax");
  return end + 2;
}

/**
 * The index of the backtick that closes the template literal opening at `i`.
 * Each `${…}` inside it is skipped whole, since it can hold backticks and
 * braces of its own. `nesting` is how many of those are around it already.
 *
 * @param src - The source.
 * @param i - Where the opening backtick is.
 * @param nesting - How many template literals are around this one.
 * @returns The index of the closing backtick.
 * @throws {ExprError} With `syntax` when the source ends first, or `too-deep`
 *   past `MAX_NESTING`.
 */
function skipTemplate(src: string, i: number, nesting: number): number {
  for (let j = i + 1; j < src.length; j++) {
    if (src[j] === "\\") j++;
    else if (src[j] === "`") return j;
    else if (src[j] === "$" && src[j + 1] === "{")
      j = matchBrace(src, j + 1, nesting + 1);
  }
  throw new ExprError("Unterminated template literal", "syntax");
}

/**
 * Index of the `}` that closes the `{` at `open`, skipping strings, template
 * literals and comments, so a brace or a quote inside one does not count. The
 * template code (svg.ts) uses it to find where each `{…}` of the markup ends.
 * Template literals nested past `MAX_NESTING` are refused, since each level is
 * a call inside the one before.
 *
 * @param src - An expression or a whole template.
 * @param open - Where the `{` is.
 * @param nesting - How many template literals are around it; callers outside
 *   this module leave it out.
 * @returns The index of the matching `}`.
 * @throws {ExprError} With `syntax` when there is none, and also when a string,
 *   a comment or a template literal before it never ends; with `too-deep` past
 *   `MAX_NESTING`.
 */
export function matchBrace(src: string, open: number, nesting = 0): number {
  if (nesting > MAX_NESTING)
    throw new ExprError("The expression is nested too deeply", "too-deep");
  let depth = 0;
  for (let i = open; i < src.length; i++) {
    const c = src[i];
    if (c === '"' || c === "'") i = skipString(src, i, c);
    else if (c === "`") i = skipTemplate(src, i, nesting);
    else if (c === "/") i = Math.max(i, skipComment(src, i) - 1);
    else if (c === "{") depth++;
    else if (c === "}" && --depth === 0) return i;
  }
  throw new ExprError("Unbalanced braces", "syntax");
}

/** An `as` as a word of its own, with space on both sides. */
const LOOP_AS = /\sas\s/y;

/**
 * Index of the space before the `as` that ends an `#each` tag's list, or -1.
 * One inside a string, a comment or brackets belongs to the list itself.
 *
 * @param head - What follows `#each`, such as `[1, 2] as x, i`.
 * @returns The index of the space before the `as`, or -1 when no `as` is
 *   outside strings, comments and brackets.
 * @throws {ExprError} With `syntax` for a string, comment or template literal
 *   that never ends.
 */
export function loopAs(head: string): number {
  let depth = 0;
  for (let i = 0; i < head.length; i++) {
    const c = head.charAt(i);
    LOOP_AS.lastIndex = i;
    if (depth === 0 && LOOP_AS.test(head)) return i;
    if (c === '"' || c === "'") i = skipString(head, i, c);
    else if (c === "`") i = skipTemplate(head, i, 0);
    else if (c === "/") i = Math.max(i, skipComment(head, i) - 1);
    else if ("([{".includes(c)) depth++;
    else if (")]}".includes(c)) depth--;
  }
  return -1;
}

/**
 * The expression's tokens, ending with an `eof` token so the parser can always
 * look one token ahead. Whitespace and comments are dropped; a character that
 * starts no token is an `ExprError`.
 *
 * @param src - One expression.
 * @returns Its tokens in order, the last one `eof`.
 * @throws {ExprError} With `syntax` for text that is no token of the supported
 *   language, or `bad-escape` for a malformed escape.
 */
function tokenize(src: string): Token[] {
  const out: Token[] = [];
  let i = 0;
  while (i < src.length) {
    const c = src.charAt(i);
    const rest = src.slice(i);
    if (/\s/.test(c)) {
      i++;
      continue;
    }
    const afterComment = skipComment(src, i);
    if (afterComment > i) {
      i = afterComment;
      continue;
    }
    // A dot starts a number only when a digit follows it (`.5`); otherwise it
    // is member access.
    const num = NUMBER.exec(rest);
    if (num && /[0-9.]/.test(c)) {
      if (LEADING_ZERO.test(num[0]))
        throw new ExprError("A number starts with a zero", "syntax");
      out.push({ t: "num", v: Number(num[0]) });
      i += num[0].length;
      continue;
    }
    const id = IDENTIFIER.exec(rest);
    if (id) {
      out.push({ t: "id", v: id[0] });
      i += id[0].length;
      continue;
    }
    if (c === '"' || c === "'") {
      const end = skipString(src, i, c);
      const written = src.slice(i + 1, end);
      // Only a backslash carries a text on to the next line. Without one a
      // quote is missing.
      if (/[\n\r]/.test(written.replace(ESCAPE, "")))
        throw new ExprError("Unterminated string", "syntax");
      out.push({
        t: "str",
        v: written.replace(ESCAPE, (_m, ch: string) => unescapeChar(ch)),
      });
      i = end + 1;
      continue;
    }
    if (c === "`") {
      // Split the template into its fixed text and the source of each ${…}.
      const quasis: string[] = [];
      const exprs: string[] = [];
      let j = i + 1;
      let s = "";
      while (j < src.length && src[j] !== "`") {
        if (src[j] === "\\") {
          ESCAPE_AT.lastIndex = j;
          const escape = ESCAPE_AT.exec(src);
          s += unescapeChar(escape?.[1]);
          j += escape?.[0].length ?? 2;
        } else if (src[j] === "$" && src[j + 1] === "{") {
          const end = matchBrace(src, j + 1);
          quasis.push(s);
          s = "";
          exprs.push(src.slice(j + 2, end));
          j = end + 1;
        } else if (src[j] === "\r") {
          // JavaScript reads every line ending in a template literal as one line
          // feed, whichever way the file was saved. An escaped `\r` stays.
          s += "\n";
          j += src[j + 1] === "\n" ? 2 : 1;
        } else s += src.charAt(j++);
      }
      if (j >= src.length)
        throw new ExprError("Unterminated template literal", "syntax");
      quasis.push(s);
      out.push({ t: "tpl", quasis, exprs });
      i = j + 1;
      continue;
    }
    // `?.` before a digit is a ternary and a number (`a ? .5 : 1`), as in
    // JavaScript.
    const p = PUNCT.find(
      (op) =>
        src.startsWith(op, i) && !(op === "?." && /\d/.test(src[i + 2] ?? "")),
    );
    if (!p) throw new ExprError(`Unexpected character ${c}`, "syntax");
    // Read as two signs, `++i` would quietly give `i`.
    if (p === "++" || p === "--")
      throw new ExprError(`Unsupported operator ${p}`, "syntax");
    out.push({ t: "p", v: p });
    i += p.length;
  }
  out.push({ t: "eof" });
  return out;
}

// ---------- syntax tree ----------

/**
 * A node of the syntax tree: a literal, a name, a template literal, an array or
 * object literal, a spread (`...x`, only inside an array or a call), a unary or
 * binary operation, a ternary (`cond ? a : b`), member access (`a.b`, `a[b]`,
 * `a?.b`), a call, an arrow function, or an optional chain in parentheses.
 * Those matter only there: `(a?.b).c` reads `c` even when `a` is null.
 */
type Node =
  | { type: "lit"; v: Value }
  | { type: "id"; name: string }
  | { type: "tpl"; quasis: string[]; exprs: Node[] }
  | { type: "array"; items: Node[] }
  | { type: "object"; props: [string, Node][] }
  | { type: "spread"; arg: Node }
  | { type: "un"; op: string; arg: Node }
  | { type: "bin"; op: string; left: Node; right: Node }
  | { type: "cond"; cond: Node; a: Node; b: Node }
  | { type: "member"; obj: Node; prop: Node; optional: boolean }
  | { type: "call"; callee: Node; args: Node[]; optional: boolean }
  | { type: "arrow"; params: string[]; body: Node }
  | { type: "group"; chain: Node & { type: "member" | "call" } };

/**
 * Whether a node is a chain of member accesses and calls with a `?.` in it.
 *
 * @param node - Any node.
 * @returns Whether one of the links, from the last back to the first, is a
 *   `?.`. False for a node that is no chain.
 */
function isOptionalChain(
  node: Node,
): node is Node & { type: "member" | "call" } {
  let link = node;
  while (link.type === "member" || link.type === "call") {
    if (link.optional) return true;
    link = link.type === "member" ? link.obj : link.callee;
  }
  return false;
}

/**
 * Binary operators by precedence, as in JavaScript: a higher number binds
 * tighter, so `1 + 2 * 3` is `1 + (2 * 3)`. The gaps leave room for levels
 * JavaScript has (bitwise operators) that the drawings do not use.
 */
const BINARY: Record<string, number> = {
  "??": 1,
  "||": 2,
  "&&": 3,
  "==": 6,
  "!=": 6,
  "===": 6,
  "!==": 6,
  "<": 7,
  ">": 7,
  "<=": 7,
  ">=": 7,
  "+": 9,
  "-": 9,
  "*": 10,
  "/": 10,
  "%": 10,
  "**": 11,
};

/**
 * The syntax tree of one expression. Throws `ExprError` for anything outside
 * the supported subset, including text left over after a complete expression,
 * so `a b` is refused rather than read as `a`.
 *
 * The parser is recursive descent: each inner function reads one level of
 * JavaScript's grammar and calls the next tighter level for its operands.
 *
 * The source's length is charged to `budget` first. A template literal's `${…}`
 * is parsed, and charged, again inside it, so nesting them costs what it takes.
 *
 * @param src - One expression.
 * @param budget - The drawing's budget.
 * @returns The tree, which `evaluate` runs.
 * @throws {ExprError} With `syntax` or `bad-escape` for a source outside the
 *   supported language, `too-deep` past `MAX_NESTING`, or `too-much-work` when
 *   the budget runs out.
 */
export function parseExpr(src: string, budget: Budget): Node {
  spend(budget, src.length);
  if (++nesting > MAX_NESTING) {
    nesting--;
    throw new ExprError("The expression is nested too deeply", "too-deep");
  }
  try {
    return parseTokens(tokenize(src), budget);
  } finally {
    nesting--;
  }
}

/**
 * How deeply the expression being parsed is nested right now: brackets,
 * operators and template literals inside each other. Shared by the nested
 * `parseExpr` calls a template literal makes, and back to 0 once a parse ends.
 */
let nesting = 0;

/**
 * Runs `read` one nesting level deeper, refusing past `MAX_NESTING`.
 *
 * @param read - What to read at the deeper level.
 * @returns What `read` returns.
 * @throws {ExprError} With `too-deep` past `MAX_NESTING`, and whatever `read`
 *   throws. The level is closed again either way.
 */
function deeper<T>(read: () => T): T {
  if (++nesting > MAX_NESTING) {
    nesting--;
    throw new ExprError("The expression is nested too deeply", "too-deep");
  }
  try {
    return read();
  } finally {
    nesting--;
  }
}

/**
 * The syntax tree of an expression's tokens (see `parseExpr`).
 *
 * @param toks - The tokens, ending with `eof`.
 * @param budget - The drawing's budget, for the template literals among them.
 * @returns The tree.
 * @throws {ExprError} As `parseExpr` does.
 */
function parseTokens(toks: Token[], budget: Budget): Node {
  /** Index of the next token to read. */
  let k = 0;

  /**
   * The token `offset` places ahead, without reading it.
   *
   * @param offset - How many places ahead; 0 is the next token.
   * @returns The token, or `eof` past the last one.
   */
  const peek = (offset = 0): Token => toks[k + offset] ?? { t: "eof" };

  /**
   * Reads the next token.
   *
   * @returns The token, or `eof` past the last one.
   */
  const next = (): Token => toks[k++] ?? { t: "eof" };

  /**
   * Whether the token `offset` places ahead is the punctuation `v`.
   *
   * @param v - An operator or bracket, as in `PUNCT`.
   * @param offset - How many places ahead; 0 is the next token.
   * @returns True only for punctuation: the string `"+"` is no plus sign.
   */
  const isP = (v: string, offset = 0) => {
    const tok = peek(offset);
    return tok.t === "p" && tok.v === v;
  };

  /**
   * Reads the punctuation `v`, or throws when something else comes next.
   *
   * @param v - The operator or bracket that must come next.
   * @throws {ExprError} With `syntax` when it does not.
   */
  const expect = (v: string) => {
    if (!isP(v)) throw new ExprError(`Expected ${v}`, "syntax");
    next();
  };

  /**
   * Any expression: an arrow function, or else a ternary and everything below
   * it.
   *
   * @returns The tree of the longest expression that starts at the next token.
   */
  const expression = (): Node => deeper(() => tryArrow() ?? ternary());

  /**
   * An arrow function, `x => …` or `(a, b) => …`, or null with nothing read
   * when the tokens are not one. `(a, b)` alone is not an arrow function, so
   * this reads ahead to the `=>` and rewinds when it is missing. The names are
   * checked only once it is there, as `(true)` is a value in parentheses.
   *
   * @returns The function's node, or null.
   * @throws {ExprError} With `syntax` for an arrow function this does not
   *   support (see `arrow`).
   */
  function tryArrow(): Node | null {
    const save = k;
    const first = peek();
    if (first.t === "id" && isP("=>", 1)) {
      next();
      next();
      return arrow([first.v]);
    }
    if (!isP("(")) return null;
    next();
    const params: string[] = [];
    while (!isP(")")) {
      const tok = next();
      if (tok.t !== "id") {
        k = save;
        return null;
      }
      params.push(tok.v);
      if (isP(",")) next();
      else if (!isP(")")) {
        k = save;
        return null;
      }
    }
    next();
    if (!isP("=>")) {
      k = save;
      return null;
    }
    next();
    return arrow(params);
  }

  /**
   * The rest of an arrow function, after its `=>`. A body in braces is refused:
   * it holds statements, and read as an object, `x => {x}` would give one where
   * JavaScript gives undefined.
   *
   * @param params - The names between its parentheses, in order. When one is
   *   there twice, the last one counts.
   * @returns The function's node.
   * @throws {ExprError} With `syntax` for a parameter with a reserved name or a
   *   body in braces.
   */
  function arrow(params: string[]): Node {
    if (!params.every(canNameValue))
      throw new ExprError("A parameter has a reserved name", "syntax");
    if (isP("{"))
      throw new ExprError(
        "A function body in braces is not supported",
        "syntax",
      );
    return { type: "arrow", params, body: expression() };
  }

  /**
   * `cond ? a : b`, where each branch can be any expression, nested ternaries
   * included.
   *
   * @returns The tree: a `cond` node, or the condition's own tree when no `?`
   *   follows it.
   */
  function ternary(): Node {
    const cond = binary(0);
    if (!isP("?")) return cond;
    next();
    const a = expression();
    expect(":");
    return { type: "cond", cond, a, b: expression() };
  }

  /**
   * A chain of binary operators, read by precedence climbing: operators
   * binding at least as tight as `minPrec` are taken here, looser ones are
   * left for a caller further out.
   *
   * @param minPrec - The precedence, from `BINARY`, of the loosest operator to
   *   take; 0 takes them all.
   * @returns The tree of the chain, or of its first operand when no such
   *   operator follows.
   * @throws {ExprError} With `syntax` for `-a ** b` or `a ?? b || c`, which
   *   JavaScript refuses without parentheses.
   */
  function binary(minPrec: number): Node {
    const startsWithSign = isUnaryOperator(peek());
    let left = unary();
    for (;;) {
      const tok = peek();
      const prec = tok.t === "p" ? BINARY[tok.v] : undefined;
      if (tok.t !== "p" || prec === undefined || prec < minPrec) return left;
      // JavaScript wants `(-a) ** b` or `-(a ** b)`, as it can't tell which is
      // meant.
      if (tok.v === "**" && startsWithSign && left.type === "un")
        throw new ExprError("A sign before ** needs parentheses", "syntax");
      next();
      // ** is right-associative, the rest left-associative
      const right = binary(tok.v === "**" ? prec : prec + 1);
      // The same goes for `??` beside `&&` or `||`.
      if (tok.v === "??" && (isBareLogic(left) || isBareLogic(right)))
        throw new ExprError("?? with && or || needs parentheses", "syntax");
      left = { type: "bin", op: tok.v, left, right };
    }
  }

  /** The operations written in parentheses. */
  const inParentheses = new Set<Node>();

  /**
   * Whether a node is an `&&` or `||` with no parentheses around it.
   *
   * @param node - An operand of `??`.
   * @returns False for one in parentheses, which JavaScript allows there.
   */
  const isBareLogic = (node: Node) =>
    node.type === "bin" &&
    (node.op === "&&" || node.op === "||") &&
    !inParentheses.has(node);

  /**
   * Whether a token is an operator that stands before its one operand.
   *
   * @param tok - The token at the start of an operand.
   * @returns True for `-`, `+`, `!` and `typeof`.
   */
  const isUnaryOperator = (tok: Token) =>
    tok.t === "p"
      ? tok.v === "-" || tok.v === "+" || tok.v === "!"
      : tok.t === "id" && tok.v === "typeof";

  /**
   * A prefix operator (`-x`, `+x`, `!x`, `typeof x`) or, without one, a postfix
   * expression.
   *
   * @returns The operand's tree.
   */
  function unary(): Node {
    return deeper(unaryAt);
  }

  /**
   * `unary` at the current nesting level.
   *
   * @returns The operand's tree.
   */
  function unaryAt(): Node {
    const tok = peek();
    if ((tok.t === "p" || tok.t === "id") && isUnaryOperator(tok)) {
      next();
      return { type: "un", op: tok.v, arg: unary() };
    }
    return postfix(primary());
  }

  /**
   * The items of an array literal or the arguments of a call, up to and
   * including `close`, each of them an expression or a `...spread`.
   *
   * @param close - The bracket that ends the list, `]` or `)`.
   * @returns The items in order; a `spread` node stands for `...a`. A comma
   *   after the last item is allowed.
   * @throws {ExprError} With `syntax` when something other than a comma or
   *   `close` follows an item.
   */
  function list(close: string): Node[] {
    const items: Node[] = [];
    while (!isP(close)) {
      if (isP("...")) {
        next();
        items.push({ type: "spread", arg: expression() });
      } else items.push(expression());
      if (isP(",")) next();
      else if (!isP(close))
        throw new ExprError(`Expected , or ${close}`, "syntax");
    }
    next();
    return items;
  }

  /**
   * Member access and calls after a primary expression, as many as follow:
   * `a.b`, `a[b]`, `a?.b`, `a?.[b]`, `a(b)`, `a?.(b)`, so `x.map(f).join(",")`
   * reads as one chain.
   *
   * @param start - The tree of what the chain starts with.
   * @returns The tree of the whole chain, or `start` itself when nothing
   *   follows.
   * @throws {ExprError} With `syntax` for a dot that no name follows, or a
   *   bracket that never closes.
   */
  function postfix(start: Node): Node {
    let node = start;
    for (;;) {
      if (isP(".") || isP("?.")) {
        const optional = isP("?.");
        next();
        if (!optional && (isP("(") || isP("[")))
          throw new ExprError("Expected a property name", "syntax");
        if (isP("(")) {
          next();
          node = { type: "call", callee: node, args: list(")"), optional };
          continue;
        }
        if (isP("[")) {
          next();
          const prop = expression();
          expect("]");
          node = { type: "member", obj: node, prop, optional };
          continue;
        }
        const name = next();
        if (name.t !== "id")
          throw new ExprError("Expected a property name", "syntax");
        node = {
          type: "member",
          obj: node,
          prop: { type: "lit", v: name.v },
          optional,
        };
      } else if (isP("[")) {
        next();
        const prop = expression();
        expect("]");
        node = { type: "member", obj: node, prop, optional: false };
      } else if (isP("(")) {
        next();
        node = { type: "call", callee: node, args: list(")"), optional: false };
      } else return node;
    }
  }

  /**
   * The smallest whole expression: a literal, a name, a template literal, a
   * parenthesised expression, or an array or object literal. An object key
   * without a value (`{length}`) is shorthand for `{length: length}`, so it
   * must be a name that can have a value.
   *
   * @returns Its tree.
   * @throws {ExprError} With `syntax` for a token that starts no expression, a
   *   reserved word, or an object literal this does not support.
   */
  function primary(): Node {
    const tok = next();
    switch (tok.t) {
      case "num":
      case "str":
        return { type: "lit", v: tok.v };
      case "tpl":
        return {
          type: "tpl",
          quasis: tok.quasis,
          exprs: tok.exprs.map((expr) => parseExpr(expr, budget)),
        };
      case "id":
        if (tok.v === "true") return { type: "lit", v: true };
        if (tok.v === "false") return { type: "lit", v: false };
        if (tok.v === "null") return { type: "lit", v: null };
        if (!canNameValue(tok.v))
          throw new ExprError(`Unexpected word ${tok.v}`, "syntax");
        return { type: "id", name: tok.v };
      case "p":
        if (tok.v === "(") {
          const e = expression();
          expect(")");
          if (e.type === "bin") inParentheses.add(e);
          return isOptionalChain(e) ? { type: "group", chain: e } : e;
        }
        if (tok.v === "[") return { type: "array", items: list("]") };
        if (tok.v === "{") {
          const props: [string, Node][] = [];
          while (!isP("}")) {
            const key = next();
            if (key.t !== "id" && key.t !== "str" && key.t !== "num")
              throw new ExprError("Bad object key", "syntax");
            const name = String(key.v);
            if (isP(":")) {
              next();
              props.push([name, expression()]);
            } else if (key.t === "id" && canNameValue(name))
              props.push([name, { type: "id", name }]);
            else throw new ExprError("Expected :", "syntax");
            if (isP(",")) next();
            else if (!isP("}"))
              throw new ExprError("Expected , or }", "syntax");
          }
          next();
          return { type: "object", props };
        }
        throw new ExprError(`Unexpected ${tok.v}`, "syntax");
      default:
        throw new ExprError("Unexpected end of expression", "syntax");
    }
  }

  const ast = expression();
  if (peek().t !== "eof")
    throw new ExprError("Unexpected text after the expression", "syntax");
  return ast;
}

// ---------- evaluation ----------

/**
 * The value of a name: from the scope first (loop variables shadow globals,
 * as in JavaScript), then from the safe globals. Own properties only, so a
 * name like `toString` cannot reach `Object.prototype`. `typeof` of an
 * unknown name is "undefined", as in JavaScript, so that case asks first.
 *
 * @param name - The name.
 * @param scope - The template's variables and the parameters around the
 *   expression.
 * @param budget - The drawing's budget, which its own `Array.from` and
 *   `JSON.stringify` belong to.
 * @returns The name's value.
 * @throws {ExprError} With `unknown-name` when neither has it.
 */
function lookup(name: string, scope: Scope, budget: Budget): Value {
  if (Object.prototype.hasOwnProperty.call(scope, name)) return scope[name];
  const globals = globalsFor(budget);
  if (Object.prototype.hasOwnProperty.call(globals, name)) return globals[name];
  throw new ExprError(`Unknown name ${name}`, "unknown-name");
}

/**
 * Whether `name` is in the scope or the safe globals, for `typeof name`.
 *
 * @param name - The name after a `typeof`.
 * @param scope - The names of the template.
 * @returns Whether `lookup` would find it.
 */
const known = (name: string, scope: Scope) =>
  Object.prototype.hasOwnProperty.call(scope, name) ||
  Object.prototype.hasOwnProperty.call(SAFE_GLOBALS, name) ||
  name === "Array" ||
  name === "JSON";

/**
 * `obj[key]`, from the allowlist: an own property (an item, a `length`,
 * `Math.PI`), or one of the `METHODS` for an array, a string or a number. A
 * property that does not exist at all is undefined, as in JavaScript. Any
 * other inherited property, a blocked name, or a property of null or
 * undefined (unless the access was optional, which `chainLink` handles) is an
 * `ExprError`. So are the `length` and `name` of a function: those of an arrow
 * function would describe this library's code, not the drawing's.
 *
 * One of the `METHODS` is given only to be called on the spot (`toCall`), never
 * as a value. The built-in methods work on any object that has a `length`, so
 * one stored in an object, `{ i: [].indexOf, length: 9e15 }`, would walk a
 * length nobody was charged for, whether the template calls it or JavaScript
 * does while converting the object (`valueOf`, `toString`, `toJSON`).
 * `String.raw` walks the `length` of its argument the same way, so it is
 * refused.
 *
 * @param obj - The value to read from.
 * @param key - The property's name or position, already charged by
 *   `propertyKey`.
 * @param toCall - Whether the property is called on the spot.
 * @returns The property's value, or undefined when there is none.
 * @throws {ExprError} With `bad-type` for null and undefined, `blocked` for a
 *   `BLOCKED` name or a method that is not called, or `unsupported-property`
 *   for anything else inherited.
 */
function getProp(obj: Value, key: Value, toCall = false): Value {
  if (obj === null || obj === undefined)
    throw new ExprError(
      `Cannot read ${String(key)} of ${String(obj)}`,
      "bad-type",
    );
  const name = String(key);
  if (BLOCKED.has(name) || (obj === String && name === "raw"))
    throw new ExprError(`Blocked property ${name}`, "blocked");
  if (typeof obj === "function" && (name === "length" || name === "name"))
    throw new ExprError(`Unsupported property ${name}`, "unsupported-property");
  // Not null or undefined, as asked at the top, so it can be read by name. The
  // compiler can't tell which names a value of unknown type has.
  const properties = obj as Record<string, Value>;
  if (Object.prototype.hasOwnProperty.call(obj, name)) return properties[name];
  const allowed = Array.isArray(obj)
    ? METHODS.array
    : typeof obj === "string"
      ? METHODS.string
      : typeof obj === "number"
        ? METHODS.number
        : null;
  if (allowed?.has(name)) {
    if (!toCall)
      throw new ExprError(`The method ${name} can only be called`, "blocked");
    return properties[name];
  }
  // An inherited property that is not on the list is refused; one that does not
  // exist is undefined, as in JavaScript.
  if (name in Object(obj))
    throw new ExprError(`Unsupported property ${name}`, "unsupported-property");
  return undefined;
}

/**
 * The items `...v` stands for. Only arrays and strings, the iterables a drawing
 * uses; spreading anything else would mean running its own iterator code.
 *
 * @param v - The value after the `...`.
 * @param budget - The drawing's budget, charged for each item.
 * @returns A new array: the array's items, or a text's whole characters.
 * @throws {ExprError} With `bad-type` for any other value, or `too-much-work`
 *   when the budget runs out.
 */
function spreadable(v: Value, budget: Budget): Value[] {
  if (typeof v === "string" || Array.isArray(v)) {
    spend(budget, v.length);
    // isArray gives any[], hence the assertion. Array.from cuts a string into
    // the same whole characters as spreading it.
    return typeof v === "string" ? Array.from(v) : [...(v as Value[])];
  }
  throw new ExprError("Only arrays and strings can be spread", "bad-type");
}

/**
 * What a native call may walk or build, charged before it runs: everything its
 * receiver and its arguments stand for (`logicalSize`), so `flat`,
 * `JSON.stringify` or `join` over a large value is refused before it starts,
 * not after. `join` is the one allowed method whose result can be far larger
 * than what it walks (every item gets the separator), so it is charged its
 * items times the separator's length as well. A method that only picks one item
 * or a part (`PICKS`) is not charged for the rest. A text search is charged for
 * the worst case, comparing what it looks for at every position (`chargeScan`'s
 * rate): `lastIndexOf` really does that when the text nearly matches
 * everywhere.
 *
 * @param fn - The function about to be called.
 * @param self - What it is called on; undefined for none.
 * @param args - Its arguments.
 * @returns The size to charge: an upper bound for the work, not the exact
 *   amount.
 */
function callCost(fn: Value, self: Value, args: Value[]): number {
  // Picking from a list walks none of it; what is picked is charged afterwards.
  let size = PICKS.has(fn) ? 1 : logicalSize(self);
  for (const arg of args) size += logicalSize(arg);
  if (fn === Array.prototype.join && Array.isArray(self)) {
    const sep = args[0];
    // A separator that is not a string becomes one; a number is at most 24
    // characters.
    const sepLength =
      sep === undefined
        ? 1
        : typeof sep === "string"
          ? sep.length
          : 24 * logicalSize(sep);
    size += self.length * sepLength;
  }
  if (typeof self === "string" && TEXT_SEARCHES.has(fn)) {
    const wanted = args[0];
    const wantedLength =
      typeof wanted === "string" ? wanted.length : 24 * logicalSize(wanted);
    size += Math.floor((self.length * wantedLength) / CHARS_PER_UNIT);
  }
  return size;
}

/**
 * Some of a built-in object's functions, looked up by name so that the sets
 * below can list many of them on one line.
 *
 * @param prototype - `Array.prototype` or `String.prototype`.
 * @param names - Methods it has.
 * @returns The functions, in the same order.
 */
const methodsOf = (prototype: object, names: string[]): Value[] => {
  // Every object can be read by name; the type of a prototype just doesn't say
  // so.
  const methods = prototype as Record<string, Value>;
  return names.map((name) => methods[name]);
};

/** The methods that take one item or a part, at places they are given. */
const PICKS = new Set<Value>([
  ...methodsOf(Array.prototype, ["at", "slice"]),
  ...methodsOf(String.prototype, [
    "at",
    "charAt",
    "charCodeAt",
    "slice",
    "substring",
  ]),
]);

/** The string methods that look for one text inside another. */
const TEXT_SEARCHES = new Set<Value>(
  methodsOf(String.prototype, ["includes", "indexOf", "lastIndexOf", "split"]),
);

/** The built-in functions that turn their first argument into text. */
const READS_TEXT = new Set<Value>([
  parseInt,
  parseFloat,
  Array.prototype.join,
  ...methodsOf(String.prototype, [
    "endsWith",
    "includes",
    "indexOf",
    "lastIndexOf",
    "split",
    "startsWith",
  ]),
]);

/** The array methods that turn the array itself into text. */
const WRITES_ITEMS = new Set<Value>([
  Array.prototype.join,
  Array.prototype.toString,
]);

/** The array methods that call a function they are given, once per item. */
const CALLS_BACK = new Set<Value>([
  Array.prototype.every,
  Array.prototype.filter,
  Array.prototype.find,
  Array.prototype.findIndex,
  Array.prototype.flatMap,
  Array.prototype.map,
  Array.prototype.reduce,
  Array.prototype.some,
]);

/**
 * A function that a built-in calls once per item, made to pay for each call and
 * to refuse what it would refuse when the drawing calls it itself. An arrow
 * function already does both, step by step, but a built-in does not:
 * `items.map(Math.max)` also hands over `items` itself every time, and turns
 * the whole of it into a number once per item.
 *
 * @param callback - The function the drawing gave.
 * @param budget - The drawing's budget.
 * @returns The same function, or a wrapped one when it is a built-in. It takes
 *   what the method hands over: an item, its place and perhaps the array.
 */
function chargedFunction(callback: Callable, budget: Budget): Callable {
  if (!BUILT_INS.has(callback)) return callback;
  return (...given) =>
    callNative(
      callback,
      undefined,
      VARIADIC.has(callback) ? given : given.slice(0, callback.length),
      budget,
    );
}

/**
 * The arguments for `fn`, with a function it calls back made to pay for each
 * call (`chargedFunction`). `flatMap` also copies every array it is given back,
 * so those are charged as they come.
 *
 * @param fn - The method about to be called.
 * @param args - Its arguments, the callback first.
 * @param budget - The drawing's budget.
 * @returns The same arguments, with the callback wrapped when it does not pay
 *   for itself.
 */
function chargedCallback(fn: Value, args: Value[], budget: Budget): Value[] {
  const [callback, ...others] = args;
  if (!CALLS_BACK.has(fn) || typeof callback !== "function") return args;
  // Shown to be a function above, and every function takes any values here.
  const paying = chargedFunction(callback as Callable, budget);
  if (fn !== Array.prototype.flatMap) return [paying, ...others];

  /**
   * Calls the drawing's callback for one item, and charges the array it gives
   * back.
   *
   * @param given - What the method hands over: an item, its place and the
   *   array.
   * @returns What the callback returned.
   */
  const charged = (...given: Value[]): Value => {
    const result = paying(...given);
    if (Array.isArray(result)) spend(budget, result.length);
    return result;
  };
  return [charged, ...others];
}

/**
 * Calls a function an expression reached: an allowed method, a safe global or
 * an arrow function. What it may walk is charged first (`callCost`), and one
 * that would write a function's source as text is refused. An error it raises
 * (a RangeError from `(5).toFixed(200)`, a TypeError from `[].reduce(f)`)
 * becomes an `ExprError`, so it costs only this drawing; a string it returns is
 * charged by its length and an array or object by everything it stands for
 * (`logicalSize`).
 *
 * @param fn - What the expression calls, which may be no function.
 * @param self - What it is called on; undefined for none.
 * @param args - Its arguments.
 * @param budget - The drawing's budget.
 * @returns What the function returned.
 * @throws {ExprError} With `bad-type` when `fn` is no function or a function
 *   would become text, `blocked` for `Function`, `native-error` for an error of
 *   the built-in's own, or `too-much-work` when the budget runs out.
 */
function callNative(
  fn: Value,
  self: Value,
  args: Value[],
  budget: Budget,
): Value {
  if (typeof fn !== "function")
    throw new ExprError("Not a function", "bad-type");
  if (fn === Function) throw new ExprError("Blocked function", "blocked");
  if (fn === String || fn === Number) chargeCoercion(budget, args[0]);
  spend(budget, callCost(fn, self, args));
  if (READS_TEXT.has(fn)) refuseTextOfFunction(args[0]);
  if (WRITES_ITEMS.has(fn)) refuseTextOfFunction(self);
  let result: Value;
  try {
    // Shown to be a function above. One that gets a wrong value throws, as
    // caught here.
    result = (fn as Callable).apply(self, chargedCallback(fn, args, budget));
  } catch (error) {
    if (error instanceof ExprError) throw error;
    throw new ExprError(
      error instanceof Error ? error.message : "A function failed",
      "native-error",
    );
  }
  if (typeof result === "string") spend(budget, result.length);
  else if (result !== null && typeof result === "object")
    spend(budget, logicalSize(result));
  return result;
}

/**
 * A value used as a number. JavaScript converts it at the operator, as it would
 * here.
 *
 * @param v - Any value an operator is applied to.
 * @returns The same value, unchanged: only its type is another.
 */
const toNum = (v: Value) => v as number;

/**
 * Charges what an operator does to its operands before it runs: an array is
 * turned into text (`chargeCoercion`), and text is compared, or read as a
 * number, character by character. `+` makes a text and is charged by its
 * length, and `===` never converts anything.
 *
 * @param op - The operator, one of `BINARY`.
 * @param a - The left operand.
 * @param b - The right operand.
 * @param budget - The drawing's budget.
 * @throws {ExprError} With `bad-type` for a function in place of a value, or
 *   `too-much-work` when the budget runs out.
 */
function chargeOperands(op: string, a: Value, b: Value, budget: Budget): void {
  if (op !== "===" && op !== "!==") {
    chargeCoercion(budget, a);
    chargeCoercion(budget, b);
  }
  if (op === "+") return;
  if (typeof a === "string" && typeof b === "string" && COMPARISONS.has(op))
    chargeScan(budget, Math.min(a.length, b.length));
  else {
    if (typeof a === "string") chargeScan(budget, a.length);
    if (typeof b === "string") chargeScan(budget, b.length);
  }
}

/**
 * The operators that compare two texts as text, up to the end of the shorter
 * one.
 */
const COMPARISONS = new Set(["===", "!==", "==", "!=", "<", ">", "<=", ">="]);

/**
 * A binary operator applied to two values already evaluated (not `&&`, `||`,
 * `??`, which short-circuit).
 *
 * @param op - The operator, one of `BINARY`.
 * @param a - The left operand.
 * @param b - The right operand.
 * @returns The result, as JavaScript gives it.
 * @throws {ExprError} With `syntax` for an operator it does not know, which the
 *   parser never lets through.
 */
function binaryOp(op: string, a: Value, b: Value): Value {
  switch (op) {
    case "+":
      return typeof a === "string" || typeof b === "string"
        ? String(a) + String(b)
        : toNum(a) + toNum(b);
    case "-":
      return toNum(a) - toNum(b);
    case "*":
      return toNum(a) * toNum(b);
    case "/":
      return toNum(a) / toNum(b);
    case "%":
      return toNum(a) % toNum(b);
    case "**":
      return toNum(a) ** toNum(b);
    case "<":
      return toNum(a) < toNum(b);
    case ">":
      return toNum(a) > toNum(b);
    case "<=":
      return toNum(a) <= toNum(b);
    case ">=":
      return toNum(a) >= toNum(b);
    // Loose equality on purpose: the drawings are written as JavaScript and may
    // use it.
    case "==":
      return a == b;
    case "!=":
      return a != b;
    case "===":
      return a === b;
    case "!==":
      return a !== b;
  }
  throw new ExprError(`Unsupported operator ${op}`, "syntax");
}

/**
 * Ends an optional chain (`a?.b.c` with `a` null): the rest is skipped and the
 * chain is undefined.
 */
const SKIP = Symbol("skip");

/**
 * Whether a value is null or undefined, where `?.` stops a chain.
 *
 * @param v - The value before a `?.`.
 * @returns False for every other value, 0 and `""` included.
 */
const isNullish = (v: Value) => v === null || v === undefined;

/**
 * The key of a member access, charged before it's used: an array becomes text,
 * and a long text may be compared with the property's name to its end.
 *
 * @param prop - The key's expression.
 * @param scope - The names it can see.
 * @param budget - The drawing's budget.
 * @returns The key, not yet a text.
 * @throws {ExprError} With `bad-type` when the key is a function, or
 *   `too-much-work` when the budget runs out.
 */
function propertyKey(prop: Node, scope: Scope, budget: Budget): Value {
  const key = evaluate(prop, scope, budget);
  chargeCoercion(budget, key);
  if (typeof key === "string") chargeScan(budget, key.length);
  return key;
}

/**
 * One link of a member/call chain, or `SKIP` when an earlier `?.` met null or
 * undefined: `a?.b.c`, `a?.b()`, `f?.()` and `o.missing?.()` are all undefined
 * then, as in JavaScript. A call's `this` is the object the method was read
 * from, so `[1, 2].join(",")` works, and so does `(a?.join)(",")`. Parentheses
 * end the chain inside them: what comes after them is not skipped.
 *
 * @param node - The last link of the chain, or what the chain starts with.
 * @param scope - The names it can see.
 * @param budget - The drawing's budget.
 * @returns The link's value or `SKIP`, which every link after it passes on and
 *   the caller turns into undefined.
 * @throws {ExprError} As `getProp` and `callNative` do.
 */
function chainLink(node: Node, scope: Scope, budget: Budget): Value {
  if (node.type === "member") {
    const obj = chainLink(node.obj, scope, budget);
    if (obj === SKIP || (node.optional && isNullish(obj))) return SKIP;
    return getProp(obj, propertyKey(node.prop, scope, budget));
  }
  if (node.type === "call") {
    let self: Value;
    let fn: Value;
    const isGroup = node.callee.type === "group";
    const callee =
      node.callee.type === "group" ? node.callee.chain : node.callee;
    if (callee.type === "member") {
      if (isGroup) spend(budget);
      self = chainLink(callee.obj, scope, budget);
      if (self === SKIP || (callee.optional && isNullish(self))) {
        if (!isGroup) return SKIP;
        // The parentheses gave undefined, which is called all the same.
        self = fn = undefined;
      } else fn = getProp(self, propertyKey(callee.prop, scope, budget), true);
    } else {
      fn = chainLink(node.callee, scope, budget);
      if (fn === SKIP) return SKIP;
    }
    if (node.optional && isNullish(fn)) return SKIP;
    const args = node.args.flatMap((a) =>
      a.type === "spread"
        ? spreadable(evaluate(a.arg, scope, budget), budget)
        : [evaluate(a, scope, budget)],
    );
    return callNative(fn, self, args, budget);
  }
  return evaluate(node, scope, budget);
}

/**
 * The value of a syntax tree in `scope`, with JavaScript's meaning for every
 * node. Each node spends a step of the budget, and each string it builds is
 * charged by its length. An arrow function becomes a real function that
 * evaluates its body in a new scope holding its parameters, refused past
 * `MAX_DEPTH` nested calls. Each call is charged for the names it copies into
 * that scope (`chargeNames`).
 *
 * @param node - The tree.
 * @param scope - The names it can see, which it never changes.
 * @param budget - The drawing's budget.
 * @returns The value.
 * @throws {ExprError} When a part of the tree may not do what it does, or the
 *   budget runs out. The code says which.
 */
function evaluate(node: Node, scope: Scope, budget: Budget): Value {
  spend(budget);
  switch (node.type) {
    case "lit":
      return node.v;
    case "id":
      return lookup(node.name, scope, budget);
    case "tpl": {
      const pieces = node.quasis.flatMap((quasi, i) => {
        const e = node.exprs[i];
        if (!e) return [quasi];
        const v = evaluate(e, scope, budget);
        chargeCoercion(budget, v);
        return [quasi, String(v)];
      });
      // Charged before the pieces are joined: one long text can be in it many
      // times.
      spend(
        budget,
        pieces.reduce((length, piece) => length + piece.length, 0),
      );
      return pieces.join("");
    }
    case "array": {
      const items = node.items.flatMap((it) =>
        it.type === "spread"
          ? spreadable(evaluate(it.arg, scope, budget), budget)
          : [evaluate(it, scope, budget)],
      );
      spend(budget, logicalSize(items));
      return items;
    }
    case "object": {
      const o: Scope = {};
      for (const [key, v] of node.props) {
        if (BLOCKED.has(key))
          throw new ExprError(`Blocked key ${key}`, "blocked");
        const value = evaluate(v, scope, budget);
        if (CONVERSIONS.has(key) && typeof value === "function")
          throw new ExprError(`Blocked key ${key}`, "blocked");
        chargeScan(budget, key.length);
        o[key] = value;
      }
      spend(budget, logicalSize(o));
      return o;
    }
    case "spread":
      throw new ExprError("Spread outside a list", "syntax");
    case "un": {
      if (
        node.op === "typeof" &&
        node.arg.type === "id" &&
        !known(node.arg.name, scope)
      )
        return "undefined";
      const v = evaluate(node.arg, scope, budget);
      if (node.op === "-" || node.op === "+") {
        chargeCoercion(budget, v);
        if (typeof v === "string") chargeScan(budget, v.length);
      }
      if (node.op === "-") return -toNum(v);
      // toNum only tells the compiler it's a number; this + makes it one.
      // eslint-disable-next-line @typescript-eslint/no-unnecessary-type-conversion
      if (node.op === "+") return +toNum(v);
      if (node.op === "!") return !v;
      return typeof v;
    }
    case "bin": {
      if (node.op === "&&")
        return (
          evaluate(node.left, scope, budget) &&
          evaluate(node.right, scope, budget)
        );
      if (node.op === "||")
        return (
          // The drawing's own `||`, which must also skip 0, "" and false.
          // eslint-disable-next-line @typescript-eslint/prefer-nullish-coalescing
          evaluate(node.left, scope, budget) ||
          evaluate(node.right, scope, budget)
        );
      if (node.op === "??")
        return (
          evaluate(node.left, scope, budget) ??
          evaluate(node.right, scope, budget)
        );
      const left = evaluate(node.left, scope, budget);
      const right = evaluate(node.right, scope, budget);
      chargeOperands(node.op, left, right, budget);
      const v = binaryOp(node.op, left, right);
      if (typeof v === "string") spend(budget, v.length);
      return v;
    }
    case "cond":
      return evaluate(node.cond, scope, budget)
        ? evaluate(node.a, scope, budget)
        : evaluate(node.b, scope, budget);
    case "group":
    case "member":
    case "call": {
      const chain = node.type === "group" ? node.chain : node;
      const v = chainLink(chain, scope, budget);
      return v === SKIP ? undefined : v;
    }
    case "arrow": {
      /**
       * How many names a call copies; the scope around the function no longer
       * changes.
       */
      let names: number | undefined;
      return (...vals: Value[]) => {
        if (budget.depth >= MAX_DEPTH)
          throw new ExprError("Calls nested too deeply", "too-deep");
        budget.depth++;
        try {
          names ??= Object.keys(scope).length + node.params.length;
          chargeNames(budget, names);
          // An object without a prototype has no names but the ones put in it.
          // Its type is any, so it has to be said that it is a Scope.
          const inner: Scope = Object.assign(
            Object.create(null) as Scope,
            scope,
          );
          node.params.forEach((p, i) => (inner[p] = vals[i]));
          return evaluate(node.body, inner, budget);
        } finally {
          budget.depth--;
        }
      };
    }
  }
}

/**
 * Each drawing's expressions already parsed, by their source, so one inside a
 * loop is parsed, and charged, once and not on every round.
 */
const PARSED = new WeakMap<Budget, Map<string, Node>>();

/**
 * The syntax tree of `src`, parsed the first time this drawing uses it.
 *
 * @param src - The expression.
 * @param budget - The drawing's budget.
 * @returns The tree. Every use of the same source gets the same one, so nobody
 *   may change it.
 * @throws {ExprError} As `parseExpr` does, and again each time: a failure is
 *   not remembered.
 */
function parsedOnce(src: string, budget: Budget): Node {
  let parsed = PARSED.get(budget);
  if (!parsed) PARSED.set(budget, (parsed = new Map<string, Node>()));
  let tree = parsed.get(src);
  if (!tree) parsed.set(src, (tree = parseExpr(src, budget)));
  return tree;
}

/**
 * Whether an object is a plain one, as `{…}`, `JSON.parse` and
 * `Object.create(null)` make.
 *
 * @param value - An object that is no array.
 * @returns False for an instance of a class, such as a `Date` or a `Map`.
 */
function isPlainObject(value: object): boolean {
  const prototype: unknown = Object.getPrototypeOf(value);
  // Another window's `Object.prototype` is not this one's, but inherits nothing
  // either.
  return prototype === null || Object.getPrototypeOf(prototype) === null;
}

/**
 * A property's value, read without running any code of the caller's: neither a
 * getter nor what the object inherits.
 *
 * @param source - An object or array of the caller's.
 * @param key - The property's name.
 * @returns The value; undefined when the object has no such property itself,
 *   as for an array's hole.
 * @throws {TypeError} When a getter would have to run to give the value.
 */
function ownData(source: object, key: string): Value {
  const property = Object.getOwnPropertyDescriptor(source, key);
  if (property && !Object.hasOwn(property, "value"))
    throw new TypeError(`A drawing cannot use a getter, as ${key} is`);
  return property?.value;
}

/**
 * A copy of the values a caller gave, holding only arrays, plain objects and
 * simple values. An expression then can't reach what the caller's objects
 * inherit, run their `toJSON`, or meet a value that changed after its size was
 * worked out. Making the copy runs none of the caller's code either: no getter,
 * and no iterator of an array's own. Only a `Proxy` can still run some, as
 * JavaScript has no way to tell one from other objects. A value that appears
 * twice stays one value, so `a === a` holds.
 *
 * @param scope - The caller's names and values, which are only read.
 * @returns The copy.
 * @throws {TypeError} For a function, a symbol, an instance of a class or a
 *   getter. That is the caller's mistake and not the drawing's, so it is no
 *   `ExprError`.
 */
function copyScope(scope: Scope): Scope {
  const copies = new Map<object, Value[] | Scope>();
  /**
   * Containers copied but not yet filled: one after another works at any depth.
   */
  const waiting: [object, Value[] | Scope][] = [];

  /**
   * The copy of one value, leaving a container to be filled later.
   *
   * @param value - A value from the caller's scope.
   * @returns The copy, empty for now when it is a container.
   * @throws {TypeError} As `copyScope` does.
   */
  const copy = (value: Value): Value => {
    if (typeof value === "function" || typeof value === "symbol")
      throw new TypeError(`A drawing cannot use a ${typeof value}`);
    if (value === null || typeof value !== "object") return value;
    let made = copies.get(value);
    if (!made) {
      if (!Array.isArray(value) && !isPlainObject(value))
        throw new TypeError("A drawing can only use arrays and plain objects");
      made = Array.isArray(value) ? [] : {};
      copies.set(value, made);
      waiting.push([value, made]);
    }
    return made;
  };

  // As in `evaluate`: no names but its own, and a type that has to be said.
  const names = Object.create(null) as Scope;
  for (const name of Object.keys(scope))
    names[name] = copy(ownData(scope, name));
  for (let next = waiting.pop(); next; next = waiting.pop()) {
    const [source, target] = next;
    // The copy is an array exactly when the value was one.
    if (Array.isArray(target)) {
      const { length } = source as Value[];
      for (let i = 0; i < length; i++)
        target.push(copy(ownData(source, String(i))));
    } else
      for (const key of Object.keys(source))
        // Not `target[key] =`, which for `__proto__` would change what it
        // inherits.
        Object.defineProperty(target, key, {
          value: copy(ownData(source, key)),
          configurable: true,
          enumerable: true,
          writable: true,
        });
  }
  return names;
}

/**
 * The value of one expression that stands alone.
 *
 * @param src - The expression, such as `x * 2`.
 * @param scope - The names it can see, such as `{ x: 64 }`. The values may be
 *   simple ones, arrays and plain objects, and are copied first without running
 *   any code of theirs. Don't pass a `Proxy`: its code does run.
 * @param budget - How much work it may do; a fresh `drawingBudget()` when left
 *   out.
 * @returns The value, as JavaScript would give it.
 * @throws ExprError when the expression is not supported, may not do what it
 *   does, or costs too much.
 * @throws TypeError when the scope holds another kind of value, such as a
 *   function or a `Date`, or a property with a getter.
 */
export const evalExpr = (
  src: string,
  scope: Scope = {},
  budget: Budget = drawingBudget(),
): Value => evalInDrawing(src, copyScope(scope), budget);

/**
 * The value of one of a drawing's expressions, with `scope` holding the names
 * the template gave it, such as `{ x: 64, i: 0 }` inside
 * `{#each [64, …] as x, i}`, and `budget` the drawing's shared budget. Throws
 * `ExprError` for anything it does not support, refuses to run or cannot
 * afford; a native error the expression caused is turned into one too, so a
 * drawing never fails the export it is part of.
 *
 * @param src - The expression.
 * @param scope - The names it can see. Unlike `evalExpr`, this trusts them:
 *   they are values that earlier expressions made.
 * @param budget - The drawing's budget.
 * @returns The value.
 * @throws {ExprError} For every failure, whatever its cause.
 */
export function evalInDrawing(
  src: string,
  scope: Scope,
  budget: Budget,
): Value {
  try {
    return evaluate(parsedOnce(src, budget), scope, budget);
  } catch (error) {
    if (error instanceof ExprError) throw error;
    throw new ExprError(
      error instanceof Error ? error.message : String(error),
      "native-error",
    );
  }
}
