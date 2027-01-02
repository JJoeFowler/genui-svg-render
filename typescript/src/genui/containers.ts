/**
 * The values a drawing can change, and the rule for when it may: only an array,
 * object or set that the same piece of code made. What a caller handed over,
 * what a `{@body}` line of the answer defined, and the built-ins stay as they
 * are, so one drawing can never change what the next one sees.
 *
 * That rule also keeps definitions independent of their order. They are worked
 * out only when a drawing needs them, so one that changed another's array would
 * give a different picture depending on which names a drawing happens to use.
 */
import {
  EVERYTHING,
  ExprError,
  isWalked,
  spend,
  type Budget,
  type Value,
} from "./budget.js";

/** The names an expression can see, by name. */
export type Scope = Record<string, Value>;

/**
 * A variable of a function's body. The functions inside that body and every
 * round of a loop in it share the variable itself, not a copy of its value.
 */
export class Variable {
  /** Its value; nothing to be read until `isSet`. */
  value: Value = undefined;

  /**
   * Whether its declaration has run. Before that JavaScript refuses to read it.
   */
  isSet = false;

  /** Whether other code can see it by now, so that it must not change. */
  isShared = false;

  /**
   * Makes a variable that has no value yet.
   *
   * @param isConstant - Whether it was declared with `const`.
   */
  constructor(readonly isConstant: boolean) {}
}

/**
 * A name defined outside the expression, by a `{@body const …}` line. It is
 * worked out when it is first read, so a line that no drawing uses can't cause
 * a refusal.
 */
export abstract class Definition {
  /**
   * The value of one of the names it defines.
   *
   * @param name - The name.
   * @returns The value.
   * @throws {ExprError} When the line is refused, each time it is read.
   */
  abstract read(name: string): Value;
}

/**
 * What `new Set(…)` makes. It keeps its items in a list as well, so that a loop
 * over it goes on with what is added meanwhile, as in JavaScript.
 */
export class DrawingSet {
  /** The items, in the order they were added. */
  readonly #items: Value[] = [];

  /** The same items, to find one at once. */
  readonly #known = new Set<Value>();

  /**
   * The items, in the order they were added.
   *
   * @returns The set's own list, which only `add` may change.
   */
  get items(): readonly Value[] {
    return this.#items;
  }

  /**
   * Adds an item, unless the set has it.
   *
   * @param item - Any value.
   */
  add(item: Value): void {
    if (this.#known.has(item)) return;
    this.#known.add(item);
    // A set makes a -0 a 0, as in JavaScript.
    this.#items.push(item === 0 ? 0 : item);
  }

  /**
   * Whether an item is in the set; NaN equals itself here.
   *
   * @param item - Any value.
   * @returns True when it was added before.
   */
  has(item: Value): boolean {
    return this.#known.has(item);
  }

  /** What JavaScript shows when a set becomes text: `[object Set]`. */
  readonly [Symbol.toStringTag] = "Set";

  /**
   * What JSON shows of a set: nothing, or its size when a list of keys for
   * `JSON.stringify` names it. That is why the size can be read from the result
   * but isn't listed. Without this method, such a list could ask for the other
   * members of this class. A drawing's replacer still gets the set itself
   * (`boundedStringify` in expr.ts).
   *
   * @returns An object that holds the size and lists nothing.
   */
  toJSON(): object {
    return Object.defineProperty({}, "size", { value: this.#items.length });
  }
}

/** What a pair of `entries()` counts for: itself, its place and its item. */
const PAIR_SIZE = 3;

/**
 * What `keys()`, `values()` and `entries()` of an array give: a way to go
 * through the array once. As in JavaScript it holds no copy, so it gives what
 * the array holds when it is asked, and a loop that stops early leaves the rest
 * for the next one.
 */
export class ListIterator {
  /** What it goes through, or null once the end was reached. */
  #list: ArrayLike<Value> | null;

  /** The place of the next item. */
  #place = 0;

  /** What it gives for each place. */
  readonly #kind: "keys" | "values" | "entries";

  /**
   * Starts before the first item.
   *
   * @param list - What to go through. It may change meanwhile.
   * @param kind - What to give: each place, each item, or pairs of the two.
   */
  constructor(
    list: ArrayLike<Value>,
    kind: "keys" | "values" | "entries" = "values",
  ) {
    this.#list = list;
    this.#kind = kind;
  }

  /**
   * How many items are left, if the array stays as it is.
   *
   * @returns The count.
   */
  get left(): number {
    return Math.max(0, (this.#list?.length ?? 0) - this.#place);
  }

  /**
   * The next item.
   *
   * The place moves on by one with every call. The end is final: the list is
   * let go, as JavaScript does, so items added later are not given.
   *
   * @param budget - The drawing's budget, charged for a pair.
   * @returns The item in an object, as it may be undefined itself, or undefined
   *   at the end. After that no call gives one, even when the array grew.
   * @throws {ExprError} With `too-much-work` when the budget runs out.
   */
  next(budget: Budget): { item: Value } | undefined {
    if (this.#list === null || this.#place >= this.#list.length) {
      this.#list = null;
      return undefined;
    }
    const place = this.#place++;
    if (this.#kind === "keys") return { item: place };
    const item = this.#list[place];
    if (this.#kind === "values") return { item };
    spend(budget, PAIR_SIZE);
    return { item: [place, item] };
  }

  /**
   * Everything that is left.
   *
   * This is what spreading an iterator needs. The count is known, so the whole
   * cost is charged at once and before the copy is made.
   *
   * @param budget - The drawing's budget, charged for all of it first.
   * @returns The items in a new array. The next call gives none.
   * @throws {ExprError} With `too-much-work` when the budget runs out.
   */
  takeAll(budget: Budget): Value[] {
    const length = this.left;
    const list = this.#list ?? [];
    const start = this.#place;
    this.#list = null;
    const isPaired = this.#kind === "entries";
    spend(budget, length * (isPaired ? PAIR_SIZE : 1));
    if (this.#kind === "keys")
      return Array.from({ length }, (_, i) => start + i);
    const items = Array.from({ length }, (_, i) => list[start + i]);
    return isPaired ? items.map((item, i) => [start + i, item]) : items;
  }

  /**
   * What JavaScript shows when an iterator becomes text: `[object Array
   * Iterator]`.
   */
  readonly [Symbol.toStringTag] = "Array Iterator";

  /**
   * What JSON shows of an iterator, as for a set.
   *
   * @returns An empty object.
   */
  toJSON(): object {
    return {};
  }
}

/**
 * What `Array(5)` gives before it is filled: an array of five places with
 * nothing in them.
 *
 * In JavaScript its `map` calls nothing, which surprises people. Here it has
 * only the uses that make sense: filling it, spreading it, joining it, looping
 * over it and asking for its keys or length. Any other use is refused, so code
 * that takes an array has to ask first whether it is one of these.
 *
 * It is a real array with holes, as in JavaScript, because filling it has to
 * change the array that the drawing already holds and not give another one:
 * after `const a = Array(2); const b = a; a.fill(7)` both names see the sevens.
 * Once no place is empty any more, `fillPlaces` turns this same object into an
 * ordinary array. While only a part is filled, the rest can still be filled, and
 * spreading or looping gives undefined for what is empty.
 */
export class EmptyPlaces extends Array<Value> {
  /** How many places have nothing in them yet. */
  #empty: number;

  /**
   * Makes the places.
   *
   * @param length - How many, a whole number already charged for.
   */
  constructor(length: number) {
    super(length);
    this.#empty = length;
  }

  /**
   * Whether nothing was filled so far.
   *
   * @returns True for the places as `Array(n)` made them.
   */
  get isUntouched(): boolean {
    return this.#empty === this.length;
  }

  /**
   * Puts one value in every place from one to another.
   *
   * Every place of the stretch is asked whether it was empty, so that filling
   * it again counts it only once. That is no more work than the filling itself,
   * which the caller has charged. When no empty place is left, the object gets
   * the prototype of an ordinary array and is one from then on, also for
   * whoever had it before. `Array(0)` has none from the start, so any filling
   * turns it into `[]`.
   *
   * @param value - The value.
   * @param start - The first place.
   * @param end - The place after the last one; nothing is filled when it is not
   *   past `start`.
   */
  fillPlaces(value: Value, start: number, end: number): void {
    for (let place = start; place < end; place++) {
      if (!(place in this)) this.#empty--;
      this[place] = value;
    }
    if (this.#empty === 0) Object.setPrototypeOf(this, Array.prototype);
  }

  /**
   * Refuses to become text. JavaScript would call this for a text.
   *
   * @returns Nothing: it always throws.
   * @throws {ExprError} With `bad-type`.
   */
  override toString(): string {
    throw refusedPlaces();
  }
}

/**
 * The refusal of an `Array(5)` used before it is filled.
 *
 * @returns The error, to be thrown.
 */
export const refusedPlaces = () =>
  new ExprError("Array(n) must be filled before it is used", "bad-type");

/**
 * The arrays, objects and sets that must not change any more, and the scopes
 * whose names were all marked so.
 */
const SHARED = new WeakSet<object>();

/**
 * The names each of the drawing's own functions can see. A value that holds a
 * function also holds all of them.
 */
const FUNCTION_SCOPES = new WeakMap<object, Scope>();

/**
 * Remembers what a function of the drawing can see, for `share`.
 *
 * @param fn - The function.
 * @param scope - The names around it.
 */
export function noteScope(fn: object, scope: Scope): void {
  FUNCTION_SCOPES.set(fn, scope);
}

/**
 * Marks one array or object as never to be changed, without what is in it.
 *
 * @param container - The array or object.
 */
export function markShared(container: object): void {
  SHARED.add(container);
}

/**
 * Marks everything that can be reached from a value as never to be changed: the
 * arrays and objects in it, and the variables its functions can see.
 *
 * What is marked already is not gone through again, and that includes the names
 * a function sees. So all calls together do no more work than making the values
 * did, which was charged, and a loop over a thousand functions costs nothing
 * extra here. A scope is complete by the time a function made in it is shared,
 * so no name can be missed.
 *
 * @param value - The value of a definition, or an item of a loop around a
 *   drawing.
 */
export function share(value: Value): void {
  const waiting: Value[] = [value];
  while (waiting.length > 0) {
    const next = waiting.pop();
    if (typeof next === "function") {
      const scope = FUNCTION_SCOPES.get(next);
      if (!scope || SHARED.has(scope)) continue;
      SHARED.add(scope);
      for (const name of Object.values(scope)) waiting.push(name);
    } else if (next instanceof Variable) {
      if (next.isShared) continue;
      next.isShared = true;
      waiting.push(next.value);
    } else if (typeof next === "object" && next !== null && !SHARED.has(next)) {
      SHARED.add(next);
      const items: readonly Value[] = Array.isArray(next)
        ? // isArray gives any[]; its items may be anything.
          (next as Value[])
        : next instanceof DrawingSet
          ? next.items
          : Object.values(next);
      // One at a time: a spread into push() fills the stack for a long list.
      for (const item of items)
        if (item !== null && /^(?:object|function)$/.test(typeof item))
          waiting.push(item);
    }
  }
}

/**
 * Refuses to change an array, object or set that other code can see, or
 * anything while JSON is written from it.
 *
 * @param container - What is about to change.
 * @param budget - The drawing's budget.
 * @throws {ExprError} With `blocked`.
 */
export function requireOwn(container: object, budget: Budget): void {
  if (isWalked(budget, EVERYTHING))
    throw new ExprError("Nothing can be changed here", "blocked");
  if (SHARED.has(container) || Object.isFrozen(container))
    throw new ExprError(
      "Only an array or object made in the same place can be changed; " +
        "copy it first, as in [...list].sort()",
      "blocked",
    );
}

/**
 * Refuses to make an array longer or shorter that is not the drawing's own, or
 * that a `map` or the like is walking at this moment.
 *
 * @param list - The array.
 * @param budget - The drawing's budget.
 * @throws {ExprError} With `blocked`.
 */
export function requireResizable(list: Value[], budget: Budget): void {
  requireOwn(list, budget);
  if (isWalked(budget, list))
    throw new ExprError(
      "An array cannot become longer or shorter while it is walked",
      "blocked",
    );
}
