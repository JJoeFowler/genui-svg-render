/**
 * A small evaluator for the JavaScript expressions ChatGPT writes inside its
 * generative-UI markup: `{x}`, `{i===0 ? 5 : 3}`, ``{`M${x-20} 65`}``,
 * `{["a","b"][i]}`, `{Array.from({length:3})}`, `{Math.pow(j-3,2)*1.1}`,
 * `{arr.map((v,i) => v*i)}`.
 *
 * It never calls `eval` or `new Function`, which a browser extension's content
 * security policy forbids. What an expression can reach is an allowlist: the
 * template's scope, a few frozen globals and their own properties, and a listed
 * set of methods on arrays, strings and numbers. A function may have a body in
 * braces, with variables, conditions and loops. It can change its own variables
 * and what it made itself, and nothing else (containers.ts). One budget per
 * drawing (`Budget`) bounds the work, the memory and the call depth, so a
 * runaway template is refused instead of stalling the program that draws it.
 *
 * It works in three steps, each in its own section below: `tokenize` cuts the
 * source into tokens, `parseExpr` builds a syntax tree from them, and
 * `evaluate` walks the tree. Anything outside the supported subset, or past
 * the budget, throws `ExprError`, and so does any error a native method raises
 * on the expression's behalf: callers treat it as "keep this drawing as its
 * source".
 */
import {
  chargeCoercion,
  chargeNames,
  chargePlaces,
  chargeScan,
  CHARS_PER_UNIT,
  CONTAINER_COST,
  drawingBudget,
  EVERYTHING,
  ExprError,
  forgetState,
  isSmall,
  logicalSize,
  MAX_DEPTH,
  NEW_KEY_COST,
  noteChange,
  refuseTextOfFunction,
  refusing,
  spend,
  whileWalking,
  type Budget,
  type Callable,
  type Value,
} from "./budget.js";
import {
  type Definition,
  DrawingSet,
  EmptyPlaces,
  ListIterator,
  markShared,
  noteScope,
  refusedPlaces,
  requireOwn,
  requireResizable,
  Variable,
  type Scope,
} from "./containers.js";
import {
  containerProperty,
  itemsOf,
  makeArray,
  objectFrom,
  ownMethod,
  spreadable,
} from "./methods.js";
import { pow, power } from "./power.js";
import { NUMBER_TEXT_COST, powerSteps, slowSteps } from "./prices.js";
import { drawingRandom } from "./random.js";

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
 * number. Most only read their value and make a new one. Those that change an
 * array in place, or allocate by a count they are given (`push`, `repeat`), are
 * the library's own (methods.ts), which check and charge first. They can be
 * called where they are read and nowhere else (`getProp`). Own data, such as
 * an item, a `length` or `Math.PI`, is read without this list.
 */
const METHODS = {
  array: new Set([
    "at",
    "concat",
    "entries",
    "every",
    "fill",
    "filter",
    "find",
    "findIndex",
    "flat",
    "flatMap",
    "forEach",
    "includes",
    "indexOf",
    "join",
    "keys",
    "lastIndexOf",
    "map",
    "pop",
    "push",
    "reduce",
    "reverse",
    "shift",
    "slice",
    "some",
    "sort",
    "toReversed",
    "toSorted",
    "toString",
    "values",
  ]),
  string: new Set([
    "at",
    "charAt",
    "charCodeAt",
    "endsWith",
    "includes",
    "indexOf",
    "lastIndexOf",
    "padEnd",
    "padStart",
    "repeat",
    "replace",
    "replaceAll",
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
  number: new Set([
    "toExponential",
    "toFixed",
    "toLocaleString",
    "toPrecision",
    "toString",
  ]),
};

/**
 * Brackets, operators and template literals nested deeper than this in one
 * expression are refused while it is parsed: real drawings nest a few levels,
 * and a deeper tree would only exhaust the call stack when it is walked.
 */
const MAX_NESTING = 200;

/**
 * `Array.from` for one drawing: the length is charged to the budget before
 * anything is allocated, so `Array.from({length: 1e9})` is refused at once.
 * The length is read once and that number is the one used: a `length` with its
 * own `valueOf` could otherwise be charged as 1 and allocated as a billion.
 * An endless length is past any budget.
 *
 * With a function, each item is read right before the function gets it, as in
 * JavaScript. The function can change the array or object it is made from, and
 * the calls after that see the change. Only the length of an object stays what
 * it was; an array that grows gives its new items, too.
 *
 * @param budget - The budget every array it makes is charged to.
 * @returns The function. It takes an array, a set, a text (cut into whole
 *   characters) or an object with a `length`, and a function to run on each
 *   item, or none.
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
    const isListLike =
      typeof value === "string" ||
      Array.isArray(value) ||
      value instanceof DrawingSet ||
      value instanceof ListIterator;
    let next: () => { item: Value } | undefined;
    if (isListLike) {
      if (map === undefined) return spreadable(value, budget);
      const items = itemsOf(value, budget);
      next = () => items.next(budget);
      // What the function adds meanwhile is paid for where it is added.
      spend(budget, items.left);
    } else {
      // JavaScript rounds a length down, and takes NaN or a negative one as 0.
      // Reading a property of a number or a true is fine: it is undefined, so
      // 0.
      const length = Math.max(
        0,
        // Not null or undefined, so it has properties, whatever its type.
        Math.trunc(Number((value as { length?: unknown }).length)) || 0,
      );
      spend(budget, length);
      // Only the items up to `length` are read: copying the object would cost
      // all its other properties too. The assertion names what was just asked:
      // an object or simple value whose items, if it has any, are properties
      // named by their position.
      const properties = value as Record<number, Value>;
      if (map === undefined)
        return Array.from({ length }, (_, i) => properties[i]);
      let place = 0;
      next = () => (place < length ? { item: properties[place++] } : undefined);
    }
    if (typeof map !== "function")
      throw new ExprError("Array.from needs a function", "bad-type");
    // `typeof` only shows that it is some Function; every one takes any values
    // here.
    const mapItem = chargedFunction(map as Callable, budget);

    const results: Value[] = [];
    for (let given = next(); given !== undefined; given = next())
      results.push(mapItem(given.item, results.length));
    return results;
  };
}

/**
 * The most characters one constant of `Math` takes with its name, a colon and a
 * comma.
 */
const MATH_ITEM_LENGTH = 32;

/** The most characters the size of a set takes with its name: `"size":10000000,`. */
const SET_SIZE_LENGTH = 16;

/**
 * The most spaces or characters `JSON.stringify` indents by, whatever it is
 * asked for.
 */
const MAX_INDENT = 10;

/**
 * How deep JSON may be nested when a function replaces its values. One that
 * wraps every value would go on until the call stack is full, which is at
 * another depth in every engine.
 */
const MAX_JSON_DEPTH = 500;

/**
 * `JSON.stringify` for one drawing: everything it writes is charged just before
 * it is written, because four things can make its text far longer than its
 * value, or take far longer to write: a replacer that returns the same long
 * text for every item, a long key on an object that appears many times,
 * indentation, which grows with the depth, and a long list of keys, each looked
 * up in every object. Each call costs `NUMBER_TEXT_COST` steps as well, since a
 * method can call it for every item of a list. The text is what `JSON.stringify` itself gives for the
 * same arguments.
 *
 * @param budget - The budget the text is charged to.
 * @returns The function, with the arguments of `JSON.stringify`: a value, a
 *   replacer (a function or a list of keys) and an indent. It gives undefined
 *   for a value JSON cannot hold.
 * @throws {ExprError} From the function it returns: `blocked` for a listed key
 *   an expression may never read, `bad-type` for an `Array(n)` that would be
 *   written before it is filled, `too-deep` past `MAX_JSON_DEPTH`, and
 *   `too-much-work` when the budget runs out.
 */
export function boundedStringify(budget: Budget) {
  return (
    value: Value,
    replacer?: Value,
    space?: Value,
  ): string | undefined => {
    spend(budget, 0, NUMBER_TEXT_COST);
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
     * The value is read from its holder, because the engine hands over what
     * `toJSON` made of it. That shows nothing of a set or an iterator,
     * while the drawing's replacer must get the set itself, to write its items
     * or its size. What the replacer gives back is not asked for a `toJSON`, and
     * the engine writes a set as `{}` by itself, since it has no properties that
     * can be listed.
     *
     * The replacer comes first, as in JavaScript. It can wrap every value in
     * another one without end, so with a replacer there is a limit on the
     * depth. Without one, only the value's own depth counts, and that has an
     * end.
     *
     * @param this - The array or object that holds the value; for the outermost
     *   one an object the engine made for it.
     * @param key - The key or position of the value in its holder; empty for the
     *   outermost.
     * @returns What is written in its place: what the drawing's replacer gave,
     *   or the value.
     */
    function charge(this: object, key: string): Value {
      // Every array and object can be read by name; its type doesn't say so.
      const item = (this as Scope)[key];
      const written =
        typeof replacer === "function"
          ? // Any function will do; what it returns is checked as it is written.
            (replacer as Callable)(key, item)
          : item;
      // The replacer may still make something else of it, such as its length.
      if (written instanceof EmptyPlaces) throw refusedPlaces();
      const depth = (depths.get(this) ?? -1) + 1;
      if (typeof replacer === "function" && depth > MAX_JSON_DEPTH)
        throw new ExprError("JSON nested too deeply", "too-deep");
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
        chargePlaces(budget, replacer.length);
      // The constants of Math are written only when they are listed.
      if (Array.isArray(replacer) && written === DRAWING_MATH)
        spend(budget, MATH_ITEM_LENGTH * replacer.length);
      // So is the size of a set, on a line of its own when there is an indent.
      if (
        Array.isArray(replacer) &&
        replacer.length > 0 &&
        written instanceof DrawingSet
      )
        spend(budget, SET_SIZE_LENGTH + indent * (depth + 1));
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
    const text = whileWalking(budget, EVERYTHING, () =>
      JSON.stringify(value, charge, indentWith),
    );
    // A list of keys only leaves some out, so its text is never longer than what
    // was just charged.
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
 * properties are copied as they are, so they still can't be listed. `pow` is
 * the library's own, which gives the same last digit on every computer, and so
 * is `random`, which gives a definition the same numbers for each drawing.
 */
const DRAWING_MATH: object = Object.freeze(
  Object.defineProperties(
    // A prototype of its own tells it from an object of the drawing's.
    Object.create({}) as object,
    Object.fromEntries(
      MATH_NAMES.map((name) => [
        name,
        name === "pow"
          ? { value: pow }
          : name === "random"
            ? { value: drawingRandom }
            : (Object.getOwnPropertyDescriptor(Math, name) ?? {}),
      ]),
    ),
  ),
);

/**
 * What the chat gives a drawing's code to remember a choice of the reader's. A
 * picture has no reader who could choose, so it shows the first state.
 */
const PAGE_STATE = Object.freeze({
  /**
   * A state and the function that changes it.
   *
   * @param initial - The first value, or a function that gives it.
   * @returns The first value, and a function that does nothing.
   */
  useState: (initial: Value): Value[] => [
    // Any function will do; the evaluator made or allowed it.
    typeof initial === "function" ? (initial as Callable)() : initial,
    ignoreChange,
  ],

  /**
   * A value that the page works out again only when something else changes.
   *
   * @param make - The function that gives the value.
   * @returns The value.
   */
  useMemo: (make: Value): Value => {
    if (typeof make !== "function")
      throw new ExprError("useMemo needs a function", "bad-type");
    return (make as Callable)();
  },
});

/**
 * The function that would change a state.
 *
 * @returns Nothing.
 */
function ignoreChange(): undefined {
  return undefined;
}

/** What is left of `Object`, besides `fromEntries`, which charges a budget. */
const OBJECT_FUNCTIONS = {
  keys: Object.keys,
  values: Object.values,
  entries: Object.entries,
};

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
  DIL: PAGE_STATE,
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
    OBJECT_FUNCTIONS,
    PAGE_STATE,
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
 * The safe globals with the `Array.from`, `Object.fromEntries` and
 * `JSON.stringify` that are charged to this drawing's budget.
 *
 * They are made once for each budget and kept as long as it lives, because
 * every name an expression reads may be looked up here. They are frozen, so
 * that no drawing can change them.
 *
 * @param budget - The drawing's budget.
 * @returns The same frozen object each time it is asked with one budget.
 */
function globalsFor(budget: Budget): Scope {
  let globals = GLOBALS.get(budget);
  if (!globals) {
    const json = {
      stringify: boundedStringify(budget),
      // What JavaScript shows when JSON itself becomes text: `[object JSON]`.
      [Symbol.toStringTag]: "JSON",
    };
    globals = Object.freeze({
      ...SAFE_GLOBALS,
      Array: Object.freeze({ from: boundedFrom(budget), ...ARRAY_FUNCTIONS }),
      Object: Object.freeze({
        ...OBJECT_FUNCTIONS,
        /**
         * `Object.fromEntries`, charged to this budget. The engine's own would
         * set `__proto__`.
         *
         * @param entries - Pairs of a name and a value.
         * @returns The object.
         */
        fromEntries: (entries: Value) => objectFrom(entries, budget, refuseKey),
      }),
      JSON: Object.freeze(json),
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
type Token = (
  | { t: "num"; v: number }
  | { t: "str"; v: string }
  | { t: "id"; v: string }
  | { t: "tpl"; quasis: string[]; exprs: string[] }
  | { t: "p"; v: string }
  | { t: "eof" }
) & {
  /** Whether a line ended before it, where a statement may end without `;`. */
  isOnNewLine?: boolean;
};

/**
 * Every operator and bracket the parser knows. Longer ones come first, because
 * the tokenizer takes the first one the text starts with: `===` must be tried
 * before `==` and `=`, `...` before `.`, `?.` before `?`.
 */
const PUNCT = [
  "===",
  "!==",
  "...",
  "**=",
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
  "+=",
  "-=",
  "*=",
  "/=",
  "%=",
  "=",
  ";",
  "&",
  "|",
  "^",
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

/** The signs that give a variable a value, each with its operator, if any. */
const ASSIGNMENTS = new Map([
  ["=", ""],
  ["+=", "+"],
  ["-=", "-"],
  ["*=", "*"],
  ["/=", "/"],
  ["%=", "%"],
  ["**=", "**"],
]);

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
    "let new null return super switch this throw true try typeof var void while with"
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
 * Index of the bracket that closes the one at `open`, of any kind, skipping
 * strings, template literals and comments.
 *
 * @param src - The source.
 * @param open - Where the opening bracket is.
 * @returns The index of the closing one, or -1 when there is none.
 * @throws {ExprError} With `syntax` for a string, comment or template literal
 *   that never ends.
 */
export function closingBracket(src: string, open: number): number {
  let depth = 0;
  for (let i = open; i < src.length; i++) {
    const c = src.charAt(i);
    if (c === '"' || c === "'") i = skipString(src, i, c);
    else if (c === "`") i = skipTemplate(src, i, 0);
    else if (c === "/") i = Math.max(i, skipComment(src, i) - 1);
    else if ("([{".includes(c)) depth++;
    else if (")]}".includes(c) && --depth === 0) return i;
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
  let isOnNewLine = false;

  /**
   * Adds a token, noting whether a line ended before it.
   *
   * @param token - The token.
   */
  const add = (token: Token) => {
    out.push(isOnNewLine ? { ...token, isOnNewLine } : token);
    isOnNewLine = false;
  };
  while (i < src.length) {
    const c = src.charAt(i);
    const rest = src.slice(i);
    if (/\s/.test(c)) {
      isOnNewLine ||= LINE_BREAK.test(c);
      i++;
      continue;
    }
    const afterComment = skipComment(src, i);
    if (afterComment > i) {
      isOnNewLine ||= LINE_BREAK.test(src.slice(i, afterComment));
      i = afterComment;
      continue;
    }
    // A dot starts a number only when a digit follows it (`.5`); otherwise it
    // is member access.
    const num = NUMBER.exec(rest);
    if (num && /[0-9.]/.test(c)) {
      if (LEADING_ZERO.test(num[0]))
        throw new ExprError("A number starts with a zero", "syntax");
      add({ t: "num", v: Number(num[0]) });
      i += num[0].length;
      continue;
    }
    const id = IDENTIFIER.exec(rest);
    if (id) {
      add({ t: "id", v: id[0] });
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
      add({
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
      add({ t: "tpl", quasis, exprs });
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
    add({ t: "p", v: p });
    i += p.length;
  }
  add({ t: "eof" });
  return out;
}

// ---------- syntax tree ----------

/**
 * What a declaration, a parameter or a loop gives its value to: one name, or a
 * pattern that takes an array (`[a, , b]`) or an object (`{a, b: c}`) apart. A
 * hole in a list is null.
 */
export type Pattern =
  | string
  | { type: "list"; items: (Element | null)[]; rest: Pattern | null }
  | { type: "props"; props: [string, Element][] };

/** One place of a pattern, and what it gets when there is no value for it. */
interface Element {
  /** The name or the pattern inside. */
  target: Pattern;

  /** The expression after its `=`, or null. */
  fallback: Node | null;
}

/** What a function has between its parentheses. */
interface Parameters {
  /** The parameters in order. */
  items: Element[];

  /** What the arguments past them go to, `...rest`, or null. */
  rest: Pattern | null;

  /** Every name they define. */
  names: string[];

  /** Whether one has a fallback, which may ask for a later one too early. */
  hasFallbacks: boolean;

  /** Whether a function in a fallback could keep the names around it. */
  hasFunctions: boolean;
}

/** A name that a block defines for everything in it. */
interface Declared {
  /** The name. */
  name: string;

  /** Whether it is a `const`. */
  isConstant: boolean;
}

/**
 * Statements in braces, with what they define. The functions come first, as
 * JavaScript lets a drawing call one that is written further down.
 */
interface Block {
  /** Tells it from the other statements. */
  type: "block";

  /** What it defines, the functions' names included. */
  names: Declared[];

  /** Each function that is a statement of it, with its name. */
  functions: [string, Node][];

  /** The other statements, in the order they are written. */
  body: Statement[];
}

/** A `const` or `let`: each pattern with its value, null for none. */
interface Declaration {
  /** Tells it from the other statements. */
  type: "declare";

  /** The patterns, in the order they get their values. */
  parts: [Pattern, Node | null][];
}

/** One statement of a function's body. */
type Statement =
  | Block
  | Declaration
  | { type: "do"; exprs: Node[] }
  | { type: "if"; cond: Node; then: Statement; otherwise: Statement | null }
  | {
      type: "for";
      names: Declared[];
      start: Declaration | null;
      test: Node | null;
      update: Node[];
      body: Statement;
      /** Whether a function in it could keep a round's variables. */
      hasFunctions: boolean;
    }
  | {
      type: "forOf";
      names: Declared[];
      pattern: Pattern;
      list: Node;
      body: Statement;
    }
  | { type: "return"; value: Node | null }
  | { type: "break" }
  | { type: "continue" };

/** What an assignment can change: a variable, an item or a property. */
type Target = Node & { type: "id" | "member" };

/**
 * A node of the syntax tree: a literal, a name, a template literal, an array or
 * object literal, a spread (`...x`, only inside an array, an object or a call),
 * a unary or binary operation, a ternary (`cond ? a : b`), member access
 * (`a.b`, `a[b]`, `a?.b`), a call, a function, `new Set(…)`, or an optional
 * chain in parentheses. Those matter only there: `(a?.b).c` reads `c` even when
 * `a` is null. The last three change something, and are only read inside a
 * function's braces.
 */
type Node =
  | { type: "lit"; v: Value }
  | { type: "id"; name: string }
  | { type: "tpl"; quasis: string[]; exprs: Node[] }
  | { type: "array"; items: Node[] }
  | { type: "object"; props: [string | null, Node][] }
  | { type: "spread"; arg: Node }
  | { type: "un"; op: string; arg: Node }
  | { type: "bin"; op: string; left: Node; right: Node }
  | { type: "cond"; cond: Node; a: Node; b: Node }
  | { type: "member"; obj: Node; prop: Node; optional: boolean }
  | { type: "call"; callee: Node; args: Node[]; optional: boolean }
  | {
      type: "function";
      /** Its own name, by which it can call itself. */
      name: string | null;
      params: Parameters;
      /**
       * Whether its body is an expression with something in it that may change
       * a parameter. False for one with statements, whose parameters can always
       * be changed.
       */
      changesParams: boolean;
      body: Node | Block;
    }
  | { type: "set"; items: Node | null }
  | { type: "group"; chain: Node & { type: "member" | "call" } }
  | { type: "assign"; op: string; target: Target; value: Node }
  | { type: "step"; by: number; isPrefix: boolean; target: Target }
  | { type: "delete"; target: Node & { type: "member" } };

/**
 * The names a pattern defines, in order.
 *
 * @param pattern - The pattern.
 * @returns The names. One that is there twice is listed twice.
 */
function namesIn(pattern: Pattern): string[] {
  if (typeof pattern === "string") return [pattern];
  if (pattern.type === "props")
    return pattern.props.flatMap(([, { target }]) => namesIn(target));
  return [
    ...pattern.items.flatMap((item) => (item ? namesIn(item.target) : [])),
    ...(pattern.rest === null ? [] : namesIn(pattern.rest)),
  ];
}

/**
 * Whether a pattern has a fallback in it.
 *
 * A pattern without one needs no variables in a call, since nothing in it can
 * ask for another name before its turn.
 *
 * @param pattern - The pattern.
 * @returns True for `[a = 1]`, also when it is further inside.
 */
function hasFallback(pattern: Pattern): boolean {
  if (typeof pattern === "string") return false;
  const elements =
    pattern.type === "props"
      ? pattern.props.map(([, element]) => element)
      : pattern.items.filter((element) => element !== null);
  return (
    elements.some(
      ({ target, fallback }) => fallback !== null || hasFallback(target),
    ) ||
    (pattern.type === "list" &&
      pattern.rest !== null &&
      hasFallback(pattern.rest))
  );
}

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
 * tighter, so `1 + 2 * 3` is `1 + (2 * 3)`. The gap is where JavaScript has the
 * shifts, which the drawings do not use.
 */
const BINARY: Record<string, number> = {
  "??": 1,
  "||": 2,
  "&&": 3,
  "|": 4,
  "^": 5,
  "&": 6,
  "==": 7,
  "!=": 7,
  "===": 7,
  "!==": 7,
  "<": 8,
  ">": 8,
  "<=": 8,
  ">=": 8,
  "+": 10,
  "-": 10,
  "*": 11,
  "/": 11,
  "%": 11,
  "**": 12,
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
 * @param isInBody - Whether it stands in the braces of a function, where it may
 *   change something.
 * @param changes - Where to note the variables it changes. Only the `${…}` of a
 *   template literal is given one, that of the source around it.
 * @returns The tree, which `evaluate` runs.
 * @throws {ExprError} With `syntax` or `bad-escape` for a source outside the
 *   supported language, `too-deep` past `MAX_NESTING`, or `too-much-work` when
 *   the budget runs out.
 */
export const parseExpr = (
  src: string,
  budget: Budget,
  isInBody = false,
  changes: Changes = { count: 0, last: new Map() },
): Node =>
  parseSource(src, budget, (parser) => parser.expression(isInBody), changes);

/**
 * The statements of a `{@body}` line: one or more `const`, `let` or function
 * declarations.
 *
 * @param src - What follows the word `@body`.
 * @param budget - What reading it is charged to.
 * @returns A block that defines the names, for `runDefinition`.
 * @throws {ExprError} As `parseExpr` does, and with `syntax` for any other
 *   statement.
 */
export const parseDefinition = (src: string, budget: Budget): Block =>
  parseSource(src, budget, (parser) => parser.definition());

/**
 * What a loop of the template gives each item to: a name, or a pattern such as
 * `{x, y}` or `[key, value]`.
 *
 * @param src - What follows the `as`, up to the index.
 * @param budget - What reading it is charged to.
 * @returns The pattern, for `bindItem`, with the names in it.
 * @throws {ExprError} As `parseExpr` does.
 */
export function parsePattern(
  src: string,
  budget: Budget,
): { pattern: Pattern; names: string[] } {
  const pattern = parseSource(src, budget, (parser) => parser.pattern());
  return { pattern, names: namesIn(pattern) };
}

/**
 * Parses a whole source with one of the parser's rules, one nesting level
 * deeper than what is being parsed now.
 *
 * @param src - The source, whose length is charged first.
 * @param budget - The drawing's budget.
 * @param read - Which rule to use.
 * @param changes - Where to note the variables it changes.
 * @returns What the rule returned.
 * @throws {ExprError} As `parseExpr` does.
 */
function parseSource<T>(
  src: string,
  budget: Budget,
  read: (parser: ReturnType<typeof parserOf>) => T,
  changes: Changes = { count: 0, last: new Map() },
): T {
  spend(budget, src.length);
  return deeper(() => {
    const parser = parserOf(tokenize(src), budget, changes);
    const result = read(parser);
    parser.end();
    return result;
  });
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
 * The parser calls itself for each level, so thousands of brackets would fill
 * JavaScript's stack, and at a depth that depends on the engine. A fixed limit
 * refuses the same source everywhere.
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
 * Which variables the source read so far changes, by `=`, `+=`, `++` and the
 * like. An arrow function asks it whether its body changed one of its
 * parameters: it remembers the count before the body, and looks whether the
 * name was changed after that. So the answer takes one look for each parameter,
 * however long the body is and however many functions are inside each other.
 */
interface Changes {
  /** How many changes were read. */
  count: number;

  /** For each name, which of those was the last one of it, from 1. */
  last: Map<string, number>;
}

/**
 * The rules that build a syntax tree from tokens (see `parseExpr`).
 *
 * It is a function for each kind of thing in the language, from a statement
 * down to a single value, and each reads its part and calls the ones for what
 * it holds. They share one place in the tokens, which only moves on; the few
 * that have to look ahead go back to where they were.
 *
 * @param toks - The tokens, ending with `eof`.
 * @param budget - The drawing's budget, for the template literals among them.
 * @param changes - Where to note the variables it changes, shared with the
 *   template literals among the tokens.
 * @returns The rules a source can start with, and `end`, which checks that
 *   nothing is left. Each throws an `ExprError` as `parseExpr` does.
 */
function parserOf(toks: Token[], budget: Budget, changes: Changes) {
  /** Index of the next token to read. */
  let k = 0;

  /**
   * Whether what is read stands in the braces of a function. Only there may it
   * change something: a picture's own expressions have no order to rely on.
   */
  let isInBody = false;

  /** How many loops of the function being read are around the statement. */
  let loops = 0;

  /** How many functions have been read so far. */
  let functionCount = 0;

  /** What the block being read defines. */
  let declared: Declared[] = [];

  /** The functions declared in the block being read. */
  let functions: [string, Node][] = [];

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
   * Whether the next token is this word.
   *
   * @param word - A word of the language, such as `const`.
   * @param offset - How many places ahead; 0 is the next token.
   * @returns False for a text that says the same.
   */
  const isWord = (word: string, offset = 0) => {
    const tok = peek(offset);
    return tok.t === "id" && tok.v === word;
  };

  /**
   * Reads the punctuation `v` when it comes next.
   *
   * @param v - An operator or bracket.
   * @returns Whether it did.
   */
  const skip = (v: string) => {
    const isNext = isP(v);
    if (isNext) next();
    return isNext;
  };

  /**
   * Any expression: an arrow function, or else a ternary and everything below
   * it, or an assignment inside a function's braces.
   *
   * @returns The tree of the longest expression that starts at the next token.
   */
  const expression = (): Node =>
    deeper(() => {
      if (isArrow()) return arrow();
      const left = ternary();
      const tok = peek();
      const op = tok.t === "p" ? ASSIGNMENTS.get(tok.v) : undefined;
      if (op === undefined || !isInBody) return left;
      next();
      return {
        type: "assign",
        op,
        target: changeable(left),
        value: expression(),
      };
    });

  /**
   * The left side of an assignment. A variable is noted in `changes`, whoever
   * it belongs to: a name that means another variable there costs an arrow
   * function around it a little time and changes nothing else.
   *
   * @param node - What was read there.
   * @returns The same node.
   * @throws {ExprError} With `syntax` when it is nothing that can be changed.
   */
  function changeable(node: Node): Target {
    if (node.type === "id") changes.last.set(node.name, ++changes.count);
    if (
      node.type === "id" ||
      (node.type === "member" && !isOptionalChain(node))
    )
      return node;
    throw new ExprError("This cannot be assigned to", "syntax");
  }

  /**
   * Whether an arrow function comes next, `x => …` or `(a, b) => …`. `(a, b)`
   * alone is not one, so this looks past the closing parenthesis.
   *
   * @returns Whether a `=>` follows the name or the parentheses.
   */
  function isArrow(): boolean {
    if (peek().t === "id") return isP("=>", 1);
    return isP("(") && isP("=>", (closings()[k] ?? k) + 1 - k);
  }

  /** Where the bracket that opens at each token closes; made when needed. */
  let closingOf: number[] | undefined;

  /**
   * Where each bracket closes, found in one pass over all tokens. Looking ahead
   * from every `(` would go over a long source once per level.
   *
   * @returns The position of the closing bracket, at that of the opening one.
   */
  function closings(): number[] {
    if (closingOf) return closingOf;
    closingOf = [];
    const open: number[] = [];
    for (const [place, tok] of toks.entries()) {
      if (tok.t !== "p") continue;
      if ("([{".includes(tok.v)) open.push(place);
      else if (")]}".includes(tok.v)) closingOf[open.pop() ?? place] = place;
    }
    return closingOf;
  }

  /**
   * An arrow function.
   *
   * Whether one comes next was already found out by looking for the `=>` after
   * its brackets. Braces after the arrow are always a body, never an object, as
   * in JavaScript.
   *
   * A body without braces can still change a parameter, in a function with
   * statements inside it, as in `x => list.map(() => { return x++ })`, or when
   * the arrow itself stands in such a function. Whether it does is noted for
   * the evaluator, which then makes the parameters variables. It doesn't do that
   * for every arrow function, because most run once for each item and a plain
   * value is faster.
   *
   * @returns The function's node.
   * @throws {ExprError} With `syntax` for a parameter this does not support.
   */
  function arrow(): Node {
    let params: Parameters;
    if (isP("(")) params = parameters();
    else {
      const name = newName();
      params = {
        items: [{ target: name, fallback: null }],
        rest: null,
        names: [name],
        hasFallbacks: false,
        hasFunctions: false,
      };
    }
    expect("=>");
    functionCount++;
    if (isP("{")) {
      const body = functionBody(params);
      return {
        type: "function",
        name: null,
        params,
        changesParams: false,
        body,
      };
    }
    const before = changes.count;
    const body = expression();
    const changesParams = params.names.some(
      (name) => (changes.last.get(name) ?? 0) > before,
    );
    return { type: "function", name: null, params, changesParams, body };
  }

  /**
   * What stands between the parentheses of a function, and they themselves.
   *
   * They are read as the places of a list pattern, which has the same form. Two
   * things are noted for the evaluator: whether a fallback is among them, and
   * whether a fallback holds a function. Only then does a call need variables
   * or a second scope, which cost time.
   *
   * @returns The parameters. When a name is there twice, the last one counts.
   */
  function parameters(): Parameters {
    expect("(");
    const functionsBefore = functionCount;
    const { items, rest } = elements(")");
    const plain = items.map((item) => {
      if (!item) throw new ExprError("Expected a parameter", "syntax");
      return item;
    });
    const pattern: Pattern = { type: "list", items, rest };
    return {
      items: plain,
      rest,
      names: namesIn(pattern),
      hasFallbacks: hasFallback(pattern),
      hasFunctions: functionCount > functionsBefore,
    };
  }

  /**
   * The places of a list pattern or the parameters of a function.
   *
   * Nothing between two commas is a hole, which skips an item. A `...rest` must
   * be the last place.
   *
   * @param close - The bracket that ends them, which is read too.
   * @returns The places, null for a hole, and what the rest goes to.
   */
  function elements(close: string): {
    items: (Element | null)[];
    rest: Pattern | null;
  } {
    const items: (Element | null)[] = [];
    while (!skip(close)) {
      if (skip("...")) {
        const rest = pattern();
        // Nothing may come after it, not even a comma.
        expect(close);
        return { items, rest };
      }
      items.push(isP(",") ? null : element());
      if (!skip(",") && !isP(close))
        throw new ExprError(`Expected , or ${close}`, "syntax");
    }
    return { items, rest: null };
  }

  /**
   * One place of a pattern: what the value goes to, and perhaps a `= value` for
   * when there is none.
   *
   * @returns The place.
   */
  function element(): Element {
    const target = pattern();
    return { target, fallback: skip("=") ? expression() : null };
  }

  /**
   * A name, or a pattern in brackets or braces.
   *
   * In braces a property is written `key: target` or, when the target has the
   * same name, just `key`. Either can have a fallback; a `...rest` there is
   * refused. A pattern can hold others, so each counts as a level of nesting.
   *
   * @returns The pattern.
   * @throws {ExprError} With `syntax` for anything else.
   */
  const pattern = (): Pattern =>
    deeper(() => {
      if (skip("[")) return { type: "list", ...elements("]") };
      if (!skip("{")) return newName();
      const props: [string, Element][] = [];
      while (!skip("}")) {
        const key = next();
        if (key.t !== "id" && key.t !== "str" && key.t !== "num")
          throw new ExprError("Expected a property name", "syntax");
        const name = String(key.v);
        if (skip(":")) props.push([name, element()]);
        else if (key.t === "id" && canNameValue(name))
          props.push([
            name,
            { target: name, fallback: skip("=") ? expression() : null },
          ]);
        else throw new ExprError("Expected :", "syntax");
        if (!skip(",") && !isP("}"))
          throw new ExprError("Expected , or }", "syntax");
      }
      return { type: "props", props };
    });

  /**
   * A name that is given a value.
   *
   * @returns The name.
   * @throws {ExprError} With `syntax` for anything else, or a word JavaScript
   *   keeps for itself.
   */
  function newName(): string {
    const tok = next();
    if (tok.t !== "id" || !canNameValue(tok.v))
      throw new ExprError("Expected a name for a value", "syntax");
    return tok.v;
  }

  /**
   * A function written with its keyword, after that word: `function (a) {…}`.
   *
   * @returns The function's node, with its name when it has one.
   */
  function keywordFunction(): Node & { type: "function" } {
    const name = isP("(") ? null : newName();
    const params = parameters();
    functionCount++;
    const body = functionBody(params);
    return { type: "function", name, params, changesParams: false, body };
  }

  /**
   * The statements of a function, with their braces.
   *
   * @param params - Its parameters, whose names the body may not define again.
   * @returns The block.
   */
  function functionBody(params: Parameters): Block {
    const outside = { isInBody, loops };
    isInBody = true;
    loops = 0;
    const body = block(new Set(params.names));
    ({ isInBody, loops } = outside);
    return body;
  }

  /**
   * Statements in braces.
   *
   * @param taken - Names that may not be defined in it.
   * @returns The block.
   * @throws {ExprError} With `syntax` for a statement this does not support.
   */
  const block = (taken: ReadonlySet<string> = new Set()): Block =>
    deeper(() => {
      expect("{");
      return blockUntil(() => skip("}"), taken);
    });

  /**
   * Statements up to an end.
   *
   * A block has its own list of names and functions. The lists of the block
   * around it are put aside while it is read, and come back at its end.
   *
   * @param isAtEnd - Says whether the end comes next, and reads it.
   * @param taken - Names that may not be defined in them.
   * @returns The block.
   * @throws {ExprError} With `syntax` for a name that is defined twice.
   */
  function blockUntil(
    isAtEnd: () => boolean,
    taken: ReadonlySet<string>,
  ): Block {
    const outside = { declared, functions };
    declared = [];
    functions = [];
    const body: Statement[] = [];
    while (!isAtEnd()) {
      const read = statement();
      if (read) body.push(read);
    }
    const made: Block = { type: "block", names: declared, functions, body };
    requireDistinct(declared, taken);
    ({ declared, functions } = outside);
    return made;
  }

  /**
   * Refuses names that are defined twice, as JavaScript does.
   *
   * In a function's body the parameters are taken too, so `x => { const x = 1
   * }` is refused.
   *
   * @param names - What a block or loop defines.
   * @param taken - Names it may not define either.
   * @throws {ExprError} With `syntax`.
   */
  function requireDistinct(
    names: Declared[],
    taken: ReadonlySet<string> = new Set(),
  ): void {
    const seen = new Set(taken);
    for (const { name } of names) {
      if (seen.has(name))
        throw new ExprError(`${name} is defined twice`, "syntax");
      seen.add(name);
    }
  }

  /**
   * One statement.
   *
   * @returns The statement, or null for one that does nothing where it stands:
   *   an empty one, or a function, which the block remembers.
   * @throws {ExprError} With `syntax` for one this does not support.
   */
  const statement = (): Statement | null => deeper(statementAt);

  /**
   * `statement` at the current nesting level.
   *
   * The first word or mark decides which kind it is, and anything else is a
   * list of expressions. `break` and `continue` need a loop around them in the
   * same function, and a function here needs a name.
   *
   * @returns The statement or null.
   */
  function statementAt(): Statement | null {
    if (skip(";")) return null;
    if (isP("{")) return block();
    if (isWord("function")) {
      next();
      const made = keywordFunction();
      if (made.name === null)
        throw new ExprError("A function here needs a name", "syntax");
      declared.push({ name: made.name, isConstant: false });
      functions.push([made.name, { ...made, name: null }]);
      return null;
    }
    if (startsDeclaration()) {
      const { made, names } = declaration();
      // One at a time: a spread into push() fills the stack for a long list.
      for (const name of names) declared.push(name);
      endStatement();
      return made;
    }
    if (isWord("if")) {
      next();
      const cond = inParens(expression);
      const then = single();
      const hasOther = isWord("else");
      if (hasOther) next();
      return { type: "if", cond, then, otherwise: hasOther ? single() : null };
    }
    if (isWord("for") || isWord("while")) return loop();
    if (isWord("return")) {
      next();
      const hasValue =
        !isP(";") && !isP("}") && peek().t !== "eof" && !peek().isOnNewLine;
      const value = hasValue ? expression() : null;
      endStatement();
      return { type: "return", value };
    }
    if (isWord("break") || isWord("continue")) {
      if (loops === 0) throw new ExprError("There is no loop here", "syntax");
      const type = isWord("break") ? "break" : "continue";
      next();
      endStatement();
      return { type };
    }
    const exprs = expressions();
    endStatement();
    return { type: "do", exprs };
  }

  /**
   * The end of a statement: a `;`, or a place where JavaScript needs none.
   *
   * @throws {ExprError} With `syntax` when the statement goes on.
   */
  function endStatement(): void {
    if (skip(";") || isP("}") || peek().t === "eof" || peek().isOnNewLine)
      return;
    throw new ExprError("Expected ;", "syntax");
  }

  /**
   * Expressions with commas between them, run one after another.
   *
   * @returns At least one.
   */
  function expressions(): Node[] {
    const exprs = [expression()];
    while (skip(",")) exprs.push(expression());
    return exprs;
  }

  /**
   * Something in parentheses.
   *
   * @param read - Reads what is inside.
   * @returns What `read` returned.
   */
  function inParens<T>(read: () => T): T {
    expect("(");
    const inside = read();
    expect(")");
    return inside;
  }

  /**
   * The one statement an `if` or a loop governs.
   *
   * @returns The statement; an empty block for an empty one.
   * @throws {ExprError} With `syntax` for a declaration, which only a block may
   *   hold.
   */
  function single(): Statement {
    if (startsDeclaration() || isWord("function"))
      throw new ExprError("A declaration here needs braces", "syntax");
    return statement() ?? { type: "block", names: [], functions: [], body: [] };
  }

  /**
   * Whether a `const` or `let` comes next.
   *
   * @returns Whether it does.
   */
  const startsDeclaration = () => isWord("const") || isWord("let");

  /**
   * `const a = 1, [b, c] = d`, without the `;`.
   *
   * A pattern and a `const` need a value; a plain `let` starts as undefined
   * without one.
   *
   * @returns The statement and the names it defines.
   * @throws {ExprError} With `syntax` for a `const` or a pattern without a
   *   value.
   */
  function declaration(): { made: Declaration; names: Declared[] } {
    const isConstant = isWord("const");
    next();
    const parts: [Pattern, Node | null][] = [];
    do {
      const target = pattern();
      const value = skip("=") ? expression() : null;
      if (value === null && (isConstant || typeof target !== "string"))
        throw new ExprError("A constant needs a value", "syntax");
      parts.push([target, value]);
    } while (skip(","));
    return {
      made: { type: "declare", parts },
      names: parts.flatMap(([target]) =>
        namesIn(target).map((name) => ({ name, isConstant })),
      ),
    };
  }

  /**
   * A `for` or `while` loop.
   *
   * What stands in the parentheses decides between two kinds. A `const` or
   * `let` followed by `of` goes over a list; when no `of` follows, reading
   * starts again from the declaration, for the kind with two `;`. Expressions
   * in place of a declaration run once before the loop, so they become a
   * statement of their own in front of it.
   *
   * Whether the loop holds a function is noted, since only then does each round
   * need variables of its own.
   *
   * @returns The statement. A `while` is a `for` with only a test.
   * @throws {ExprError} With `syntax` for `for (… in …)` and for a loop over a
   *   list that declares nothing.
   */
  function loop(): Statement {
    const functionsBefore = functionCount;

    /**
     * Reads what the loop repeats.
     *
     * @returns The statement.
     */
    const body = (): Statement => {
      loops++;
      const repeated = single();
      loops--;
      return repeated;
    };
    const isWhile = isWord("while");
    next();
    if (isWhile)
      return {
        type: "for",
        names: [],
        start: null,
        test: inParens(expression),
        update: [],
        body: body(),
        hasFunctions: false,
      };

    expect("(");
    if (startsDeclaration()) {
      const before = k;
      const isConstant = isWord("const");
      next();
      const target = pattern();
      if (isWord("of")) {
        next();
        const names = namesIn(target).map((name) => ({ name, isConstant }));
        requireDistinct(names);
        const list = expression();
        expect(")");
        return { type: "forOf", names, pattern: target, list, body: body() };
      }
      k = before;
    }
    let start: Declaration | null = null;
    let names: Declared[] = [];
    let first: Node[] = [];
    if (startsDeclaration()) ({ made: start, names } = declaration());
    else if (!isP(";")) first = expressions();
    requireDistinct(names);
    expect(";");
    const test = isP(";") ? null : expression();
    expect(";");
    const update = isP(")") ? [] : expressions();
    expect(")");
    const repeated: Statement = {
      type: "for",
      names,
      start,
      test,
      update,
      body: body(),
      hasFunctions: functionCount > functionsBefore,
    };
    if (first.length === 0) return repeated;
    return {
      type: "block",
      names: [],
      functions: [],
      body: [{ type: "do", exprs: first }, repeated],
    };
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
   * A minus right before a power applies to its result, so `-a ** b` is `-(a **
   * b)`, as in mathematics. JavaScript refuses it. Two signs, any other sign,
   * and a sign in an exponent that has a `**` of its own are still refused.
   *
   * @param minPrec - The precedence, from `BINARY`, of the loosest operator to
   *   take; 0 takes them all.
   * @param isExponent - Whether this is what stands after a `**`.
   * @returns The tree of the chain, or of its first operand when no such
   *   operator follows.
   * @throws {ExprError} With `syntax` for `!a ** b` or `a ?? b || c`, which
   *   JavaScript refuses without parentheses.
   */
  function binary(minPrec: number, isExponent = false): Node {
    const startsWithSign = isUnaryOperator(peek());
    const isPlainMinus = isP("-") && !isUnaryOperator(peek(1));
    let left = unary();
    for (;;) {
      const tok = peek();
      const prec = tok.t === "p" ? BINARY[tok.v] : undefined;
      if (tok.t !== "p" || prec === undefined || prec < minPrec) return left;
      // JavaScript wants `(-a) ** b` or `-(a ** b)`, as it can't tell which is
      // meant. For one minus we take the second, as mathematics does: ChatGPT
      // writes `Math.exp(-x ** 2)` for a bell curve.
      if (tok.v === "**" && startsWithSign && left.type === "un") {
        if (!isPlainMinus || isExponent)
          throw new ExprError("A sign before ** needs parentheses", "syntax");
        next();
        const power = binary(prec, true);
        const arg: Node = {
          type: "bin",
          op: "**",
          left: left.arg,
          right: power,
        };
        left = { type: "un", op: "-", arg };
        continue;
      }
      next();
      // ** is right-associative, the rest left-associative
      const right =
        tok.v === "**" ? binary(prec, true) : binary(prec + 1, false);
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
   * `++`, `--` and `delete` change something, so they are read only in the body
   * of a function; what they stand before or after must be a variable or a
   * property. A `++` on a new line belongs to the next statement, as in
   * JavaScript.
   *
   * @returns The operand's tree.
   */
  function unaryAt(): Node {
    const tok = peek();
    if ((tok.t === "p" || tok.t === "id") && isUnaryOperator(tok)) {
      next();
      return { type: "un", op: tok.v, arg: unary() };
    }
    if (!isInBody) return postfix(primary());
    if (isP("++") || isP("--")) {
      const by = isP("++") ? 1 : -1;
      next();
      return { type: "step", by, isPrefix: true, target: changeable(unary()) };
    }
    if (isWord("delete")) {
      next();
      const target = changeable(unary());
      if (target.type !== "member")
        throw new ExprError("Only a property can be deleted", "syntax");
      return { type: "delete", target };
    }
    const operand = postfix(primary());
    if (!(isP("++") || isP("--")) || peek().isOnNewLine) return operand;
    const by = isP("++") ? 1 : -1;
    next();
    return { type: "step", by, isPrefix: false, target: changeable(operand) };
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
          exprs: tok.exprs.map((expr) => {
            // A function in it is read by another parser, which doesn't count
            // here.
            if (/=>|function/.test(expr)) functionCount++;
            return parseExpr(expr, budget, isInBody, changes);
          }),
        };
      case "id":
        if (tok.v === "true") return { type: "lit", v: true };
        if (tok.v === "false") return { type: "lit", v: false };
        if (tok.v === "null") return { type: "lit", v: null };
        if (tok.v === "function") return keywordFunction();
        if (tok.v === "new") return newSet();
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
          const props: [string | null, Node][] = [];
          while (!isP("}")) {
            if (skip("...")) {
              props.push([null, expression()]);
              if (!skip(",") && !isP("}"))
                throw new ExprError("Expected , or }", "syntax");
              continue;
            }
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

  /**
   * `new Set(…)`, after the `new`. Nothing else can be constructed.
   *
   * @returns The node.
   * @throws {ExprError} With `syntax` for any other class.
   */
  function newSet(): Node {
    if (!isWord("Set") || !isP("(", 1))
      throw new ExprError("Only a Set can be made with new", "syntax");
    next();
    next();
    const [items = null, ...others] = list(")");
    if (items?.type === "spread" || others.length > 0)
      throw new ExprError("A Set takes one list", "syntax");
    return { type: "set", items };
  }

  return {
    /**
     * One expression.
     *
     * @param isWithinBody - Whether it may change something.
     * @returns Its tree.
     */
    expression: (isWithinBody: boolean) => {
      isInBody = isWithinBody;
      return expression();
    },

    /** A pattern, as after the `as` of an `#each`. */
    pattern,

    /**
     * Declarations and nothing else.
     *
     * @returns A block with them.
     * @throws {ExprError} With `syntax` for any other statement, or for none.
     */
    definition: (): Block => {
      const made = blockUntil(() => peek().t === "eof", new Set());
      if (
        made.names.length === 0 ||
        made.body.some(({ type }) => type !== "declare")
      )
        throw new ExprError("Expected a const and its value", "syntax");
      return made;
    },

    /**
     * Checks that everything was read, so that `a b` is refused rather than
     * read as `a`.
     *
     * @throws {ExprError} With `syntax` when something is left.
     */
    end: () => {
      if (peek().t !== "eof")
        throw new ExprError("Unexpected text after the expression", "syntax");
    },
  };
}

// ---------- evaluation ----------

/** Finds what a name stands for outside the expression, or undefined. */
export type Resolver = (name: string) => Definition | undefined;

/** The definitions that the code running now can see. */
interface Visible {
  /** Finds one by its name. */
  find: Resolver;
}

/** Those of each drawing, by its budget. */
const VISIBLE = new WeakMap<Budget, Visible>();

/**
 * The definitions a drawing can see at this moment, made when first asked for.
 *
 * There is one object for each budget, and its `find` changes: a function and a
 * definition put the one of the place where they are written there while they
 * run, and the one before back afterwards.
 *
 * @param budget - The drawing's budget.
 * @returns The same object each time.
 */
function visibleTo(budget: Budget): Visible {
  let visible = VISIBLE.get(budget);
  if (!visible) VISIBLE.set(budget, (visible = { find: () => undefined }));
  return visible;
}

/**
 * Gives the code that runs next the names that `{@body}` lines define.
 *
 * @param budget - The drawing's budget.
 * @param resolver - Finds a definition by its name.
 */
export function useDefinitions(budget: Budget, resolver: Resolver): void {
  visibleTo(budget).find = resolver;
}

/**
 * What `useDefinitions` was last given.
 *
 * @param budget - The drawing's budget.
 * @returns The resolver; one that finds nothing when there was none.
 */
export const definitionsNow = (budget: Budget): Resolver =>
  visibleTo(budget).find;

/**
 * Whether an object has a property itself, and doesn't inherit it.
 *
 * @param object - A scope or a list of globals.
 * @param name - The property's name.
 * @returns False for a name such as `toString` that no one put there.
 */
const has = (object: object, name: string): boolean =>
  Object.prototype.hasOwnProperty.call(object, name);

/**
 * The value of a name: from the scope first (loop variables shadow globals,
 * as in JavaScript), then from the `{@body}` lines, then from the safe globals.
 * Own properties only, so a name like `toString` cannot reach
 * `Object.prototype`. `typeof` of an unknown name is "undefined", as in
 * JavaScript, so that case asks first.
 *
 * @param name - The name.
 * @param scope - The template's variables and the parameters around the
 *   expression.
 * @param budget - The drawing's budget, which its own `Array.from` and
 *   `JSON.stringify` belong to.
 * @returns The name's value.
 * @throws {ExprError} With `unknown-name` when none has it, or it has no value
 *   yet; or as its definition does.
 */
function lookup(name: string, scope: Scope, budget: Budget): Value {
  if (has(scope, name)) {
    const found = scope[name];
    if (found instanceof Variable) {
      if (!found.isSet)
        throw new ExprError(`${name} has no value yet`, "unknown-name");
      return found.value;
    }
    return found;
  }
  const definition = visibleTo(budget).find(name);
  if (definition) return definition.read(name);
  const globals = globalsFor(budget);
  if (has(globals, name)) return globals[name];
  throw new ExprError(`Unknown name ${name}`, "unknown-name");
}

/**
 * Whether `lookup` would find a name, for `typeof name`.
 *
 * @param name - The name after a `typeof`.
 * @param scope - The names of the template.
 * @param budget - The drawing's budget.
 * @returns Whether something has it.
 */
const known = (name: string, scope: Scope, budget: Budget) =>
  has(scope, name) ||
  visibleTo(budget).find(name) !== undefined ||
  has(globalsFor(budget), name);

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
  if (
    obj instanceof DrawingSet ||
    obj instanceof ListIterator ||
    obj instanceof EmptyPlaces
  )
    return containerProperty(obj, name, toCall);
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
      throw new ExprError(
        `The method ${name} can only be called`,
        // The code these had before a drawing could call them at all.
        ownMethod(properties[name]) ? "unsupported-property" : "blocked",
      );
    return properties[name];
  }
  // An inherited property that is not on the list is refused; one that does not
  // exist is undefined, as in JavaScript.
  if (name in Object(obj))
    throw new ExprError(`Unsupported property ${name}`, "unsupported-property");
  return undefined;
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
 * A number given to `Math` or to one of the drawing's own functions costs no
 * size, only the steps of the call. Nothing is made or kept by it, and a drawing
 * that works out its curves does it a million times.
 *
 * @param fn - The function about to be called.
 * @param self - What it is called on; undefined for none.
 * @param args - Its arguments.
 * @param budget - The drawing's budget.
 * @returns The size to charge: an upper bound for the work, not the exact
 *   amount.
 */
function callCost(
  fn: Value,
  self: Value,
  args: Value[],
  budget: Budget,
): number {
  // Picking from a list walks none of it; what is picked is charged afterwards.
  // `Math` and the drawing's own functions keep nothing they are given.
  const keepsNothing = self === undefined || self === DRAWING_MATH;
  let size = keepsNothing ? 0 : PICKS.has(fn) ? 1 : logicalSize(self, budget);
  for (const arg of args)
    if (!keepsNothing || !isSmall(arg)) size += logicalSize(arg, budget);
  if (fn === Array.prototype.join && Array.isArray(self)) {
    const sep = args[0];
    // A separator that is not a string becomes one; a number is at most 24
    // characters.
    const sepLength =
      sep === undefined
        ? 1
        : typeof sep === "string"
          ? sep.length
          : 24 * logicalSize(sep, budget);
    size += self.length * sepLength;
  }
  if (typeof self === "string" && TEXT_SEARCHES.has(fn)) {
    const wanted = args[0];
    const wantedLength =
      typeof wanted === "string"
        ? wanted.length
        : 24 * logicalSize(wanted, budget);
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

/**
 * The methods that take one item or a part, at places they are given, or put
 * one there.
 */
const PICKS = new Set<Value>([
  ...methodsOf(Array.prototype, ["at", "pop", "push", "shift", "slice"]),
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
  methodsOf(String.prototype, [
    "includes",
    "indexOf",
    "lastIndexOf",
    "replace",
    "replaceAll",
    "split",
  ]),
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
  Array.prototype.forEach,
  Array.prototype.map,
  Array.prototype.reduce,
  Array.prototype.some,
  ...methodsOf(Array.prototype, ["sort", "toSorted"]),
]);

/**
 * The built-in functions that would take `Array(n)` as their first argument for
 * something else. They ignore any further one, and `concat` is asked about all.
 */
const REFUSES_PLACES = new Set<Value>([
  Array.isArray,
  Object.keys,
  Object.values,
  Object.entries,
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
 * an arrow function. What it may walk is charged first (`callCost`), and more
 * steps than one for a slow calculation (`slowSteps`). One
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
  if (fn === globalsFor(budget)["Array"]) return makeArray(args, budget);
  if (typeof fn !== "function")
    throw new ExprError("Not a function", "bad-type");
  if (fn === Function) throw new ExprError("Blocked function", "blocked");
  if (fn === String || fn === Number) chargeCoercion(budget, args[0]);
  spend(budget, callCost(fn, self, args, budget), 1 + slowSteps(fn, args));
  if (READS_TEXT.has(fn)) refuseTextOfFunction(args[0], budget);
  if (WRITES_ITEMS.has(fn)) refuseTextOfFunction(self, budget);
  const looksAt =
    fn === Array.prototype.concat
      ? args
      : REFUSES_PLACES.has(fn)
        ? args.slice(0, 1)
        : [];
  if (looksAt.some((arg) => arg instanceof EmptyPlaces)) throw refusedPlaces();
  const own = ownMethod(fn);

  /**
   * Calls the function with its callback made to pay.
   *
   * @returns What it returned.
   */
  const run = (): Value => {
    const paying = chargedCallback(fn, args, budget);
    // Shown to be a function above. One that gets a wrong value throws, as
    // caught below.
    return own
      ? own(self, paying, budget)
      : (fn as Callable).apply(self, paying);
  };
  let result: Value;
  try {
    result = CALLS_BACK.has(fn) ? whileWalking(budget, self, run) : run();
  } catch (error) {
    if (error instanceof ExprError) throw error;
    throw new ExprError(
      error instanceof Error ? error.message : "A function failed",
      "native-error",
    );
  }
  if (typeof result === "string") spend(budget, result.length);
  else if (result !== null && typeof result === "object")
    spend(budget, logicalSize(result, budget));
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
      return power(Number(a), Number(b));
    case "&":
      return toNum(a) & toNum(b);
    case "|":
      return toNum(a) | toNum(b);
    case "^":
      return toNum(a) ^ toNum(b);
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
 * A binary operator with everything it costs. A power that has to be worked out
 * with a logarithm costs more steps than one (`powerSteps`).
 *
 * @param op - The operator, as for `binaryOp`.
 * @param a - The left operand.
 * @param b - The right operand.
 * @param budget - The drawing's budget.
 * @returns The result.
 * @throws {ExprError} As `chargeOperands` does.
 */
function operate(op: string, a: Value, b: Value, budget: Budget): Value {
  chargeOperands(op, a, b, budget);
  if (op === "**") {
    const steps = powerSteps(b);
    if (steps > 0) spend(budget, 0, steps);
  }
  const result = binaryOp(op, a, b);
  if (typeof result === "string") spend(budget, result.length);
  return result;
}

/**
 * Refuses a name an object of the drawing may not have, or not with this value.
 *
 * @param key - The name.
 * @param value - What it would hold.
 * @throws {ExprError} With `blocked`.
 */
function refuseKey(key: string, value: Value): void {
  if (BLOCKED.has(key) || (CONVERSIONS.has(key) && typeof value === "function"))
    throw new ExprError(`Blocked key ${key}`, "blocked");
}

/**
 * Whether a value is an object with properties of the drawing's own, and not an
 * array, a set or `Math`.
 *
 * @param value - Any value.
 * @returns Whether its properties can be listed and changed.
 */
const isRecord = (value: Value): value is Scope =>
  typeof value === "object" &&
  value !== null &&
  Object.getPrototypeOf(value) === Object.prototype;

/**
 * `obj[key] = value`, for an array or object the same code made. An array takes
 * one at a place it has, or at its end. A place further on would leave holes.
 * The places of `Array(n)` can only be filled with `fill`.
 *
 * What it holds may already be seen by something else, such as a loop's list or
 * another drawing, and then a change is refused. The size that was worked out
 * for it is dropped, unless one small value takes the place of another.
 *
 * @param obj - What is changed.
 * @param key - The name or place, already charged by `propertyKey`. A name the
 *   object doesn't have yet costs `NEW_KEY_COST`, since it is kept.
 * @param value - What it gets, which is charged for everything it stands for.
 * @param budget - The drawing's budget.
 * @throws {ExprError} With `bad-type` when `obj` can't have the property,
 *   `blocked` when it or the name may not be changed, or
 *   `unsupported-property` for a property of an array that is no place.
 */
function setProp(obj: Value, key: Value, value: Value, budget: Budget): void {
  const name = String(key);
  if (obj === null || obj === undefined)
    throw new ExprError(`Cannot set ${name} of ${String(obj)}`, "bad-type");
  refuseKey(name, value);
  if (obj === DRAWING_MATH) requireOwn(DRAWING_MATH, budget);
  if (Array.isArray(obj) && !(obj instanceof EmptyPlaces)) {
    // isArray gives any[]; its items may be anything.
    const list = obj as Value[];
    requireOwn(list, budget);
    const place = /^(?:0|[1-9]\d{0,9})$/.test(name) ? Number(name) : -1;
    if (place < 0)
      throw new ExprError(
        `Unsupported property ${name}`,
        "unsupported-property",
      );
    if (place > list.length)
      throw new ExprError("An array cannot have holes", "bad-type");
    if (place === list.length) requireResizable(list, budget);
  } else if (isRecord(obj)) requireOwn(obj, budget);
  else throw new ExprError(`Cannot set ${name} of this value`, "bad-type");

  const isNew = !has(obj, name);
  // An empty text has no size, and still takes a place.
  const size = Math.max(1, logicalSize(value, budget));
  spend(budget, size + (isNew && !Array.isArray(obj) ? NEW_KEY_COST : 0));
  const properties = obj as Scope;
  if (isNew || !isSmall(properties[name]) || !isSmall(value))
    noteChange(budget);
  // Never `__proto__`, which `refuseKey` refused.
  properties[name] = value;
}

/**
 * `name = value`, for a variable of the function's own code.
 *
 * Only a variable, which a function's own `let` or parameter makes, can be
 * changed. Every other name belongs to something that others see too, so
 * changing it could alter another part of the picture.
 *
 * @param name - The variable's name.
 * @param value - What it gets.
 * @param scope - The names the assignment can see.
 * @param budget - The drawing's budget.
 * @throws {ExprError} With `native-error` for a `const`, `unknown-name` for one
 *   that has no value yet or is nowhere, or `blocked` for a name that is no
 *   variable of this code: a loop's of the template, a definition or a global.
 */
function setName(
  name: string,
  value: Value,
  scope: Scope,
  budget: Budget,
): void {
  const variable = has(scope, name) ? scope[name] : undefined;
  if (!(variable instanceof Variable)) {
    if (!known(name, scope, budget))
      throw new ExprError(`Unknown name ${name}`, "unknown-name");
    throw new ExprError(`${name} cannot be changed here`, "blocked");
  }
  if (!variable.isSet)
    throw new ExprError(`${name} has no value yet`, "unknown-name");
  if (variable.isConstant)
    throw new ExprError(`${name} is a constant`, "native-error");
  if (variable.isShared)
    throw new ExprError(`${name} cannot be changed any more`, "blocked");
  variable.value = value;
}

/**
 * Reads a variable, item or property, works out what it becomes, and changes
 * it.
 *
 * The owner and the key of a property are worked out once and used for both
 * reading and setting, so an expression in the brackets doesn't run twice. `=`,
 * `+=` and `++` differ only in the function that gives the new value.
 *
 * @param target - What is changed.
 * @param scope - The names it can see.
 * @param budget - The drawing's budget.
 * @param change - Gives the new value for the old one, and the expression's
 *   own value, which differs for `i++`.
 * @param isRead - Whether the old value is needed; a plain `=` works for a name
 *   that has none.
 * @returns The expression's value.
 * @throws {ExprError} As `getProp`, `setProp` and `setName` do.
 */
function changeTarget(
  target: Target,
  scope: Scope,
  budget: Budget,
  change: (old: Value) => { value: Value; result: Value },
  isRead: boolean,
): Value {
  if (target.type === "id") {
    const { value, result } = change(
      isRead ? lookup(target.name, scope, budget) : undefined,
    );
    setName(target.name, value, scope, budget);
    return result;
  }
  const obj = evaluate(target.obj, scope, budget);
  const key = propertyKey(target.prop, scope, budget);
  const { value, result } = change(isRead ? getProp(obj, key) : undefined);
  setProp(obj, key, value, budget);
  return result;
}

/**
 * Gives a value to a name, or takes it apart for a pattern.
 *
 * A list pattern reads an iterator, item by item, and no further than it needs,
 * which a drawing can notice when it reads on afterwards. A fallback is worked
 * out only when its value is undefined, and after the places before it have
 * theirs, so it can use them.
 *
 * @param pattern - What gets it.
 * @param value - The value.
 * @param scope - The names a fallback in the pattern can see.
 * @param budget - The drawing's budget. Each place in a pattern costs a step,
 *   and so does each hole.
 * @param store - Keeps the value of one name.
 * @throws {ExprError} With `bad-type` when the value is not what the pattern
 *   takes apart, and as `getProp` does.
 */
function bind(
  pattern: Pattern,
  value: Value,
  scope: Scope,
  budget: Budget,
  store: (name: string, value: Value) => void,
): void {
  if (typeof pattern === "string") {
    store(pattern, value);
    return;
  }

  /**
   * Gives a place of the pattern its value, or its fallback for undefined.
   *
   * @param element - The place.
   * @param given - The value found for it.
   */
  const place = ({ target, fallback }: Element, given: Value) => {
    spend(budget);
    const isMissing = given === undefined && fallback !== null;
    const used = isMissing ? evaluate(fallback, scope, budget) : given;
    bind(target, used, scope, budget, store);
  };
  if (pattern.type === "props") {
    if (isNullish(value))
      throw new ExprError(`Cannot take ${String(value)} apart`, "bad-type");
    for (const [key, element] of pattern.props) {
      chargeScan(budget, key.length);
      place(element, getProp(value, key));
    }
    return;
  }
  const items = itemsOf(value, budget);
  for (const element of pattern.items) {
    // A hole uses up an item, too, and costs the same: a function with a million
    // of them could be called a million times.
    const next = items.next(budget);
    if (element) place(element, next?.item);
    else spend(budget);
  }
  if (pattern.rest !== null) {
    const rest = items.takeAll(budget);
    spend(budget, logicalSize(rest, budget));
    bind(pattern.rest, rest, scope, budget, store);
  }
}

/**
 * Puts an item of the template's `#each` into the scope of its round.
 *
 * The names are plain values and no variables, because nothing in a template
 * can assign to one.
 *
 * @param pattern - What `parsePattern` gave for the loop.
 * @param item - The item.
 * @param scope - The round's own scope, which this changes.
 * @param budget - The drawing's budget.
 * @throws {ExprError} As `bind` does.
 */
export function bindItem(
  pattern: Pattern,
  item: Value,
  scope: Scope,
  budget: Budget,
): void {
  // Until its turn a name has no value, and hides one from further out.
  if (typeof pattern !== "string")
    declare(
      scope,
      namesIn(pattern).map((name) => ({ name, isConstant: true })),
    );
  bind(pattern, item, scope, budget, (name, value) => (scope[name] = value));
}

/**
 * A copy of a scope with more names in it. The copy sees the same variables, so
 * a change of one is seen in both.
 *
 * @param scope - The names around.
 * @returns An object without a prototype, which has no names but those.
 */
const copyNames = (scope: Scope): Scope =>
  // Its type is any, so it has to be said that it is a Scope.
  Object.assign(Object.create(null) as Scope, scope);

/**
 * Adds variables that have no value yet.
 *
 * @param scope - The scope they are added to.
 * @param names - The variables.
 */
function declare(scope: Scope, names: Declared[]): void {
  for (const { name, isConstant } of names)
    scope[name] = new Variable(isConstant);
}

/**
 * The scope of a block or of a loop's round.
 *
 * @param scope - The names around it.
 * @param names - What it defines.
 * @param budget - The drawing's budget, charged for the names copied.
 * @returns A new scope, or the same one when nothing is defined.
 */
function openScope(scope: Scope, names: Declared[], budget: Budget): Scope {
  if (names.length === 0) return scope;
  chargeNames(budget, Object.keys(scope).length + names.length);
  const inner = copyNames(scope);
  declare(inner, names);
  return inner;
}

/**
 * Gives variables their first value.
 *
 * This is what `const`, `let` and a parameter do. Until then a variable is
 * there but has no value, and reading it is refused, as in JavaScript.
 *
 * @param pattern - The names.
 * @param value - The value.
 * @param scope - The scope that has the variables.
 * @param budget - The drawing's budget.
 * @throws {ExprError} As `bind` does.
 */
function initialize(
  pattern: Pattern,
  value: Value,
  scope: Scope,
  budget: Budget,
): void {
  bind(pattern, value, scope, budget, (name, given) => {
    const variable = scope[name];
    // `openScope` or a function's call put one there for every name declared.
    if (!(variable instanceof Variable))
      throw new ExprError(`Unknown name ${name}`, "unknown-name");
    variable.value = given;
    variable.isSet = true;
  });
}

/** What a `return` gives, on its way out of the blocks around it. */
class Returned {
  /**
   * Keeps the value.
   *
   * @param value - What the function returns.
   */
  constructor(readonly value: Value) {}
}

/** How a statement ended: undefined when the next one is to run. */
type Ending = undefined | "break" | "continue" | Returned;

/**
 * Runs the statements of a block in a scope that has its variables already.
 *
 * @param block - The block.
 * @param scope - The scope, which gets the block's functions first.
 * @param budget - The drawing's budget.
 * @returns How the block ended.
 * @throws {ExprError} As `evaluate` does.
 */
function runIn(block: Block, scope: Scope, budget: Budget): Ending {
  for (const [name, fn] of block.functions)
    initialize(name, evaluate(fn, scope, budget), scope, budget);
  for (const statement of block.body) {
    const ending = run(statement, scope, budget);
    if (ending !== undefined) return ending;
  }
  return undefined;
}

/**
 * Runs one statement of a function's body. Each one costs a step, and so does
 * every round of a loop, so that none can go on without end.
 *
 * JavaScript gives every round of a `for` variables of its own, so that a
 * function made in one round keeps the values of that round. Copying them costs
 * time, so it is done only when the loop holds a function: once before the
 * first round, for a function in the loop's head, and then after each round,
 * before the update changes them. The list of a `for…of` is worked out with the
 * loop's names known but without a value, so `for (const x of x)` is refused as
 * in JavaScript.
 *
 * @param statement - The statement.
 * @param scope - The names it can see. Its variables change; its names do not.
 * @param budget - The drawing's budget.
 * @returns How it ended.
 * @throws {ExprError} As `evaluate` does.
 */
function run(statement: Statement, scope: Scope, budget: Budget): Ending {
  spend(budget);
  switch (statement.type) {
    case "block":
      return runIn(
        statement,
        openScope(scope, statement.names, budget),
        budget,
      );
    case "declare":
      for (const [pattern, value] of statement.parts)
        initialize(
          pattern,
          value ? evaluate(value, scope, budget) : undefined,
          scope,
          budget,
        );
      return undefined;
    case "do":
      for (const expr of statement.exprs) evaluate(expr, scope, budget);
      return undefined;
    case "if":
      if (evaluate(statement.cond, scope, budget))
        return run(statement.then, scope, budget);
      return statement.otherwise
        ? run(statement.otherwise, scope, budget)
        : undefined;
    case "for": {
      const { names, start, test, update, body } = statement;
      let inner = openScope(scope, names, budget);
      if (start) run(start, inner, budget);

      /**
       * Gives the next round variables of its own, with the values they have
       * now. A function made before keeps the old ones.
       */
      const renew = () => {
        if (!statement.hasFunctions || names.length === 0) return;
        const round = openScope(inner, names, budget);
        for (const { name } of names)
          initialize(name, lookup(name, inner, budget), round, budget);
        inner = round;
      };
      // The first round, too: a function in the loop's head has its own.
      renew();
      for (;;) {
        spend(budget);
        if (test && !evaluate(test, inner, budget)) return undefined;
        const ending = run(body, inner, budget);
        if (ending === "break") return undefined;
        if (ending instanceof Returned) return ending;
        renew();
        for (const expr of update) evaluate(expr, inner, budget);
      }
    }
    case "forOf": {
      // The list can't see a variable of that name from further out.
      const around = openScope(scope, statement.names, budget);
      // An array or a set may grow while it is gone through.
      const items = itemsOf(evaluate(statement.list, around, budget), budget);
      for (
        let next = items.next(budget);
        next !== undefined;
        next = items.next(budget)
      ) {
        spend(budget);
        const inner = openScope(scope, statement.names, budget);
        initialize(statement.pattern, next.item, inner, budget);
        const ending = run(statement.body, inner, budget);
        if (ending === "break") break;
        if (ending instanceof Returned) return ending;
      }
      return undefined;
    }
    case "return":
      return new Returned(
        statement.value ? evaluate(statement.value, scope, budget) : undefined,
      );
    case "break":
    case "continue":
      return statement.type;
  }
}

/**
 * Runs the declarations of a `{@body}` line.
 *
 * @param block - What `parseDefinition` gave.
 * @param scope - The names the line can see.
 * @param budget - The drawing's budget.
 * @returns A scope that has the names it defines, as `Variable`s.
 * @throws {ExprError} As `evaluate` does.
 */
export function runDefinition(
  block: Block,
  scope: Scope,
  budget: Budget,
): Scope {
  const inner = openScope(scope, block.names, budget);
  runIn(block, inner, budget);
  return inner;
}

/**
 * What a function of the drawing costs in size when it is made, besides one for
 * each name around it. It keeps all of them as long as it exists, with the
 * scopes they stand in, and a loop makes new scopes in every round. That takes
 * up to about 1,400 bytes, far more than a small object, so a lower price would
 * let a drawing fill the memory with functions that each keep the one before.
 */
const FUNCTION_COST = 24;

/**
 * A function of the drawing, as one JavaScript can call.
 *
 * Making it costs size, for the names around it too, because it keeps them for
 * as long as it exists. The parameters are filled from left to right. With
 * statements or a fallback they are variables, which have no value until their
 * turn: a fallback that asks for a later one is refused, as in JavaScript. They
 * are variables, too, when a function inside an expression changes one. In every
 * other function they are plain values, which takes less time and costs the same
 * steps. The body's variables usually stand beside the parameters, which saves a scope for
 * every call; only when a fallback holds a function do they get a scope of
 * their own, since that function must not see them.
 *
 * Each call evaluates the body in a new scope that holds the parameters,
 * refused past `MAX_DEPTH` nested calls, and is charged for the names it copies
 * into that scope (`chargeNames`). A name that no scope has is looked up among
 * the definitions the function could see where it was made, not where it is
 * called.
 *
 * @param node - The function.
 * @param scope - The names around it.
 * @param budget - The drawing's budget.
 * @returns The function.
 */
function makeFunction(
  node: Node & { type: "function" },
  scope: Scope,
  budget: Budget,
): Callable {
  const { params, body } = node;
  const visible = visibleTo(budget);
  const { find } = visible;
  const outerNames = Object.keys(scope).length;
  spend(budget, FUNCTION_COST + outerNames);
  // The parameters of a function with statements are variables, too, and those
  // that a fallback may ask for before they have a value, or that a function
  // inside the expression changes.
  const hasVariables =
    body.type === "block" || params.hasFallbacks || node.changesParams;
  const variables = hasVariables
    ? params.names.map((name) => ({ name, isConstant: false }))
    : [];
  /** How many names a call copies. */
  const names =
    outerNames +
    params.names.length +
    (node.name === null ? 0 : 1) +
    (body.type === "block" ? body.names.length : 0);

  /**
   * Runs the body with what a call gives it.
   *
   * Each call gets a copy of the names around the function with its own added,
   * so that calls don't see each other's variables. The definitions it can see
   * are those of the place where it was made, and are put back afterwards. A
   * fallback is worked out only when its argument is undefined, and after the
   * parameters before it, which it may use.
   *
   * @param vals - The arguments. One left out is undefined, and any more are
   *   ignored.
   * @returns What the body gives back; undefined when it returns nothing.
   * @throws {ExprError} With `too-deep` past `MAX_DEPTH` nested calls, and as
   *   the body does.
   */
  const fn = (...vals: Value[]): Value => {
    if (budget.depth >= MAX_DEPTH)
      throw new ExprError("Calls nested too deeply", "too-deep");
    const findBefore = visible.find;
    budget.depth++;
    visible.find = find;
    try {
      chargeNames(budget, names);
      const inner = copyNames(scope);
      if (node.name !== null) inner[node.name] = fn;
      declare(inner, variables);

      /**
       * Keeps a parameter's value.
       *
       * @param target - Its name or pattern.
       * @param value - The value.
       */
      const store = (target: Pattern, value: Value) => {
        if (hasVariables) initialize(target, value, inner, budget);
        else bindItem(target, value, inner, budget);
      };
      params.items.forEach(({ target, fallback }, i) => {
        const value = vals[i];
        if (value !== undefined || fallback === null) store(target, value);
        else store(target, evaluate(fallback, inner, budget));
      });
      if (params.rest !== null) {
        const rest = vals.slice(params.items.length);
        spend(budget, logicalSize(rest, budget));
        store(params.rest, rest);
      }
      if (body.type !== "block") return evaluate(body, inner, budget);
      let own = inner;
      // A function in a fallback must not see the body's variables.
      if (params.hasFunctions) own = openScope(inner, body.names, budget);
      else declare(inner, body.names);
      const ending = runIn(body, own, budget);
      return ending instanceof Returned ? ending.value : undefined;
    } finally {
      visible.find = findBefore;
      budget.depth--;
    }
  };
  noteScope(fn, scope);
  return fn;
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
 * charged by its length. A function of the drawing becomes a real one
 * (`makeFunction`).
 *
 * @param node - The tree.
 * @param scope - The names it can see. It adds none, but an assignment changes
 *   the value of a `Variable` among them.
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
      spend(budget, logicalSize(items, budget));
      return items;
    }
    case "object": {
      const o: Scope = {};

      /**
       * Gives the object one property.
       *
       * @param key - Its name.
       * @param value - Its value.
       */
      const add = (key: string, value: Value) => {
        refuseKey(key, value);
        chargeScan(budget, key.length);
        o[key] = value;
      };
      for (const [key, v] of node.props) {
        if (key !== null) {
          // Before the value is worked out, which the name alone may forbid.
          if (BLOCKED.has(key)) refuseKey(key, undefined);
          add(key, evaluate(v, scope, budget));
          continue;
        }
        const spread = evaluate(v, scope, budget);
        if (isNullish(spread)) continue;
        if (!isRecord(spread))
          throw new ExprError("Only an object can be spread here", "bad-type");
        // Before they are copied: the same object can be spread many times, and
        // what is charged below counts each name once.
        spend(budget, Object.keys(spread).length);
        for (const [name, value] of Object.entries(spread)) add(name, value);
      }
      spend(budget, logicalSize(o, budget));
      return o;
    }
    case "spread":
      throw new ExprError("Spread outside a list", "syntax");
    case "un": {
      if (
        node.op === "typeof" &&
        node.arg.type === "id" &&
        !known(node.arg.name, scope, budget)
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
      return operate(node.op, left, right, budget);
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
    case "function":
      return makeFunction(node, scope, budget);
    case "set": {
      const given = node.items ? evaluate(node.items, scope, budget) : null;
      // Even an empty one takes memory, and a list can hold any number of them.
      spend(budget, CONTAINER_COST);
      const set = new DrawingSet();
      if (!isNullish(given))
        for (const item of spreadable(given, budget)) set.add(item);
      return set;
    }
    case "assign":
      return changeTarget(
        node.target,
        scope,
        budget,
        (old) => {
          const given = evaluate(node.value, scope, budget);
          const value =
            node.op === "" ? given : operate(node.op, old, given, budget);
          return { value, result: value };
        },
        node.op !== "",
      );
    case "step":
      return changeTarget(
        node.target,
        scope,
        budget,
        (old) => {
          chargeCoercion(budget, old);
          if (typeof old === "string") chargeScan(budget, old.length);
          const before = Number(old);
          const value = before + node.by;
          return { value, result: node.isPrefix ? value : before };
        },
        true,
      );
    case "delete": {
      const obj = evaluate(node.target.obj, scope, budget);
      const key = propertyKey(node.target.prop, scope, budget);
      const name = String(key);
      if (!isRecord(obj))
        throw new ExprError(
          "Only a property of an object can be deleted",
          "bad-type",
        );
      refuseKey(name, undefined);
      requireOwn(obj, budget);
      noteChange(budget);
      // An object the drawing made, which no compiled code relies on.
      // eslint-disable-next-line @typescript-eslint/no-dynamic-delete
      delete obj[name];
      return true;
    }
  }
}

/**
 * Each drawing's expressions already parsed, by their source, so one inside a
 * loop is parsed, and charged, once and not on every round.
 */
const PARSED = new WeakMap<Budget, Map<string, Node>>();

/**
 * Prepares an answer's budget for the next drawing, or the next loop or
 * condition around drawings. Nothing that was kept for the one before is used
 * again, so that each costs the same wherever it stands in the answer.
 *
 * @param budget - The answer's budget, with nothing running on it.
 */
export function startNext(budget: Budget): void {
  PARSED.delete(budget);
  forgetState(budget);
}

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
 * worked out. The drawing can't change it either (`markShared`). Making the copy
 * runs none of the caller's code: no getter, and no iterator of an array's own.
 * Only a `Proxy` can still run some, as JavaScript has no way to tell one from
 * other objects. A value that appears
 * twice stays one value, so `a === a` holds.
 *
 * @param scope - The caller's names and values, which are only read.
 * @returns The copy.
 * @throws {TypeError} For a function, a symbol, an instance of a class or a
 *   getter. That is the caller's mistake and not the drawing's, so it is no
 *   `ExprError`.
 */
export function callerScope(scope: Scope): Scope {
  const copies = new Map<object, Value[] | Scope>();
  /**
   * Containers copied but not yet filled: one after another works at any depth.
   */
  const waiting: [object, Value[] | Scope][] = [];

  /**
   * The copy of one value, leaving a container to be filled later.
   *
   * One that was copied before gives the same copy, so a list that is in the
   * scope twice, or holds itself, keeps its shape. The copy is marked as
   * shared, because the caller passed it in and no drawing may change it.
   *
   * @param value - A value from the caller's scope.
   * @returns The copy, empty for now when it is a container.
   * @throws {TypeError} As `callerScope` does.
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
      markShared(made);
      waiting.push([value, made]);
    }
    return made;
  };

  // As in `copyNames`: no names but its own, and a type that has to be said.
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
): Value => {
  const names = callerScope(scope);
  return refusing(() => evalInDrawing(src, names, budget));
};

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
