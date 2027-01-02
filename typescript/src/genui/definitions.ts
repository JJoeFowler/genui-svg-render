/**
 * The `{@body const name = …}` lines ChatGPT writes before a drawing or inside
 * it. Each is read once and worked out only when a drawing asks for one of its
 * names: a line that no drawing needs can neither cost anything nor cause a
 * refusal, however broken it is.
 */
import {
  asRefusal,
  chargeNames,
  drawingBudget,
  ExprError,
  MAX_DEPTH,
  spend,
  type Budget,
  type Value,
} from "./budget.js";
import { Definition, share, Variable, type Scope } from "./containers.js";
import {
  definitionsNow,
  IDENTIFIER,
  parseDefinition,
  runDefinition,
  useDefinitions,
  type Resolver,
} from "./expr.js";
import { lastBefore } from "./places.js";
import { withSeed } from "./random.js";

/** One such line, read but not worked out. */
export interface WrittenDefinition {
  /** What follows the word `@body`. */
  src: string;

  /** The names it defines. */
  names: string[];

  /** Its statements, or why it could not be read. */
  parsed: ReturnType<typeof parseDefinition> | ExprError;
}

/**
 * The first name or names a line gives a value to, for one that can't be read
 * as a whole.
 */
const FIRST_NAMES =
  /^(?:const|let|function)\s*(\[[^\]=]*\]|\{[^}=]*\}|[A-Za-z_$][\w$]*)/;

/**
 * Reads a definition.
 *
 * The line is parsed once here and run later, once for each drawing that needs
 * it. A line that can't be parsed must still be known by its names: a drawing
 * that uses one is then told why the line was refused, not that the name is
 * unknown. Those names are found with a simple pattern, the first name or the
 * names in the first brackets.
 *
 * @param src - What follows the word `@body`.
 * @returns The definition. One that is refused keeps its refusal, for whoever
 *   uses a name of it.
 */
export function readDefinition(src: string): WrittenDefinition {
  try {
    const parsed = parseDefinition(src, drawingBudget());
    return { src, names: parsed.names.map(({ name }) => name), parsed };
  } catch (error) {
    const refusal = asRefusal(error);
    const first = FIRST_NAMES.exec(src.trim())?.[1] ?? "";
    const names = first
      .split(/[^\w$]+/)
      .filter((name) => IDENTIFIER.test(name));
    return { src, names, parsed: refusal };
  }
}

/** A definition with the place where it stands. */
export interface PlacedDefinition {
  /**
   * The place, which only has to grow from one definition to the next: where
   * the tag stands in an answer, or which node of a template it is.
   */
  start: number;

  /** What it defines. */
  written: WrittenDefinition;
}

/**
 * The definitions that stand beside each other: outside all blocks of an
 * answer, in one of its blocks, in a drawing, or in a block of a drawing. They
 * are kept by name and place, to find the one a place means at once.
 */
export class DefinitionList implements Iterable<PlacedDefinition> {
  /** All of them, in order. */
  readonly #all: PlacedDefinition[] = [];

  /** For each name those that give it, in order. */
  readonly #byName = new Map<string, PlacedDefinition[]>();

  /** What setting them up counts for, in names. */
  #setUpCount = 0;

  /** Whether two of them give the same name. */
  #isRepeated = false;

  /**
   * Adds one.
   *
   * @param definition - The definition, which stands after those already there.
   */
  add(definition: PlacedDefinition): void {
    this.#all.push(definition);
    const { names } = definition.written;
    this.#setUpCount += 1 + names.length;
    for (const name of names) {
      const same = this.#byName.get(name);
      if (same) {
        same.push(definition);
        this.#isRepeated = true;
      } else this.#byName.set(name, [definition]);
    }
  }

  /**
   * All of them, in order.
   *
   * @returns An iterator of the definitions with their places.
   */
  [Symbol.iterator](): Iterator<PlacedDefinition> {
    return this.#all[Symbol.iterator]();
  }

  /**
   * What setting them up counts for, in names: one for each definition and one
   * for each name it gives. A line that can't be read gives none, and a loop
   * could hold thousands of those.
   *
   * @returns The count; 0 when there is none.
   */
  get setUpCount(): number {
    return this.#setUpCount;
  }

  /**
   * Whether two give the same name, so that a name means something else at
   * another place.
   *
   * @returns False when every place sees the same definitions.
   */
  get isRepeated(): boolean {
    return this.#isRepeated;
  }

  /**
   * The names they give.
   *
   * @returns Each name once.
   */
  get names(): Iterable<string> {
    return this.#byName.keys();
  }

  /**
   * The definition that a name stands for at a place.
   *
   * @param name - The name.
   * @param place - The place.
   * @returns The last one of that name before the place. When all stand further
   *   down it is the first of them, and undefined when none has the name.
   */
  nearest(name: string, place: number): PlacedDefinition | undefined {
    const all = this.#byName.get(name);
    return all && lastBefore(all, place);
  }
}

/**
 * The definitions of one `DefinitionList` while a drawing runs, which are
 * worked out at most once for it.
 *
 * It belongs to one budget, and for a block to one round of a loop.
 */
export class RunningDefinitions {
  /** Those a name was asked for so far. */
  readonly #found = new Map<PlacedDefinition, LazyDefinition>();

  /**
   * Keeps what every definition of the list needs.
   *
   * @param list - The definitions.
   * @param scope - The names they can see besides definitions.
   * @param budget - The drawing's budget.
   * @param seed - What decides their random numbers, together with the place of
   *   each; null to use those of the code that asks for them.
   */
  constructor(
    readonly list: DefinitionList,
    private readonly scope: Scope,
    private readonly budget: Budget,
    private readonly seed: string | null,
  ) {}

  /**
   * The definition that a name stands for at a place of the list.
   *
   * It sees the names at the place where it is written itself, not where it is
   * used. One that was found before is the same object, so its line runs once.
   *
   * @param name - The name.
   * @param place - Where the name is read.
   * @param outside - The place of the whole list among the definitions around
   *   it.
   * @returns The definition, or undefined when the list has none of that name.
   */
  find(
    name: string,
    place: number,
    outside: DefinitionPlace | null,
  ): LazyDefinition | undefined {
    const nearest = this.list.nearest(name, place);
    if (!nearest) return undefined;
    let definition = this.#found.get(nearest);
    if (!definition) {
      const { start, written } = nearest;
      definition = new LazyDefinition(
        written,
        this.scope,
        this.budget,
        new DefinitionPlace(this, start, outside).find,
        this.seed === null ? null : `${this.seed}:${String(start)}`,
      );
      this.#found.set(nearest, definition);
    }
    return definition;
  }
}

/**
 * How far apart the places are that keep what was looked up through them, in
 * levels of blocks.
 *
 * A loop inside 60 blocks makes a new place in each round, and each would ask all
 * 60 levels again, which no budget counts. With this it meets a place that
 * knows the answer after a few. Were it kept at all levels, an answer with many
 * names would fill the memory with 60 copies of each.
 */
const LEVELS_APART = 8;

/**
 * A place among definitions, which decides what the names read there mean.
 *
 * Repeating a name is a mistake in JavaScript, but ChatGPT does it: an answer
 * defines `scale` again for its next drawing. So the definitions are read from
 * the top to the bottom, in an answer, in a block and in a drawing alike. A name
 * means the last definition before the place where it is read, and the first one
 * further down when there is none before. A definition is such a place, too. What
 * it reads means the same wherever it is used, and a function that it makes
 * keeps what it could see.
 *
 * The definitions of a block come before those around it. Of these it sees what
 * the block itself does, since none of them stands inside the block.
 */
export class DefinitionPlace {
  /**
   * What the names read here stood for, for the next time they are read.
   * Undefined is kept as well: most names are no definition.
   */
  readonly #known = new Map<string, LazyDefinition | undefined>();

  /** How many places are around this one. */
  readonly #level: number;

  /**
   * Keeps where the place is.
   *
   * @param layer - The definitions beside the place.
   * @param start - Where it is among them.
   * @param outside - The place of all of these among the definitions around
   *   them, or null.
   */
  constructor(
    private readonly layer: RunningDefinitions,
    private readonly start: number,
    private readonly outside: DefinitionPlace | null,
  ) {
    this.#level = outside ? outside.#level + 1 : 0;
  }

  /**
   * Finds what a name means here.
   *
   * The places around it are gone through in a loop and not by one asking the
   * next: blocks nest 63 deep in an answer and again in a drawing, which would
   * take too much of the call stack.
   *
   * The loop stops at the first place that has the name or was asked for it
   * before. What it found is kept here and at every eighth level it went
   * through (`LEVELS_APART`), since a name means the same at all of these.
   *
   * @param name - The name.
   * @returns The definition, or undefined.
   */
  readonly find: Resolver = (name) => {
    const before = this.#known.get(name);
    if (before || this.#known.has(name)) return before;
    let found = this.layer.find(name, this.start, this.outside);
    const passed: DefinitionPlace[] = [this];
    for (let at = this.outside; at && !found; at = at.outside) {
      found = at.#known.get(name);
      if (found || at.#known.has(name)) break;
      found = at.layer.find(name, at.start, at.outside);
      if (at.#level % LEVELS_APART === 0) passed.push(at);
    }

    for (const place of passed) place.#known.set(name, found);
    return found;
  };

  /**
   * Another place beside the same definitions.
   *
   * @param start - Where it is.
   * @returns The place; the same one when no name is defined twice, since then
   *   all places see the same.
   */
  moveTo(start: number): DefinitionPlace {
    return this.layer.list.isRepeated
      ? new DefinitionPlace(this.layer, start, this.outside)
      : this;
  }
}

/** What the code at some place of a drawing or an answer can see. */
export interface Surroundings {
  /** The names that are no definitions. */
  scope: Scope;

  /** The place among the definitions, or null when there are none at all. */
  place: DefinitionPlace | null;
}

/**
 * Goes in among the definitions of a block, a drawing or an answer.
 *
 * Nothing is worked out yet. The definitions are not put into the scope, which
 * each function call copies, but are looked up after it. So the names they give
 * again are taken out of the scope, where they would hide the definitions.
 *
 * @param list - The definitions, charged for each and for its names.
 * @param start - Where among them the code stands.
 * @param around - What the code around the block can see.
 * @param budget - The drawing's budget.
 * @param seed - What decides the random numbers of the definitions, as for
 *   `RunningDefinitions`.
 * @returns What can be seen there; the same as around it for an empty list.
 * @throws {ExprError} With `too-much-work` when the budget runs out.
 */
export function enterDefinitions(
  list: DefinitionList,
  start: number,
  around: Surroundings,
  budget: Budget,
  seed: string | null = null,
): Surroundings {
  if (list.setUpCount === 0) return around;
  chargeNames(budget, list.setUpCount);
  const scope = withoutNames(list.names, around.scope, budget);
  const layer = new RunningDefinitions(list, scope, budget, seed);
  return { scope, place: new DefinitionPlace(layer, start, around.place) };
}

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
  names: Iterable<string>,
  scope: Scope,
  budget: Budget,
): Scope {
  const hidden = Array.from(names).filter((name) => name in scope);
  if (hidden.length === 0) return scope;
  chargeNames(budget, Object.keys(scope).length);
  // No names but its own, as every scope; create gives any.
  const left: Scope = Object.assign(Object.create(null) as Scope, scope);
  for (const name of hidden) Reflect.deleteProperty(left, name);
  return left;
}

/**
 * A definition for one drawing, worked out the first time it is read.
 *
 * It sees the names where it is written, not where it is used: a drawing with a
 * `scale` of its own changes nothing for a line before the drawing that uses
 * the answer's `scale`.
 */
export class LazyDefinition extends Definition {
  /** The names with their values, once they are worked out. */
  #made: Scope | undefined;

  /** Whether it is being worked out right now. */
  #isRunning = false;

  /**
   * Keeps what is needed to work it out later.
   *
   * @param written - The line.
   * @param scope - The names it can see that are no definitions.
   * @param budget - The drawing's budget, which pays for it.
   * @param resolver - Finds the definitions it can see.
   * @param seed - What decides its random numbers, so that it comes to the same
   *   value for each drawing; null to use those of the code that asks for it.
   */
  constructor(
    private readonly written: WrittenDefinition,
    private readonly scope: Scope,
    private readonly budget: Budget,
    private readonly resolver: Resolver,
    private readonly seed: string | null,
  ) {
    super();
  }

  /**
   * The value of one of its names.
   *
   * A refusal is not kept. It ends the drawing, and the next drawing that reads
   * the same definition, through a function that a loop around both made, may
   * have more work left for it.
   *
   * @param name - The name.
   * @returns The value.
   * @throws {ExprError} When the line is refused, or with `unknown-name` when
   *   it needs its own value.
   */
  read(name: string): Value {
    this.#made ??= this.workOut();
    const variable = this.#made[name];
    return variable instanceof Variable ? variable.value : undefined;
  }

  /**
   * Runs the line. What it made can't be changed by anything afterwards.
   *
   * What the names of the line mean is set for the time it runs and put back
   * afterwards, also after a refusal, because it runs in the middle of an
   * expression of the drawing. A definition that needs itself would never end,
   * so one that is asked for while it runs is refused. Each one inside another
   * counts as a call does, since a chain of thousands would fill the stack.
   *
   * With a seed, `Math.random()` gives the numbers of a sequence that starts
   * anew here (random.ts). Another definition that it needs has its own, so it
   * doesn't matter which of them a drawing asks for first. A function that it
   * makes and that a drawing calls later is the drawing's code by then, and gets
   * other numbers with each call, as in JavaScript.
   *
   * @returns The names with their values.
   * @throws {ExprError} As `read` does.
   */
  private workOut(): Scope {
    const { written, scope, budget, resolver, seed } = this;
    const { parsed } = written;
    if (parsed instanceof ExprError) throw parsed;
    if (this.#isRunning)
      throw new ExprError(
        `${written.names.join(", ")} is defined by itself`,
        "unknown-name",
      );
    if (budget.depth >= MAX_DEPTH)
      throw new ExprError("Definitions nested too deeply", "too-deep");
    const resolverBefore = definitionsNow(budget);
    budget.depth++;
    this.#isRunning = true;
    useDefinitions(budget, resolver);
    try {
      spend(budget, written.src.length);
      const run = () => runDefinition(parsed, scope, budget);
      const made = seed === null ? run() : withSeed(seed, run);
      for (const name of written.names) share(made[name]);
      return made;
    } finally {
      useDefinitions(budget, resolverBefore);
      this.#isRunning = false;
      budget.depth--;
    }
  }
}
