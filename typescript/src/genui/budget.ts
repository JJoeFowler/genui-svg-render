/**
 * The limit on how much work one drawing may do, the size its values count for,
 * and the one error a refusal is.
 *
 * These are counted allowances: exact, and the same on every computer and in
 * the Python package. What they take in seconds and bytes depends on the
 * computer and is measured nowhere here. The prices below are chosen so that
 * both stay in proportion, and the documentation says what was measured. A hard
 * limit on time or memory is for the calling program to set, around the whole
 * conversion.
 *
 * The rule for every change: whatever loops, copies, sets up, keeps, looks up
 * or writes something whose amount the drawing decides is charged here first,
 * steps for the time and size for the memory. These are the places, and what
 * pays for each:
 *
 * - Expressions and statements: a step for each node, statement, loop round and
 *   place in a pattern, a hole included; `FUNCTION_COST` for a function made.
 * - Calls: what the function walks before it runs, and what it gives back
 *   (`callCost` in expr.ts, and the methods in methods.ts).
 * - Slow calculations: more steps than one for a power and for each built-in
 *   function that takes much longer than the others (prices.ts).
 * - Values: every array, object, text, set and `Array(n)` when it is made, a
 *   spread for what it copies, `NEW_KEY_COST` for a property name worked out as
 *   the drawing runs, and `logicalSize` for walking one again.
 * - Scopes: the names copied for a call, a block or a round, and the
 *   definitions set up in it (`chargeNames`).
 * - The template: the nodes of a body each time it is run (`chargePlaces`), the
 *   list of an `{#each}` when it is copied, and the names in a `style`.
 * - The markup: its own limit while it is written, each long text before it is
 *   escaped (`chargeScan`), an array or a `style` from outside the drawing
 *   before it is walked, and its length before it is finished as an SVG. What
 *   shows nothing is not kept.
 * - A whole answer: `ROUND_COST` for each round kept, a part for each drawing
 *   and block, and the length of each SVG kept.
 *
 * What is done only once for a text, such as reading it, is bounded by the
 * longest text allowed and needs no charge. A whole answer has a single budget
 * object. A drawing gets a part of what is in it, and never a second object: a
 * function can outlive the loop that made it, and would go on with the budget
 * of that loop, which nobody counts any more.
 */

/**
 * Why a drawing was refused, for a program to act on: a message's wording may
 * change in any version, and these never do. `docs/drawings/error-codes.md` says
 * what each one means.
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
 * How many characters of a refusal's message are kept. It can quote a name that
 * the drawing made a million characters long, and an answer keeps the refusal
 * of each of its drawings.
 */
const MAX_MESSAGE = 200;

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
   * @param message - What was refused, for a person. Only the start of a long
   *   one is kept.
   * @param code - Why, for a program.
   */
  constructor(
    message: string,
    readonly code: RefusalCode,
  ) {
    super(
      message.length <= MAX_MESSAGE
        ? message
        : // Put together anew, since an engine may keep the whole text for a part
          // that was only cut out.
          `${Array.from(message.slice(0, MAX_MESSAGE)).join("")}…`,
    );
  }
}

/**
 * An error as the refusal it stands for, which can be kept.
 *
 * It is always a new one, made where it is caught. An engine such as V8 keeps
 * the functions that were running when an error was made until its stack is
 * read, and with those of a drawing everything the drawing had built.
 *
 * @param error - Anything that was thrown while a drawing was read or run.
 * @returns A refusal with the same message and code. Any other error gets the
 *   code `native-error`, such as one for a call stack that is full.
 */
export const asRefusal = (error: unknown): ExprError =>
  new ExprError(
    error instanceof Error ? error.message : String(error),
    error instanceof ExprError ? error.code : "native-error",
  );

/**
 * Runs the work of a public function, so that whatever goes wrong in it reaches
 * the caller as a refusal of its own (`asRefusal`).
 *
 * @param work - Runs something of a drawing. The caller's own mistakes, such as
 *   a wrong `maxSteps`, have to be found before.
 * @returns What `work` returns.
 * @throws {ExprError} For everything `work` throws.
 */
export function refusing<T>(work: () => T): T {
  try {
    return work();
  } catch (error) {
    // The old error is what must not be kept, so it is no `cause` either.
    throw asRefusal(error);
  }
}

/** Any value an expression can produce: whatever JavaScript would give. */
export type Value = unknown;

/**
 * A function an expression can call, once `typeof` has shown that it is one.
 */
export type Callable = (...given: Value[]) => Value;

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

  /** How deeply functions are calling each other right now. */
  depth: number;
}

/**
 * How many steps a drawing may take when the caller doesn't say. The library is
 * there to show what ChatGPT showed, and its drawings can be elaborate, so this
 * is high on purpose: five times what the heaviest real drawing known needs.
 * That is cases/gallery/celestial-engine.genui, with 16.7 million. Most need
 * less than a hundredth of the limit.
 */
const DEFAULT_MAX_STEPS = 85_000_000;

/**
 * The size of what one drawing may make. It stands for the memory, so unlike
 * the steps it is no choice of the caller's.
 */
const MAX_SIZE = 8_000_000;

/**
 * A fresh budget.
 *
 * @param maxSteps - How many steps it allows: a whole number from 1 up to 2^53 -
 *   1, the last one that can be counted down to one by one. There is no value
 *   for "no limit", because a drawing can go on without end.
 * @returns A new budget, which one drawing uses up.
 * @throws {RangeError} For anything else.
 */
export function drawingBudget(maxSteps: number = DEFAULT_MAX_STEPS): Budget {
  if (!Number.isSafeInteger(maxSteps) || maxSteps < 1)
    throw new RangeError(
      `maxSteps must be a whole number from 1 to ${String(Number.MAX_SAFE_INTEGER)}, not ${String(maxSteps)}`,
    );
  return { steps: maxSteps, size: MAX_SIZE, depth: 0 };
}

/**
 * Arrow functions nested deeper than this are refused, long before the call
 * stack runs out.
 */
export const MAX_DEPTH = 64;

/**
 * What the library remembers about one drawing while it runs. It hangs on the
 * drawing's budget, which every part is given anyway, and goes with it.
 */
interface DrawingState {
  /** The size of each array and object measured since the last change. */
  sizes: WeakMap<object, number>;

  /**
   * The arrays among those in `sizes` that hold a function, themselves or in an
   * array inside them. Their text would hold that function's source, which here
   * is this library's own compiled code and not what the drawing wrote.
   */
  holdsFunction: WeakSet<object>;

  /** Whether the drawing has changed an array or object it made. */
  hasChanged: boolean;

  /** How often it did, for `changeCount`. */
  changes: number;

  /** Whether it did so since `sizes` was last emptied. */
  isStale: boolean;

  /**
   * The arrays a built-in is walking now, such as that of a `map`, the
   * innermost last.
   */
  walked: Value[];
}

/** Each drawing's state, by its budget. */
const STATES = new WeakMap<Budget, DrawingState>();

/**
 * Forgets what is remembered about the drawing before, for the next one of an
 * answer. They share a budget, and a drawing must cost the same wherever it
 * stands: from the first change on, measuring a value is charged.
 *
 * @param budget - The answer's budget, with nothing of a drawing running.
 */
export function forgetState(budget: Budget): void {
  STATES.delete(budget);
}

/**
 * The state of a drawing, made when it is first asked for.
 *
 * It holds what has to be remembered while a drawing runs but is no part of the
 * budget a caller can see: the sizes worked out so far, whether they may be
 * wrong by now, and the lists being walked. A `WeakMap` keeps it, so it goes
 * away with the budget.
 *
 * @param budget - The drawing's budget.
 * @returns The same object each time.
 */
function stateOf(budget: Budget): DrawingState {
  let state = STATES.get(budget);
  if (!state) {
    state = {
      sizes: new WeakMap(),
      holdsFunction: new WeakSet(),
      hasChanged: false,
      changes: 0,
      isStale: false,
      walked: [],
    };
    STATES.set(budget, state);
  }
  return state;
}

/**
 * Notes that the drawing put something into one of its arrays or objects, or
 * took something out. Every size worked out before may be wrong now, because
 * another array can hold the changed one, so all are worked out again when they
 * are next needed.
 *
 * @param budget - The drawing's budget.
 */
export function noteChange(budget: Budget): void {
  const state = stateOf(budget);
  state.hasChanged = true;
  state.changes++;
  state.isStale = true;
}

/**
 * How many changes `noteChange` has been told of. A method that calls the
 * drawing's own code compares it with the count before, to see whether that code
 * changed anything.
 *
 * @param budget - The drawing's budget.
 * @returns The count, which only ever grows while a drawing runs.
 */
export const changeCount = (budget: Budget): number => stateOf(budget).changes;

/**
 * Runs a built-in that walks an array while it calls the drawing's own code.
 * Meanwhile nothing may be added to that array or taken from it.
 *
 * @param budget - The drawing's budget.
 * @param list - What the built-in walks.
 * @param run - Calls the built-in.
 * @returns What `run` returns.
 */
export function whileWalking<T>(budget: Budget, list: Value, run: () => T): T {
  const { walked } = stateOf(budget);
  walked.push(list);
  try {
    return run();
  } finally {
    walked.pop();
  }
}

/**
 * What to give `whileWalking` when nothing at all may change meanwhile, because
 * the built-in walks everything inside its value.
 */
export const EVERYTHING = Symbol("everything");

/**
 * Whether a built-in is walking an array right now.
 *
 * @param budget - The drawing's budget.
 * @param list - The array about to become longer or shorter, or `EVERYTHING`.
 * @returns True inside the callback of a `map` over that array, for example.
 */
export const isWalked = (budget: Budget, list: Value): boolean =>
  stateOf(budget).walked.includes(list);

/**
 * What a function held in an array or object counts for: as text it is its
 * source, hundreds of characters.
 */
const FUNCTION_SIZE = 32;

/**
 * Whether a value's own items count: an array or an ordinary object.
 *
 * @param value - Any object.
 * @returns False for a set, an iterator, empty places or `Math`.
 */
function isList(value: object): boolean {
  if (Array.isArray(value)) return true;
  const prototype: unknown = Object.getPrototypeOf(value);
  return prototype === Object.prototype || prototype === null;
}

/**
 * Whether a value takes one place and holds nothing, so that putting another
 * such value in its place leaves every size as it was.
 *
 * @param value - Any value.
 * @returns True for numbers, booleans, null and undefined.
 */
export const isSmall = (value: Value): boolean =>
  value === null || !/^(?:object|string|function)$/.test(typeof value);

/**
 * How many values an array or object stands for: one for itself plus the size
 * of everything it holds, counted once per place it appears, so `[a, a, a]`
 * stands for three times `a`. An item counts for at least one, because an empty
 * text takes a place too. The size is kept per object, so working out that of a
 * new array costs only its own items. Charging this when an array or object is
 * made keeps every value an expression holds within the budget, which bounds
 * the work of a native call that walks it (`JSON.stringify`, `flat`, `join`):
 * shared arrays nested inside each other can no longer stand for far more than
 * was paid for.
 *
 * A drawing that changes its arrays makes the kept sizes wrong, and they are
 * worked out again. From then on that is charged too: otherwise a loop that
 * changes one array and measures a long one on each round would work for free.
 *
 * Measuring can also be all that happens to a value, as when an array is shown:
 * nobody charges its size then. A list around a drawing is seen by thousands of
 * drawings, and each measures it anew, so for such a value the walk is charged
 * in any case. So is a walk that ends in a refusal, because the next drawing
 * may do the same again.
 *
 * What a walk that ends in a refusal has measured until then depends on the
 * order it goes in, and so does its charge. So the order is fixed: an object's
 * properties come in the order of `Object.values`, which is numbers first, and
 * of several containers not measured yet the last one is done first. Each is
 * looked at twice, once to find the containers in it and once to add them up. A
 * container that is found inside another one while that one is being added up
 * can only be one that holds it.
 *
 * @param v - Any value.
 * @param budget - The drawing's budget.
 * @param isWalkPaid - Whether the caller charges the size this returns, or has
 *   charged it, which pays for the walk as well.
 * @returns A string's length, 1 for any other value that holds nothing, and for
 *   a container 1 more than all that is in it, but at most `PAST_ANY_BUDGET`.
 * @throws {ExprError} With `too-deep` for a value that holds itself, or
 *   `too-much-work` when the budget runs out.
 */
export function logicalSize(
  v: Value,
  budget: Budget,
  isWalkPaid = true,
): number {
  if (typeof v === "string") return v.length;
  if (v === null || typeof v !== "object") return 1;
  const state = stateOf(budget);
  if (state.isStale) {
    state.sizes = new WeakMap();
    state.holdsFunction = new WeakSet();
    state.isStale = false;
  }
  const { sizes, holdsFunction, hasChanged } = state;
  const known = sizes.get(v);
  if (known !== undefined) return known;

  /** How many places the containers measured here have, for the charge. */
  let places = 0;
  /** How many places were looked at in those that are not measured yet. */
  let openPlaces = 0;
  /** The containers whose own containers have been put before them. */
  const opened = new Set<object>();
  // From the inside out, without recursion: a chain of arrays can be far longer
  // than the call stack allows.
  const waiting: object[] = [v];
  for (let next = waiting.at(-1); next; next = waiting.at(-1)) {
    if (sizes.has(next)) {
      waiting.pop();
      continue;
    }
    // isArray gives any[]; as Value[] its items are checked like every other
    // value.
    const items: Value[] = Array.isArray(next)
      ? (next as Value[])
      : Object.values(next);
    let size = 1;
    let isReady = true;
    for (const item of items) {
      if (typeof item === "string") size += Math.max(1, item.length);
      else if (typeof item === "function") size += FUNCTION_SIZE;
      else if (item === null || typeof item !== "object") size += 1;
      else {
        const inner = sizes.get(item);
        if (inner !== undefined) size += inner;
        else if (opened.has(next)) {
          chargePlaces(budget, places + openPlaces);
          throw new ExprError("A value holds itself", "too-deep");
        } else {
          waiting.push(item);
          isReady = false;
        }
      }
    }
    if (!isReady) {
      opened.add(next);
      openPlaces += 1 + items.length;
      continue;
    }
    waiting.pop();
    // A caller's value can hold the same list so often that the sum is endless.
    sizes.set(next, Math.min(size, PAST_ANY_BUDGET));
    // A set, an iterator or empty places hold nothing that is looked at.
    if (isList(next)) places += 1 + items.length;
    if (
      Array.isArray(next) &&
      items.some(
        (item) =>
          typeof item === "function" ||
          (typeof item === "object" &&
            item !== null &&
            holdsFunction.has(item)),
      )
    )
      holdsFunction.add(next);
  }
  if (hasChanged || !isWalkPaid) chargePlaces(budget, places);
  return sizes.get(v) ?? 1;
}

/**
 * Whether turning a value into text would write a function's source. An object
 * is always `[object Object]`, whatever it holds.
 *
 * @param v - Any value.
 * @param budget - The drawing's budget.
 * @returns True for a function, and for an array with one in it at any depth.
 */
function isTextOfFunction(v: Value, budget: Budget): boolean {
  if (typeof v === "function") return true;
  if (!Array.isArray(v)) return false;
  // Measuring it looks for functions in it.
  logicalSize(v, budget);
  return stateOf(budget).holdsFunction.has(v);
}

/**
 * Refuses a value whose text would hold a function's source.
 *
 * @param v - The value about to become text.
 * @param budget - The drawing's budget.
 * @throws {ExprError} With the code `bad-type` when `isTextOfFunction` says so.
 */
export function refuseTextOfFunction(v: Value, budget: Budget): void {
  if (isTextOfFunction(v, budget))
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
export function chargeCoercion(budget: Budget, v: Value): void {
  if (v !== null && typeof v === "object")
    spend(budget, logicalSize(v, budget));
  refuseTextOfFunction(v, budget);
}

/**
 * A size no budget can pay, one more than a number can count exactly. Whatever
 * is larger, endless or not a number is taken for this much, so that no such
 * value ever gets into a budget.
 */
export const PAST_ANY_BUDGET = 2 ** 53;

/**
 * Spends steps and `size` items or characters; past the budget the drawing is
 * refused. So is one whose budget is not a number, which is never past 0.
 *
 * What can't be paid uses up everything that was left, whether it asks for a
 * little too much or for an endless amount, as `"x".padEnd(Infinity)` does. So
 * in an answer it takes the same share from the drawings after it. A size from
 * `PAST_ANY_BUDGET` up is refused for any budget, and leaves a fixed number: by
 * plain subtraction an endless one would leave -Infinity, or NaN when a caller
 * gave an endless budget, and large ones would round another way than in the
 * Python package.
 *
 * @param budget - The drawing's budget, which this lowers.
 * @param size - Items or characters about to be made; 0 for a step that makes
 *   none.
 * @param steps - How many steps: 1 for nearly everything, and more for a
 *   calculation that takes as long as several (prices.ts).
 * @throws {ExprError} With `too-much-work` when nothing is left. The budget
 *   then stays below 0, so every later charge fails too.
 */
export function spend(budget: Budget, size = 0, steps = 1): void {
  budget.steps -= steps;
  // Asked this way round, NaN is too much as well.
  budget.size = size < PAST_ANY_BUDGET ? budget.size - size : -PAST_ANY_BUDGET;
  if (!(budget.steps >= 0))
    throw new ExprError(
      "The drawing needs too much work: more steps than maxSteps allows",
      "too-much-work",
    );
  if (!(budget.size >= 0))
    throw new ExprError(
      "The drawing needs too much work: it makes more than the fixed limit " +
        "on size allows",
      "too-much-work",
    );
}

/**
 * What an empty set, or an `Array(n)` before it is filled, counts for besides
 * what is in it. Each takes a few hundred bytes, and a drawing could keep
 * millions of them in one array.
 */
export const CONTAINER_COST = 8;

/**
 * What a property name counts for when the drawing works it out as it runs, as
 * in `o[i / 7] = 0` or `Object.fromEntries(pairs)`, besides its value. The
 * object keeps the name as a text and a place to find it by, about a hundred
 * bytes. A number as the name is charged nowhere else as a text, so without this
 * a loop could fill the memory with names that count for almost nothing. A name
 * that stands in the drawing's code is there only once, however many objects
 * have it.
 */
export const NEW_KEY_COST = 8;

/**
 * How many characters a built-in may compare, search or read as a number for
 * one unit of `size`. It does that natively, far faster than an expression
 * makes characters, so an ordinary label costs nothing extra; only long text
 * looked at over and over adds up.
 */
export const CHARS_PER_UNIT = 64;

/**
 * Charges looking at `chars` characters without making any, before it happens.
 *
 * @param budget - The drawing's budget.
 * @param chars - How many characters may be looked at; fewer than
 *   `CHARS_PER_UNIT` cost nothing.
 * @throws {ExprError} With `too-much-work` when the budget runs out.
 */
export function chargeScan(budget: Budget, chars: number): void {
  if (chars >= CHARS_PER_UNIT)
    spend(budget, Math.floor(chars / CHARS_PER_UNIT));
}

/**
 * How many places of a container a built-in may look at, or names it may copy
 * into a new scope, for one unit of `size`.
 */
const PLACES_PER_UNIT = 8;

/**
 * Charges looking at the places of a container one by one, before it happens.
 *
 * @param budget - The drawing's budget.
 * @param places - How many are looked at; fewer than `PLACES_PER_UNIT` cost
 *   nothing.
 * @throws {ExprError} With `too-much-work` when the budget runs out.
 */
export function chargePlaces(budget: Budget, places: number): void {
  if (places >= PLACES_PER_UNIT)
    spend(budget, Math.floor(places / PLACES_PER_UNIT));
}

/**
 * How many names of a scope are copied at the low price of `PLACES_PER_UNIT`;
 * real drawings have fewer. An object with more takes far longer to copy per
 * name, so each one past them costs a whole unit.
 */
const CHEAP_NAMES = 64;

/**
 * Charges copying `names` names into the scope of a function call or a loop
 * round, before it happens: a function may have hundreds of thousands of
 * parameters, and then every call copies them all.
 *
 * @param budget - The drawing's budget.
 * @param names - How many names the new scope will hold. The first
 *   `CHEAP_NAMES` are charged as `chargePlaces` does.
 * @throws {ExprError} With `too-much-work` when the budget runs out.
 */
export function chargeNames(budget: Budget, names: number): void {
  chargePlaces(budget, Math.min(names, CHEAP_NAMES));
  if (names > CHEAP_NAMES) spend(budget, names - CHEAP_NAMES);
}
