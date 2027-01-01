/**
 * The `{@body const name = …}` lines ChatGPT writes before a drawing or inside
 * it. Each is read once and worked out only when a drawing asks for one of its
 * names: a line that no drawing needs can neither cost anything nor cause a
 * refusal, however broken it is.
 */
import {
  asRefusal,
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
   * @param scope - The names it can see. More may be added until it is read.
   * @param budget - The drawing's budget, which pays for it.
   * @param resolver - Finds the definitions around it that are in no scope;
   *   those the code that runs now can see, when left out.
   */
  constructor(
    private readonly written: WrittenDefinition,
    private readonly scope: Scope,
    private readonly budget: Budget,
    private readonly resolver: Resolver = definitionsNow(budget),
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
   * @returns The names with their values.
   * @throws {ExprError} As `read` does.
   */
  private workOut(): Scope {
    const { written, scope, budget, resolver } = this;
    if (written.parsed instanceof ExprError) throw written.parsed;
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
      const made = runDefinition(written.parsed, scope, budget);
      for (const name of written.names) share(made[name]);
      return made;
    } finally {
      useDefinitions(budget, resolverBefore);
      this.#isRunning = false;
      budget.depth--;
    }
  }
}
