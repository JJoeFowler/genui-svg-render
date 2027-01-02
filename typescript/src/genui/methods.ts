/**
 * The methods this library works out itself instead of asking the engine: those
 * that change an array in place, that make a result as long as they are told,
 * or whose answer depends on the engine or the computer's language.
 *
 * Each is charged for what it is about to make before it makes it, so
 * `"x".repeat(1e9)` is refused at once. The Python package has the same methods
 * with the same charges.
 */
import {
  changeCount,
  chargeCoercion,
  chargeScan,
  CONTAINER_COST,
  ExprError,
  isSmall,
  logicalSize,
  NEW_KEY_COST,
  noteChange,
  refuseTextOfFunction,
  spend,
  type Budget,
  type Callable,
  type Value,
} from "./budget.js";
import {
  DrawingSet,
  EmptyPlaces,
  ListIterator,
  refusedPlaces,
  requireOwn,
  requireResizable,
} from "./containers.js";

/**
 * One of these methods. What it is called on has been checked by the caller,
 * which found the method by the type of that value.
 */
type OwnMethod = (self: Value, args: Value[], budget: Budget) => Value;

/**
 * The refusal of an argument a built-in of JavaScript refuses as well.
 *
 * @param message - What was wrong.
 * @returns The error, to be thrown.
 */
const nativeError = (message: string) => new ExprError(message, "native-error");

/**
 * A value as a whole number, as JavaScript's methods read a position or count.
 *
 * @param v - The argument.
 * @param missing - What an argument left out stands for.
 * @returns The number without its fraction, 0 for NaN; it can be infinite.
 */
const wholeNumber = (v: Value, missing = 0): number =>
  v === undefined ? missing : Math.trunc(Number(v)) || 0;

/**
 * A position in a list, where a negative one counts from the end.
 *
 * @param v - The argument.
 * @param length - How long the list is.
 * @param missing - What an argument left out stands for.
 * @returns A position from 0 to `length`.
 */
function placeIn(v: Value, length: number, missing: number): number {
  const place = wholeNumber(v, missing);
  return Math.min(length, Math.max(0, place < 0 ? place + length : place));
}

/**
 * The items a value has when it is spread or looped over.
 *
 * @param v - The value after the `...`, or the list of a loop.
 * @param budget - The drawing's budget, charged for each item.
 * @returns A new array: an array's or set's items, a text's whole characters,
 *   or what is left of an iterator. An empty place of `Array(n)` gives
 *   undefined.
 * @throws {ExprError} With `bad-type` for any other value, `blocked` for an
 *   iterator that other code can see, or `too-much-work` when the budget runs
 *   out.
 */
export function spreadable(v: Value, budget: Budget): Value[] {
  if (typeof v === "string" || Array.isArray(v)) {
    spend(budget, v.length);
    // isArray gives any[], hence the assertion. Array.from cuts a string into
    // the same whole characters as spreading it. An empty place gives undefined.
    return typeof v === "string" ? Array.from(v) : [...(v as Value[])];
  }
  if (v instanceof DrawingSet) {
    spend(budget, v.items.length);
    return [...v.items];
  }
  if (v instanceof ListIterator) {
    // Reading it uses it up, which is a change like any other.
    requireOwn(v, budget);
    return v.takeAll(budget);
  }
  throw new ExprError("Only arrays and strings can be spread", "bad-type");
}

/**
 * The items of a value one at a time, for a loop or a pattern, which may stop
 * early or change the list meanwhile.
 *
 * @param v - The list of a loop, or what a pattern takes apart.
 * @param budget - The drawing's budget, charged as `spreadable` does when the
 *   items have to be made first. An `Array(n)` is walked as it is, like any
 *   array, so a loop sees what is filled in meanwhile.
 * @returns The value itself when it is an iterator, so that it stays where the
 *   loop left it, or a new one.
 * @throws {ExprError} As `spreadable` does.
 */
export function itemsOf(v: Value, budget: Budget): ListIterator {
  if (v instanceof ListIterator) {
    requireOwn(v, budget);
    return v;
  }
  // isArray gives any[]; its items may be anything.
  if (Array.isArray(v)) return new ListIterator(v as Value[]);
  if (v instanceof DrawingSet) return new ListIterator(v.items);
  return new ListIterator(spreadable(v, budget));
}

/**
 * `Array(n)` or `Array(a, b)`.
 *
 * Empty places count for `CONTAINER_COST` besides their number, or a drawing
 * could keep any number of `Array(0)`. An array of items counts for everything
 * in it, like one written with brackets.
 *
 * @param args - One length, or the items.
 * @param budget - The drawing's budget.
 * @returns So many empty places for a number, otherwise an array of the items.
 * @throws {ExprError} With `native-error` for a number that is no length, or
 *   `too-much-work` when it is past the budget.
 */
export function makeArray(args: Value[], budget: Budget): Value {
  const [length] = args;
  if (args.length !== 1 || typeof length !== "number") {
    // The new array is the one measured, so that its size is known when it is
    // looked at next; the copy is no longer than the arguments, already paid.
    const made = [...args];
    spend(budget, logicalSize(made, budget));
    return made;
  }
  if (!Number.isInteger(length) || length < 0 || length >= 2 ** 32)
    throw nativeError("Invalid array length");
  spend(budget, length + CONTAINER_COST);
  // A length of -0 is a plain 0.
  return new EmptyPlaces(length + 0);
}

/**
 * `Object.fromEntries`.
 *
 * Later pairs replace earlier ones of the same name. Each name goes through
 * `refuseKey`, since a list can hold any text and so could make a name that no
 * literal may have. Each pair costs `NEW_KEY_COST` before its name is kept, also
 * when the name is there already.
 *
 * @param entries - Pairs of a name and a value.
 * @param budget - The drawing's budget.
 * @param refuseKey - Refuses a name an object may not have, or not with that
 *   value.
 * @returns The object.
 * @throws {ExprError} With `bad-type` when a pair is no array or an `Array(n)`
 *   that is not filled, and as `refuseKey` does.
 */
export function objectFrom(
  entries: Value,
  budget: Budget,
  refuseKey: (name: string, value: Value) => void,
): Value {
  const made: Record<string, Value> = {};
  for (const entry of spreadable(entries, budget)) {
    if (!Array.isArray(entry) || entry instanceof EmptyPlaces)
      throw new ExprError("Object.fromEntries needs pairs", "bad-type");
    // isArray gives any[]; as Value[] both are checked below.
    const [key, value] = entry as Value[];
    chargeCoercion(budget, key);
    const name = String(key);
    refuseKey(name, value);
    spend(budget, NEW_KEY_COST);
    chargeScan(budget, name.length);
    made[name] = value;
  }
  return made;
}

// ---------- sorting ----------

/**
 * Below this many items an array is sorted in one go; a longer one in pieces of
 * `PIECE`, which are then merged.
 */
const SHORT_LIST = 64;

/** How many items each piece of a long list has. */
const PIECE = 32;

/**
 * What each comparison of a `sort` costs besides what its function does. Being
 * called from here takes about as long as so many steps, and a sort of a long
 * list makes millions of calls.
 */
const STEPS_PER_COMPARISON = 6;

/** Compares two items as a `sort` callback does: below 0 puts `a` first. */
type Compare = (a: Value, b: Value) => number;

/**
 * Sorts one stretch of a list by inserting each item where it belongs.
 *
 * It asks the comparison in the order V8 long did for a short list; newer
 * versions ask in another order for four to seven items. That only matters for
 * a callback that contradicts itself, such as `(a, b) => a > b`, where the
 * result depends on the questions, and JavaScript leaves it open.
 *
 * @param work - The list, which this changes.
 * @param start - Where the stretch starts.
 * @param end - Where it ends; the item there is not part of it.
 * @param compare - The comparison.
 */
function sortStretch(
  work: Value[],
  start: number,
  end: number,
  compare: Compare,
): void {
  if (end - start < 2) return;
  // What is in order already, or exactly the wrong way round, is kept.
  let sorted = start + 2;
  const isFalling = compare(work[start + 1], work[start]) < 0;
  while (
    sorted < end &&
    compare(work[sorted], work[sorted - 1]) < 0 === isFalling
  )
    sorted++;
  if (isFalling) {
    const run = work.slice(start, sorted).reverse();
    run.forEach((item, i) => (work[start + i] = item));
  }

  for (; sorted < end; sorted++) {
    const item = work[sorted];
    let low = start;
    let high = sorted;
    while (low < high) {
      const middle = low + Math.floor((high - low) / 2);
      if (compare(item, work[middle]) < 0) high = middle;
      else low = middle + 1;
    }
    work.copyWithin(low + 1, low, sorted);
    work[low] = item;
  }
}

/**
 * Sorts a list with a comparison. Items that count as equal keep their order.
 *
 * Short stretches are sorted by putting each item in its place, and then merged
 * two by two, taking from the right one only when its item is smaller. The
 * engine's own `sort` isn't used: a drawing's function can count its calls or
 * give an order that makes no sense, and engines, and the Python package, would
 * then come to different results.
 *
 * @param items - The list, which this changes.
 * @param compare - The comparison.
 * @returns The sorted items.
 */
function sortWith(items: Value[], compare: Compare): Value[] {
  if (items.length < SHORT_LIST) {
    sortStretch(items, 0, items.length, compare);
    return items;
  }
  for (let start = 0; start < items.length; start += PIECE)
    sortStretch(items, start, Math.min(start + PIECE, items.length), compare);

  let from = items;
  for (let width = PIECE; width < from.length; width *= 2) {
    const merged: Value[] = [];
    for (let start = 0; start < from.length; start += 2 * width) {
      const middle = Math.min(start + width, from.length);
      const end = Math.min(start + 2 * width, from.length);
      let left = start;
      let right = middle;
      while (left < middle && right < end)
        merged.push(
          compare(from[right], from[left]) < 0 ? from[right++] : from[left++],
        );
      while (left < middle) merged.push(from[left++]);
      while (right < end) merged.push(from[right++]);
    }
    from = merged;
  }
  return from;
}

/**
 * The items of an array in the order of `sort`: by the drawing's own function,
 * or else as texts. Undefined always comes last, without being compared.
 *
 * Without a function each item is turned into text once, and the texts are
 * compared as the engine does. A comparison that gives no number counts as 0,
 * which means equal.
 *
 * @param items - The array, which stays as it is.
 * @param args - The arguments of `sort`: a function, or none.
 * @param budget - The drawing's budget. Each comparison costs
 *   `STEPS_PER_COMPARISON`; texts are charged for reading them once per round
 *   of halving the list.
 * @returns A new array.
 * @throws {ExprError} With `native-error` when the argument is no function, or
 *   as the function and `chargeCoercion` do.
 */
function sorted(items: Value[], args: Value[], budget: Budget): Value[] {
  const [compare] = args;
  if (compare !== undefined && typeof compare !== "function")
    throw nativeError("The comparison is not a function");
  const defined = items.filter((item) => item !== undefined);
  let result: Value[];
  if (compare === undefined) {
    const texts = defined.map((item) => {
      chargeCoercion(budget, item);
      // Any value may be sorted; an object's text is what JavaScript shows.
      // eslint-disable-next-line @typescript-eslint/no-base-to-string
      return { text: String(item), item };
    });
    const characters = texts.reduce((sum, { text }) => sum + text.length, 0);
    chargeScan(budget, characters * texts.length.toString(2).length);
    // By UTF-16 code units, as `sort` compares texts.
    texts.sort((a, b) => (a.text < b.text ? -1 : a.text > b.text ? 1 : 0));
    result = texts.map(({ item }) => item);
  } else
    result = sortWith(defined, (a, b) => {
      budget.steps -= STEPS_PER_COMPARISON - 1;
      spend(budget);
      // Shown to be a function above; every one takes any values here.
      const order = (compare as Callable)(a, b);
      chargeCoercion(budget, order);
      return Number(order) || 0;
    });
  while (result.length < items.length) result.push(undefined);
  return result;
}

// ---------- texts ----------

/**
 * Where a text is found in another, for `replace` and `replaceAll`.
 *
 * An empty text is found once before each character and once at the end, as in
 * JavaScript.
 *
 * @param text - The text to search.
 * @param wanted - What to look for; an empty one is found at every place.
 * @param isAll - Whether to go on after the first.
 * @returns The places, from the start on. None overlaps the one before.
 */
function placesOf(text: string, wanted: string, isAll: boolean): number[] {
  const places: number[] = [];
  let place = text.indexOf(wanted);
  while (place >= 0) {
    places.push(place);
    const after = place + Math.max(1, wanted.length);
    if (!isAll || after > text.length) break;
    place = text.indexOf(wanted, after);
  }
  return places;
}

/**
 * `replace` or `replaceAll` with a text to look for. `$&` and the like in the
 * replacement stand for parts of the text, as in JavaScript.
 *
 * The replacement is cut once into plain text and marks: `$$` is a dollar sign,
 * `$&` what was found, and the other two the text before and after it. Only
 * text is taken here; a function as the replacement would run code for every
 * place.
 *
 * @param isAll - Whether every place is replaced or only the first.
 * @returns The method.
 */
const replacing =
  (isAll: boolean): OwnMethod =>
  (self, args, budget) => {
    const text = String(self);
    const [pattern, replacement] = args;
    for (const value of [pattern, replacement])
      refuseTextOfFunction(value, budget);
    const wanted = String(pattern);
    const written = String(replacement);
    // Cut at each `$` with a meaning, so that a piece is either text or a mark.
    const pieces = written.split(/(\$[$&`'])/);
    const places = placesOf(text, wanted, isAll);

    const out: string[] = [];
    let end = 0;

    /**
     * Adds a piece of the result, charged before it is copied.
     *
     * @param piece - The piece.
     */
    const add = (piece: string) => {
      spend(budget, piece.length);
      out.push(piece);
    };
    for (const place of places) {
      add(text.slice(end, place));
      end = place + wanted.length;
      for (const [i, piece] of pieces.entries()) {
        // split() puts what the pattern found at every second place.
        if (i % 2 === 0) add(piece);
        else if (piece === "$$") add("$");
        else if (piece === "$&") add(wanted);
        else if (piece === "$`") add(text.slice(0, place));
        else add(text.slice(end));
      }
    }
    add(text.slice(end));
    return out.join("");
  };

/**
 * `padStart` or `padEnd`.
 *
 * The filling is repeated and cut off where the length is reached, and the
 * added characters are charged before they are made. An endless length is
 * charged like any other that is past the budget.
 *
 * @param isStart - Whether the filling goes before the text.
 * @returns The method.
 */
const padding =
  (isStart: boolean): OwnMethod =>
  (self, args, budget) => {
    const text = String(self);
    const [length, given] = args;
    refuseTextOfFunction(given, budget);
    // As JavaScript turns any argument into text.
    // eslint-disable-next-line @typescript-eslint/no-base-to-string
    const filling = given === undefined ? " " : String(given);
    const missing = wholeNumber(length) - text.length;
    if (missing <= 0 || filling === "") return text;
    spend(budget, missing);
    const full = filling
      .repeat(Math.ceil(missing / filling.length))
      .slice(0, missing);
    return isStart ? full + text : text + full;
  };

// ---------- numbers ----------

/** How many decimals `toLocaleString` shows at most. */
const LOCAL_DECIMALS = 3;

/**
 * A number the way English writes it: `1,234.568`. The engine's own answer
 * depends on the reader's language, and a drawing should look the same for
 * everyone, so the one in the chat is only matched where that is English.
 *
 * @param x - The number.
 * @returns It with a comma between thousands and at most three decimals, a half
 *   rounded away from zero.
 */
function englishNumber(x: number): string {
  if (Number.isNaN(x)) return "NaN";
  const sign = x < 0 || Object.is(x, -0) ? "-" : "";
  if (!Number.isFinite(x)) return `${sign}∞`;
  // The shortest digits that mean this number, and the place of the point.
  const [mantissa = "", exponent] = Math.abs(x).toExponential().split("e");
  const digits = mantissa.replace(".", "");
  const point = Number(exponent) + 1;

  // Written out with the decimals to be kept and at least one zero in front,
  // so that rounding up can never run out of digits.
  const written = "0".repeat(Math.max(1, 1 - point)) + digits;
  const kept = written.length - digits.length + point + LOCAL_DECIMALS;
  const rounded = Array.from(written.slice(0, kept).padEnd(kept, "0"), Number);
  if (Number(written.charAt(kept)) >= 5) {
    let i = rounded.length - 1;
    while (rounded[i] === 9) rounded[i--] = 0;
    rounded[i] = (rounded[i] ?? 0) + 1;
  }
  const whole = rounded.slice(0, -LOCAL_DECIMALS).join("").replace(/^0+/, "");
  const decimals = rounded.slice(-LOCAL_DECIMALS).join("").replace(/0+$/, "");
  const grouped = (whole || "0").replace(/\B(?=(?:\d{3})+$)/g, ",");
  return sign + grouped + (decimals && `.${decimals}`);
}

// ---------- the list ----------

/** `[].push` and the others below, by the engine's own function. */
const OWN_METHODS = new Map<Value, OwnMethod>();

/**
 * Adds a method to the list.
 *
 * @param prototype - What has the engine's own, such as `Array.prototype`.
 * @param name - The method's name.
 * @param method - What to run instead.
 */
function define(prototype: object, name: string, method: OwnMethod): void {
  // Every object can be read by name; a prototype's type just doesn't say so.
  OWN_METHODS.set((prototype as Record<string, Value>)[name], method);
}

/**
 * What an array method is called on, as an array.
 *
 * @param self - The array. `getProp` gives these methods to arrays only.
 * @returns The same array.
 */
const asArray = (self: Value) => self as Value[];

define(Array.prototype, "push", (self, args, budget) => {
  const list = asArray(self);
  requireResizable(list, budget);
  noteChange(budget);
  // One at a time: spread into one call, a long list would fill the stack.
  for (const item of args) list.push(item);
  return list.length;
});

define(Array.prototype, "pop", (self, _args, budget) => {
  const list = asArray(self);
  requireResizable(list, budget);
  noteChange(budget);
  return list.pop();
});

define(Array.prototype, "shift", (self, _args, budget) => {
  const list = asArray(self);
  requireResizable(list, budget);
  noteChange(budget);
  // Every other item moves one place forward.
  chargeScan(budget, list.length);
  return list.shift();
});

/**
 * `fill`, for an array and for the places of `Array(n)`: puts one value in
 * every place, or in those between two, and gives the same array.
 *
 * Each place is charged for everything the value stands for, before any is
 * filled. Sizes worked out before are forgotten, with one exception: an empty
 * place counts for one, and so does a number, so `Array(5).fill(0)` changes no
 * size. That is how most drawings start a list, and each measuring after a
 * change is charged.
 *
 * @param self - The array.
 * @param args - The value and the two places, the second one not included. A
 *   negative place counts from the end.
 * @param budget - The drawing's budget.
 * @returns The same array.
 * @throws {ExprError} With `blocked` when other code can see the array, or
 *   `too-much-work` when the budget runs out.
 */
const fill: OwnMethod = (self, args, budget) => {
  const list = asArray(self);
  requireOwn(list, budget);
  const [value, from, to] = args;
  const start = placeIn(from, list.length, 0);
  const end = placeIn(to, list.length, list.length);
  spend(
    budget,
    Math.max(0, end - start) * Math.max(1, logicalSize(value, budget)),
  );
  if (!(list instanceof EmptyPlaces)) {
    noteChange(budget);
    return list.fill(value, start, end);
  }
  if (!list.isUntouched || !isSmall(value)) noteChange(budget);
  list.fillPlaces(value, start, end);
  return list;
};
define(Array.prototype, "fill", fill);

// The items are paid for by `callNative`, before and after: for walking the array
// and for returning it. No `noteChange`, because the same items in another order
// have the same size.
define(Array.prototype, "reverse", (self, _args, budget) => {
  const list = asArray(self);
  requireOwn(list, budget);
  return list.reverse();
});

define(Array.prototype, "toReversed", (self) => [...asArray(self)].reverse());

define(Array.prototype, "sort", (self, args, budget) => {
  const list = asArray(self);
  requireOwn(list, budget);
  const before = changeCount(budget);
  sorted(list, args, budget).forEach((item, i) => (list[i] = item));
  // Another order has the same size, as for `reverse`. But the comparison may have
  // put something else in the list and had that measured, and now the old items
  // are back. Without this a long text could be in it and count for nothing.
  if (changeCount(budget) !== before) noteChange(budget);
  return list;
});

define(Array.prototype, "toSorted", (self, args, budget) =>
  sorted(asArray(self), args, budget),
);

// These cost nothing by themselves: whoever reads the items pays for them.
define(
  Array.prototype,
  "keys",
  (self) => new ListIterator(asArray(self), "keys"),
);

define(
  Array.prototype,
  "values",
  (self) => new ListIterator(asArray(self), "values"),
);

define(
  Array.prototype,
  "entries",
  (self) => new ListIterator(asArray(self), "entries"),
);

define(String.prototype, "replace", replacing(false));
define(String.prototype, "replaceAll", replacing(true));
define(String.prototype, "padStart", padding(true));
define(String.prototype, "padEnd", padding(false));

define(String.prototype, "repeat", (self, args, budget) => {
  const text = String(self);
  const count = wholeNumber(args[0]);
  if (count < 0 || count === Infinity) throw nativeError("Invalid count value");
  spend(budget, text.length * count);
  return text.repeat(text === "" ? 0 : count);
});

define(Number.prototype, "toLocaleString", (self, args) => {
  const [language, ...others] = args;
  if (
    (language !== undefined && language !== "en-US") ||
    others.some((other) => other !== undefined)
  )
    throw new ExprError(
      "toLocaleString() only writes numbers in English, without options",
      "bad-type",
    );
  return englishNumber(Number(self));
});

/**
 * The method this library runs in place of one of the engine's.
 *
 * @param fn - The function an expression is about to call.
 * @returns The library's own, or undefined when the engine's is used.
 */
export const ownMethod = (fn: Value) => OWN_METHODS.get(fn);

// ---------- sets and empty places ----------

/**
 * A method of a set or of empty places, which has no function of the engine's
 * to stand for it.
 *
 * @param method - What it does.
 * @returns A function to hand to the evaluator, which finds `method` by it.
 */
function named(method: OwnMethod): Callable {
  /**
   * Never runs: `callNative` looks up `method` instead, which needs a budget.
   *
   * @returns Nothing.
   */
  const stand = () => undefined;
  OWN_METHODS.set(stand, method);
  return stand;
}

/** What can be called on a set. */
const SET_METHODS = new Map([
  // Only `getProp` hands these out, and only for a set.
  ["has", named((self, args) => (self as DrawingSet).has(args[0]))],
  [
    "add",
    named((self, args, budget) => {
      const set = self as DrawingSet;
      requireOwn(set, budget);
      set.add(args[0]);
      return set;
    }),
  ],
]);

/** What can be called on empty places. */
const PLACES_METHODS = new Map([
  ["fill", named(fill)],
  ["keys", named((self) => new ListIterator(asArray(self), "keys"))],
  [
    "join",
    named((self, args, budget) => {
      // As above, only for empty places.
      const places = self as EmptyPlaces;
      // What is filled already would be left out of the text.
      if (!places.isUntouched) throw refusedPlaces();
      const [separator] = args;
      refuseTextOfFunction(separator, budget);
      // As above, for any argument.
      // eslint-disable-next-line @typescript-eslint/no-base-to-string
      const between = separator === undefined ? "," : String(separator);
      const count = Math.max(0, places.length - 1);
      spend(budget, count * between.length);
      return between.repeat(count);
    }),
  ],
]);

/**
 * A property of a set, an iterator or empty places.
 *
 * These three have nothing but what is listed for them. An unknown name is
 * refused and never undefined, because it is most likely a part of JavaScript
 * that is missing here.
 *
 * @param obj - The value.
 * @param name - The property's name.
 * @param toCall - Whether it is called on the spot.
 * @returns A set's `size`, a `length`, or a method; undefined when `obj` is
 *   none of the three.
 * @throws {ExprError} With `unsupported-property` for any other name, or
 *   `blocked` for a method that is not called.
 */
export function containerProperty(
  obj: Value,
  name: string,
  toCall: boolean,
): Value {
  let methods: Map<string, Callable> | undefined;
  if (obj instanceof DrawingSet) {
    if (name === "size") return obj.items.length;
    methods = SET_METHODS;
  } else if (obj instanceof EmptyPlaces) {
    if (name === "length") return obj.length;
    methods = PLACES_METHODS;
  } else if (!(obj instanceof ListIterator)) return undefined;
  const method = methods?.get(name);
  if (!method)
    throw new ExprError(`Unsupported property ${name}`, "unsupported-property");
  if (!toCall)
    throw new ExprError(`The method ${name} can only be called`, "blocked");
  return method;
}
