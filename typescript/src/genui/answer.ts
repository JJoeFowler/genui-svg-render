/**
 * Every drawing in a whole ChatGPT answer.
 *
 * An answer is text with drawings in it, and with much that is neither: cards,
 * sliders and tables of the chat page. A drawing often depends on what stands
 * around it, though: `{@body const …}` lines before it, an `{#each}` that
 * repeats it, an `{#if}` that shows one of two. This module finds the drawings
 * and those three things, passes over everything else unread, and gives each
 * drawing what it needs. A drawing whose condition can't be read, or is written
 * as in JSX, is refused: shown anyway, it could be the one that was not meant.
 *
 * It works in two steps: `readAnswer` finds the pieces and nests them, and
 * `Run` goes through them, with one budget for the whole answer. No refusal
 * goes further than the drawings it is about.
 */
import {
  asRefusal,
  chargeNames,
  drawingBudget,
  ExprError,
  refusing,
  spend,
  type Budget,
} from "./budget.js";
import { share, type Scope } from "./containers.js";
import { LazyDefinition, type WrittenDefinition } from "./definitions.js";
import {
  bindItem,
  callerScope,
  evalInDrawing,
  matchBrace,
  startNext,
  useDefinitions,
  type Pattern,
  type Resolver,
} from "./expr.js";
import {
  blockToken,
  defineIn,
  drawTemplate,
  listItems,
  readTemplate,
  withoutNames,
  type DrawingOptions,
  type SvgOptions,
} from "./svg.js";

/** Where a drawing stands in the answer, counted as JavaScript counts text. */
interface Place {
  /** Where its `<svg` starts. */
  start: number;

  /** Where it ends, just after its `</svg>`. */
  end: number;
}

/** One drawing of an answer: its place, and the SVG or why there is none. */
export type AnswerDrawing =
  | (Place & {
      /** The drawing as an SVG file of its own. */
      svg: string;
      error?: undefined;
    })
  | (Place & {
      svg?: undefined;
      /** Why it was refused. */
      error: ExprError;
    });

/** A drawing as it stands in the answer. */
interface WrittenDrawing extends Place {
  /** Tells it from a block among the parts of an answer. */
  type: "drawing";

  /** Its tree, or why it could not be read. */
  template: ReturnType<typeof readTemplate> | ExprError;
}

/** An `{#each}` or `{#if}` around drawings, with what is in it. */
interface AnswerBlock {
  /** Tells it from a drawing among the parts of an answer. */
  type: "block";

  /** Where its tag stands, which decides which definitions it sees. */
  start: number;

  /** What an `{#each}` repeats; null for an `{#if}`. */
  each: {
    src: string;
    item: Pattern;
    names: string[];
    index: string | null;
  } | null;

  /** What is in it: one branch, or those of an `{#if}`, null for `{:else}`. */
  branches: { src: string | null; body: Contents }[];

  /**
   * The drawings and blocks of all branches together, once it is closed.
   * Refusing it goes through these and not through the branches: it can have
   * hundreds of thousands without a drawing, and stand in a loop.
   */
  held: Contents["parts"];

  /** Why nothing in it can be shown, or null. */
  error: ExprError | null;

  /**
   * Whether its tag stands in a drawing that never ends. Then it may be a part
   * of that drawing, and is only text when it never closes.
   */
  isDoubtful: boolean;
}

/** What stands beside each other in the answer or in one of its blocks. */
interface Contents {
  /** The drawings, and the blocks that hold any, in order. */
  parts: (WrittenDrawing | AnswerBlock)[];

  /** The definitions, with their places. */
  definitions: PlacedDefinition[];

  /**
   * The same definitions without their places, as a drawing in a block needs
   * them: there the last one of a name counts, wherever it stands. The list is
   * made while the answer is read, since every round of a loop asks for it.
   */
  written: WrittenDefinition[];
}

/** A definition with its place in the answer. */
interface PlacedDefinition {
  /** Where its tag stands. */
  start: number;

  /** What it defines. */
  written: WrittenDefinition;
}

/**
 * Contents with nothing in them yet.
 *
 * @returns A new object each time.
 */
const noContents = (): Contents => ({
  parts: [],
  definitions: [],
  written: [],
});

/**
 * Adds a definition to both of its lists.
 *
 * @param contents - Where it stands.
 * @param definition - The definition, which comes after those already there.
 */
function addDefinition(contents: Contents, definition: PlacedDefinition): void {
  contents.definitions.push(definition);
  contents.written.push(definition.written);
}

/**
 * Blocks nested deeper than this are not nested any further, and nothing in
 * them is shown.
 */
const MAX_BLOCKS = 64;

/**
 * How many characters may be read in vain for the end of a brace or a drawing
 * that never ends. Each such search goes on to the end of the answer, and after
 * so many characters no further end is looked for.
 *
 * It counts characters and not searches, because a short answer can mention
 * `<svg` in its sentences hundreds of times and still have a drawing at the
 * end, while a few dozen searches through the longest answer take most of a
 * minute.
 */
const MAX_SEARCHED = 16_000_000;

/**
 * What can start something that matters between drawings: code, a drawing, a tag
 * in braces or a comment.
 */
const PIECE = /`+|~{3,}|<svg(?=[\s/>])|\{|<!--/g;

/**
 * The `{…}` this reads; any other belongs to a part of the page. What starts a
 * branch counts however it is misspelled, such as `{:elseif …}`, `{:elsif …}`
 * or `{else}`: taken for a part of the page, it would put the drawings of two
 * branches into one.
 */
const TAG_IN_BRACES =
  /^\{\s*(?:@(?:body|module|const)|[#/](?:each|if|else)|:\s*(?:each|if|[Ee][Ll][A-Za-z]*)|else(?:if)?|elif)\b/;

/** What a tag starts with that is no branch: a definition, a block or its end. */
const NO_BRANCH = /^[@#/]/;

/** What can end a drawing or hide its end, outside its tags. */
const IN_CONTENT = /\{|<svg(?=[\s/>])|<\/svg\s*>|<!--|<!\[CDATA\[|<[A-Za-z/]/g;

/** The same inside a tag. */
const IN_TAG = /[{"'>]/g;

/** What starts a drawing. */
const OPENS_SVG = "<svg";

/** Where a drawing that never ends is taken to end. */
const SVG_TAG = /<svg(?=[\s/>])|<\/svg\s*>/g;

/** The end of a paragraph, past which inline code does not go. */
const BLANK_LINE = /\n[^\S\n]*\n/g;

/** A line that can end a block of code: nothing but marks, in a quotation too. */
const FENCE_LINE = /^[ \t>]*(`{3,}|~{3,})[ \t\r]*$/gm;

/**
 * What may stand before the marks of a code block in their line: space, and the
 * marks of a quotation.
 */
const BEFORE_FENCE = /[^\S\n]|>/;

/**
 * The first match of a pattern from a place on.
 *
 * @param pattern - A pattern with the `g` flag.
 * @param text - The text.
 * @param from - Where to start.
 * @returns The match, or null.
 */
function matchFrom(
  pattern: RegExp,
  text: string,
  from: number,
): RegExpExecArray | null {
  pattern.lastIndex = from;
  return pattern.exec(text);
}

/**
 * Makes the function that finds where a piece of code in Markdown ends.
 *
 * A block starts at the beginning of its line, after nothing but spaces and
 * `>`, with three marks or more. It ends at a line that holds only the same
 * mark, at least as many times, or at the end of the answer. Backticks with
 * another backtick later in their line can't start a block, since Markdown
 * allows none in a block's first line; they are inline code, which ends at the
 * next run of exactly as many backticks, unless an empty line comes first.
 * Marks that start neither are plain text, so only they are passed over:
 * skipping more would hide a drawing after them.
 *
 * The runs of backticks are listed by their length when the first inline code
 * is met, and the next empty line is kept until the reading has passed it. So
 * the answer is gone through once, however many pieces of code it has. Nothing
 * is searched with a pattern made from the marks: an answer can have tens of
 * thousands in a row, and an engine refuses a pattern that long.
 *
 * @param text - The answer.
 * @returns The function. It takes where the first mark is and the marks, which
 *   are backticks, or tildes for a block, and has to be asked from front to
 *   back. It gives the place after the code: the end of the text for a block
 *   that never closes, and just after the marks when they start no code.
 */
function codeEnds(text: string): (start: number, marks: string) => number {
  /** Where the runs of backticks start, in order, by their length. */
  let runs: Map<number, { start: number }[]> | null = null;
  /** Where the last empty line looked for starts; -1 before the first. */
  let blankLine = -1;

  /**
   * The next run of exactly as many backticks.
   *
   * @param length - How many.
   * @param from - Where to start.
   * @returns Where it starts, or undefined when there is none.
   */
  const nextRun = (length: number, from: number): number | undefined => {
    if (!runs) {
      runs = new Map();
      for (const { 0: run, index } of text.matchAll(/`+/g)) {
        const same = runs.get(run.length);
        if (same) same.push({ start: index });
        else runs.set(run.length, [{ start: index }]);
      }
    }
    const all = runs.get(length) ?? [];
    return all[countBefore(all, from)]?.start;
  };

  return (start, marks) => {
    const after = start + marks.length;
    let before = start;
    while (before > 0 && BEFORE_FENCE.test(text.charAt(before - 1))) before--;
    const startsLine = before === 0 || text.charAt(before - 1) === "\n";
    // Backticks with another one later in their line are inline code.
    const isInline =
      marks.startsWith("`") && matchFrom(/[`\n]/g, text, after)?.[0] === "`";
    if (marks.length >= 3 && startsLine && !isInline) {
      for (
        let line = matchFrom(FENCE_LINE, text, after);
        line;
        line = FENCE_LINE.exec(text)
      ) {
        const [whole, closing = ""] = line;
        if (
          closing.length >= marks.length &&
          closing.startsWith(marks.charAt(0))
        )
          return line.index + whole.length;
      }
      return text.length;
    }
    if (marks.startsWith("~")) return after;
    const close = nextRun(marks.length, after);
    if (close === undefined) return after;
    if (blankLine < after)
      blankLine = matchFrom(BLANK_LINE, text, after)?.index ?? text.length;
    return close < blankLine ? close + marks.length : after;
  };
}

/** A `{` of the page that is open, and what is known about a condition in it. */
interface OpenBrace {
  /** Where it is. */
  start: number;

  /** Whether a `?` of a condition stands in it, outside any brace inside it. */
  hasQuestion: boolean;

  /** The drawings in it that are what a condition chooses. */
  chosen: WrittenDrawing[];
}

/** What matters for a condition in the text between drawings. */
const IN_PAGE = /\}|\?\.|\?\?|\?/g;

/** What may stand between a condition and the drawing it chooses. */
const BEFORE_CHOSEN = /[\s(]/;

/** What may stand between such a drawing and the end of its choice. */
const AFTER_CHOSEN = /[\s)\]]/;

/**
 * Finds the drawings that a condition of JSX chooses, as in
 * `{a ? (<svg>…</svg>) : (<svg>…</svg>)}` or `{a && (<svg>…</svg>)}`.
 *
 * The page would show one of them or none. This library doesn't work such a
 * condition out, and shown without it, a drawing could be the one that was not
 * meant, so those found here are refused.
 *
 * Text around a drawing can hold a stray `{` or a question mark as well, and
 * that must never cost a picture. So three things have to hold: the sign of the
 * condition stands directly before the drawing, with only space and `(`
 * between; what can follow a choice stands directly after it; and the brace
 * around both is closed further on. For a `:` a `?` must have come before it in
 * the same brace, too.
 *
 * It is told of everything in the order it stands, and looks at each character
 * a fixed number of times.
 */
class Conditions {
  /** The braces open now, the innermost last. */
  private readonly open: OpenBrace[] = [];

  /**
   * Starts at the beginning of an answer.
   *
   * @param text - The answer.
   */
  constructor(private readonly text: string) {}

  /**
   * Goes through a part of the page with nothing in it that was read.
   *
   * A `}` closes the innermost brace, and only then is it certain that the
   * drawings noted in it stood in a condition. They are refused here, unless
   * they have a refusal of their own.
   *
   * @param from - Where it starts.
   * @param to - Where it ends. Any `{` in it is given to `openBrace` instead.
   */
  pass(from: number, to: number): void {
    if (this.open.length === 0) return;
    for (const { 0: found } of this.text.slice(from, to).matchAll(IN_PAGE)) {
      if (found === "?") {
        const innermost = this.open.at(-1);
        if (innermost) innermost.hasQuestion = true;
      } else if (found === "}")
        for (const drawing of this.open.pop()?.chosen ?? [])
          if (!(drawing.template instanceof ExprError))
            drawing.template = new ExprError(
              "A condition such as {a ? b : c} around a drawing is not " +
                "supported; {#if} is",
              "bad-template",
            );
    }
  }

  /**
   * Notes a brace of the page.
   *
   * @param start - Where its `{` is.
   */
  openBrace(start: number): void {
    this.open.push({ start, hasQuestion: false, chosen: [] });
  }

  /**
   * Notes a drawing when a condition seems to choose it. Whether one does is
   * only certain at the `}`.
   *
   * @param drawing - The drawing, whose end was found.
   */
  addDrawing(drawing: WrittenDrawing): void {
    const around = this.open.at(-1);
    if (!around) return;
    const { text } = this;
    let before = drawing.start;
    while (BEFORE_CHOSEN.test(text.charAt(before - 1))) before--;
    let after = drawing.end;
    while (AFTER_CHOSEN.test(text.charAt(after))) after++;

    const next = text.charAt(after);
    const sign = text.slice(Math.max(around.start + 1, before - 2), before);
    const isChosen = /^(?:&&|\|\||\?\?)$/.test(sign)
      ? /[};,:]/.test(next)
      : sign.endsWith("?")
        ? next === ":"
        : sign.endsWith(":") && around.hasQuestion && /[};,:]/.test(next);
    if (isChosen) around.chosen.push(drawing);
  }
}

/**
 * Where a drawing ends: after the `</svg>` that belongs to its `<svg`. One in a
 * comment, an expression or an attribute does not count.
 *
 * It goes from one character that matters to the next and counts the `<svg`
 * tags open: one that closes itself, or a `</svg>`, takes one off, and the
 * drawing ends when none is left. What matters differs inside a tag, where
 * quotes hide a `>`, and outside one.
 *
 * @param text - The answer.
 * @param start - Where its `<svg` is.
 * @param closeBrace - Finds the end of a `{…}`.
 * @returns The place after it.
 * @throws {ExprError} With `bad-template` when the drawing never ends, and as
 *   `closeBrace` does.
 */
function endOfDrawing(
  text: string,
  start: number,
  closeBrace: (open: number) => number,
): number {
  let depth = 0;
  let at = start;
  /** Whether the tag being read is an `<svg …>`; null outside a tag. */
  let isSvgTag: boolean | null = null;
  for (;;) {
    const stop = matchFrom(isSvgTag === null ? IN_CONTENT : IN_TAG, text, at);
    if (!stop) break;
    const [found] = stop;
    at = stop.index + found.length;
    if (found === "{") at = closeBrace(stop.index) + 1;
    else if (found === '"' || found === "'") {
      // An expression inside the quotes can hold the same quote.
      const inQuotes = new RegExp(`[{${found}]`, "g");
      let part = matchFrom(inQuotes, text, at);
      while (part?.[0] === "{")
        part = matchFrom(inQuotes, text, closeBrace(part.index) + 1);
      if (!part) break;
      at = part.index + 1;
    } else if (found === ">") {
      if (isSvgTag && text.charAt(stop.index - 1) === "/") depth--;
      if (isSvgTag && depth === 0) return at;
      isSvgTag = null;
    } else if (found === "<!--" || found === "<![CDATA[") {
      const close = found === "<!--" ? "-->" : "]]>";
      const end = text.indexOf(close, at);
      if (end < 0) break;
      at = end + close.length;
    } else if (found === OPENS_SVG) {
      depth++;
      isSvgTag = true;
    } else if (found.startsWith("</svg")) {
      depth--;
      if (depth === 0) return at;
    } else isSvgTag = false;
  }
  throw neverEnds();
}

/**
 * The refusal of a drawing without its end.
 *
 * @returns The error.
 */
const neverEnds = () => new ExprError("The drawing never ends", "bad-template");

/**
 * Finds the drawings of an answer and what they depend on.
 *
 * The answer is read once from front to back. Code, comments and tags are
 * passed over as a whole, so nothing in them counts. Blocks and definitions are
 * noted where they stand, and a drawing goes into the block around it. Where a
 * drawing ends is found by reading it as a template, because a text or an
 * expression in it may hold `</svg>` too. When that fails, because a brace or a
 * tag never closes, only the text is left to go by: it ends after the first
 * `</svg>`, or before the next `<svg`, whichever comes first, or else with the
 * answer. In the second case it was cut off, or it is only a word in a
 * sentence, so reading goes on right after its `<svg`: a definition or a loop
 * between the two may belong to the drawing that follows. Such blocks are
 * doubtful, and count as plain text when they never close.
 *
 * A brace that is no tag is part of the page, and reading goes on inside it. It
 * is only noted, for a drawing that a condition in it chooses (`Conditions`).
 *
 * A drawing that can't be read is kept with its refusal, so that it has its
 * place in the list.
 *
 * @param text - The answer.
 * @returns Its contents. A block without a drawing in it is left out.
 */
function readAnswer(text: string): Contents {
  const top = noContents();
  const endOfCode = codeEnds(text);
  const conditions = new Conditions(text);
  /** The blocks open now, the innermost last. */
  const open: AnswerBlock[] = [];
  /** How many characters were read for an end that never came. */
  let searched = 0;
  /** Whether a comment never ended, so that no later one does. */
  let hasOpenComment = false;
  /** Where the last drawing that never ended is taken to end. */
  let doubtfulUntil = 0;

  /**
   * `matchBrace`, which gives up after `MAX_SEARCHED` characters read in vain.
   *
   * Each failure has read the rest of the answer, so thousands of them would
   * take the square of its length, and no budget counts that.
   *
   * @param at - Where the `{` is.
   * @returns Where its `}` is.
   * @throws {ExprError} As `matchBrace` does.
   */
  const closeBrace = (at: number): number => {
    if (searched >= MAX_SEARCHED)
      throw new ExprError("Unbalanced braces", "syntax");
    try {
      return matchBrace(text, at);
    } catch (error) {
      searched += text.length - at;
      throw error;
    }
  };

  /**
   * Where the next piece belongs.
   *
   * @returns The contents of the innermost open block, or of the answer.
   */
  const innermost = (): Contents => open.at(-1)?.branches.at(-1)?.body ?? top;

  /**
   * Closes the innermost block, and keeps it when a drawing is in it.
   *
   * Its error is why nothing in it can be shown, such as a missing `{/each}`. A
   * doubtful block with an error is the exception: it began in the text of a
   * drawing that was cut off, so its tag is taken as plain text, and what it
   * held moves to the place around it.
   *
   * @param error - Why nothing in it can be shown, or null.
   */
  const close = (error: ExprError | null) => {
    const block = open.pop();
    if (!block) return;
    if (error && block.isDoubtful) {
      // Its tag was only text, so what follows it stands beside it.
      const around = innermost();
      for (const { body } of block.branches) {
        for (const part of body.parts) around.parts.push(part);
        for (const definition of body.definitions)
          addDefinition(around, definition);
      }
      return;
    }
    block.error ??= error;
    block.held = block.branches.flatMap(({ body }) => body.parts);
    if (block.held.length > 0) innermost().parts.push(block);
  };

  /**
   * Opens a block, or notes that it can't be read.
   *
   * It starts with one branch, where the next pieces go: the body of an
   * `{#each}`, or the first branch of an `{#if}`. One with an error is kept
   * too, so that the drawings in it are refused and not lost.
   *
   * @param start - Where its tag is.
   * @param each - What an `{#each}` repeats, or null.
   * @param src - The condition of an `{#if}`, or null.
   * @param error - Why the tag can't be read, or null.
   */
  const push = (
    start: number,
    each: AnswerBlock["each"],
    src: string | null,
    error: ExprError | null,
  ) => {
    open.push({
      type: "block",
      start,
      each,
      branches: [{ src, body: noContents() }],
      held: [],
      error,
      isDoubtful: start < doubtfulUntil,
    });
  };

  /**
   * Reads the tag of a branch, such as `{:else}`, into the innermost block.
   *
   * Only an `{#if}` has branches here, and none after its `{:else}`. With any
   * other tag nobody knows which of the block's drawings was meant, so the block
   * gets a refusal and all of them are refused. Outside any block the tag is
   * only text.
   *
   * @param token - The tag, null for one that starts no branch, or why it can't
   *   be read.
   */
  const addBranch = (token: ReturnType<typeof blockToken> | ExprError) => {
    const current = open.at(-1);
    if (!current) return;
    if (token instanceof ExprError) current.error ??= token;
    else if (token?.t !== "elseif" && token?.t !== "else")
      current.error ??= new ExprError("Unknown branch", "bad-template");
    else if (current.each)
      current.error ??= new ExprError(
        "{:else} in an {#each} around a drawing is not supported",
        "bad-template",
      );
    else {
      if (current.branches.length > 1 && current.branches.at(-1)?.src === null)
        current.error ??= new ExprError(
          "A branch after {:else}",
          "bad-template",
        );
      current.branches.push({
        src: token.t === "elseif" ? token.src : null,
        body: noContents(),
      });
    }
  };

  /** How many open blocks past `MAX_BLOCKS` are not nested. */
  let ignored = 0;

  /**
   * Reads a tag in braces.
   *
   * A definition goes to the innermost open block, and an opening tag starts a
   * new one. The tag of a branch goes to `addBranch`. A closing tag closes the
   * innermost block of its kind, and those opened inside it with a refusal,
   * since they never closed.
   *
   * An opening tag that can't be read still opens a block, with its refusal, so
   * that its closing tag finds it. Blocks past `MAX_BLOCKS` are only counted,
   * and refuse the deepest one kept.
   *
   * @param start - Where it is.
   * @param inner - What its braces hold.
   */
  const readTag = (start: number, inner: string) => {
    const isOpening = inner.startsWith("#");
    if (isOpening && open.length >= MAX_BLOCKS) {
      ignored++;
      const deepest = open.at(-1);
      if (deepest)
        deepest.error ??= new ExprError("Blocks nested too deeply", "too-deep");
      return;
    }
    if (ignored > 0 && !inner.startsWith("@")) {
      if (inner.startsWith("/")) ignored--;
      return;
    }
    let token: ReturnType<typeof blockToken>;
    try {
      token = blockToken(inner);
    } catch (error) {
      if (!NO_BRANCH.test(inner)) addBranch(asRefusal(error));
      else if (isOpening)
        push(
          start,
          inner.startsWith("#each")
            ? { src: "", item: "_", names: [], index: null }
            : null,
          null,
          asRefusal(error),
        );
      return;
    }
    if (!NO_BRANCH.test(inner)) {
      addBranch(token);
      return;
    }
    switch (token?.t) {
      case "define":
        addDefinition(innermost(), { start, written: token.written });
        return;
      case "each":
        push(start, token, null, null);
        return;
      case "if":
        push(start, null, token.src, null);
        return;
      case "endeach":
      case "endif": {
        const isEach = token.t === "endeach";
        // One that closes nothing is only text.
        if (!open.some(({ each }) => (each !== null) === isEach)) return;
        while (open.length > 0 && (open.at(-1)?.each !== null) !== isEach)
          close(neverClosed());
        close(null);
      }
    }
  };

  let at = 0;
  for (
    let piece = matchFrom(PIECE, text, at);
    piece;
    piece = matchFrom(PIECE, text, at)
  ) {
    const [found] = piece;
    const start = piece.index;
    conditions.pass(at, start);
    at = start + found.length;
    if (found === "<svg") {
      let end: number | undefined;
      let template: WrittenDrawing["template"];
      try {
        if (searched >= MAX_SEARCHED) throw neverEnds();
        end = endOfDrawing(text, start, closeBrace);
        template = readTemplate(text.slice(start, end));
        at = end;
      } catch (error) {
        template = asRefusal(error);
        if (end !== undefined) at = end;
        else {
          // Found by its text alone when its braces or tags don't match: its
          // own `</svg>`, or else the next drawing. Then this one was cut off,
          // or it is only a word in a sentence, and what stands between the two
          // may belong to the next one.
          searched += text.length - start;
          const next = matchFrom(SVG_TAG, text, at);
          const isCutOff = next?.[0] === OPENS_SVG;
          end = next
            ? next.index + (isCutOff ? 0 : next[0].length)
            : text.length;
          if (isCutOff) doubtfulUntil = end;
          else at = end;
        }
      }
      const drawing: WrittenDrawing = {
        type: "drawing",
        start,
        end,
        template,
      };
      innermost().parts.push(drawing);
      // One that was cut off has no end to look behind.
      if (at === end) conditions.addDrawing(drawing);
    } else if (found === "<!--") {
      const end: number = hasOpenComment ? -1 : text.indexOf("-->", at);
      hasOpenComment = end < 0;
      if (end >= 0) at = end + 3;
    } else if (found !== "{") at = endOfCode(start, found);
    else {
      const isTag = TAG_IN_BRACES.test(text.slice(start, start + 64));
      if (!isTag && !text.startsWith("{/*", start)) {
        conditions.openBrace(start);
        continue;
      }
      try {
        const end = closeBrace(start);
        at = end + 1;
        if (isTag) readTag(start, text.slice(start + 1, end).trim());
      } catch {
        // A brace that never closes is only text.
      }
    }
  }
  conditions.pass(at, text.length);
  while (open.length > 0) close(neverClosed());
  return top;
}

/**
 * The refusal of a block without its end.
 *
 * @returns The error.
 */
const neverClosed = () =>
  new ExprError("A block around the drawing never closes", "bad-template");

/**
 * How many times the steps of one drawing a whole answer may use, so that one
 * drawing that never stops leaves enough for the others.
 */
const STEP_BUDGETS = 2;

/** The same for the size of what is made. */
const SIZE_BUDGETS = 3;

/**
 * The longest answer that is read, in characters. The longest real one known
 * has less than a tenth of that.
 */
const MAX_ANSWER = 2_000_000;

/**
 * How many drawings and blocks of an answer are gone through or refused, each
 * round of a loop counted again. Without it a loop could give any number of
 * tiny ones.
 */
const MAX_PARTS = 50_000;

/**
 * What a round of a loop around a drawing counts for in size, besides the names
 * copied for it. The variables of all rounds are kept until the last one is
 * shown, and this many rounds more than `MAX_PARTS` could never be shown.
 */
const ROUND_COST = 64;

/** What the blocks around a drawing add to its scope, from the outside in. */
interface Layer {
  /** The variables of a loop's round. */
  names: Scope;

  /** The definitions beside the drawing or around it. */
  definitions: WrittenDefinition[];
}

/** One conversion of an answer. */
class Run {
  /** The drawings so far. */
  readonly drawings: AnswerDrawing[] = [];

  /**
   * What is left for the whole answer. Everything that runs spends from this
   * one object, so that a function a loop made still does when a drawing inside
   * the loop calls it.
   */
  private readonly budget: Budget;

  /** What a single drawing may use of it at most. */
  private readonly full: Readonly<Budget>;

  /** How many more drawings and blocks may be gone through. */
  private parts = MAX_PARTS;

  /** The caller's names, without those the answer defines itself. */
  private readonly scope: Scope;

  /** The definitions outside any block, by each name they give. */
  private readonly byName = new Map<string, PlacedDefinition[]>();

  /**
   * The blocks whose drawings were refused because nothing was left. A loop
   * around one doesn't refuse them again on each round.
   */
  private readonly givenUp = new Set<AnswerBlock>();

  /**
   * Starts with the full budget.
   *
   * @param top - The answer's contents.
   * @param scope - The caller's names.
   * @param options - The color and font for each drawing.
   * @param maxSteps - The steps for each drawing, or undefined for the default.
   */
  constructor(
    top: Contents,
    scope: Scope,
    private readonly options: SvgOptions,
    maxSteps: number | undefined,
  ) {
    this.full = drawingBudget(maxSteps);
    this.budget = {
      steps: this.full.steps * STEP_BUDGETS,
      size: this.full.size * SIZE_BUDGETS,
      depth: 0,
    };
    for (const definition of top.definitions)
      for (const given of definition.written.names) {
        const same = this.byName.get(given);
        if (same) same.push(definition);
        else this.byName.set(given, [definition]);
      }
    // The caller's own names are the caller's to limit.
    const others = drawingBudget();
    this.scope = withoutNames([...this.byName.keys()], scope, others);
  }

  /**
   * Whether nothing is left for another drawing.
   *
   * @returns True once the answer's budget is used up.
   */
  private get isSpent(): boolean {
    return this.budget.steps <= 0 || this.budget.size <= 0 || this.parts <= 0;
  }

  /**
   * Runs something with no more than one drawing may use.
   *
   * What the answer has beyond that is put aside meanwhile and given back
   * afterwards. It is the same object all the time, and only its numbers
   * change. Work that was refused has still used what it used, since refusing
   * can take as long as drawing. When the answer had less left than a drawing
   * may use, and that ran out, it is refused because of the other drawings and
   * the message says so; its own limit was not reached.
   *
   * @param start - Where in the answer it stands.
   * @param layers - What the blocks around it add.
   * @param work - What to do, given the budget, the names it can see and the
   *   definitions of the answer.
   * @returns What `work` returned, or the refusal.
   */
  private withBudget<T>(
    start: number,
    layers: Layer[],
    work: (budget: Budget, scope: Scope, resolver: Resolver) => T,
  ): T | ExprError {
    if (this.isSpent) return tooMuchWork();
    const { budget, full } = this;
    const aside = {
      steps: Math.max(0, budget.steps - full.steps),
      size: Math.max(0, budget.size - full.size),
    };
    budget.steps -= aside.steps;
    budget.size -= aside.size;
    const given = { ...budget };
    startNext(budget);
    const resolver = this.resolverAt(start);
    useDefinitions(budget, resolver);
    try {
      return work(budget, scopeOf(this.scope, layers, budget), resolver);
    } catch (error) {
      const isAnswerSpent =
        (budget.steps < 0 && given.steps < full.steps) ||
        (budget.size < 0 && given.size < full.size);
      return isAnswerSpent ? tooMuchWork() : asRefusal(error);
    } finally {
      // Below 0 means that it asked for more than it was given.
      budget.steps = Math.max(0, budget.steps) + aside.steps;
      budget.size = Math.max(0, budget.size) + aside.size;
    }
  }

  /**
   * Finds the answer's definitions as a place in it sees them.
   *
   * An answer that defines a name again, for its next drawing, means the last
   * one before that drawing. In the same way a definition means the last one
   * before itself, wherever it is used. A name only defined further down is
   * found, too.
   *
   * @param start - The place.
   * @returns The resolver, for one drawing: it keeps what it has worked out.
   */
  private resolverAt(start: number): Resolver {
    const found = new Map<WrittenDefinition, LazyDefinition>();

    /**
     * The resolver of one place.
     *
     * The nearest definition written before the place counts. It gets a
     * resolver of its own, for the place where it is written, so the names in
     * it mean what they mean there and not where it is used. One that was found
     * before is the same object, so its line runs once for a drawing.
     *
     * @param place - Where the names are read.
     * @returns The resolver.
     */
    const at = (place: number): Resolver => {
      /** What it found by name, for the next time the name is read. */
      const known = new Map<string, LazyDefinition>();
      return (name) => {
        const before = known.get(name);
        if (before) return before;
        const all = this.byName.get(name);
        if (!all) return undefined;
        const nearest = lastBefore(all, place);
        if (!nearest) return undefined;
        const { written } = nearest;
        let definition = found.get(written);
        if (!definition) {
          definition = new LazyDefinition(
            written,
            this.scope,
            this.budget,
            at(nearest.start),
          );
          found.set(written, definition);
        }
        known.set(name, definition);
        return definition;
      };
    };
    return at(start);
  }

  /**
   * Goes through what stands beside each other.
   *
   * Each is one of the parts an answer may have: a loop inside a loop could go
   * through any number of them without doing any work a budget counts.
   *
   * @param parts - Drawings and blocks.
   * @param layers - What the blocks around them add.
   */
  show(parts: Contents["parts"], layers: Layer[]): void {
    for (const part of parts) {
      this.parts--;
      if (part.type === "drawing") this.draw(part, layers);
      else if (part.error) this.refuse(part, part.error);
      else if (part.each) this.repeat(part, part.each, layers);
      else this.choose(part, layers);
    }
  }

  /**
   * Converts one drawing.
   *
   * A drawing that could not be read has its refusal already. Any other is run
   * and finished with what is left of the answer's budget. The length of its
   * SVG is then taken off the answer's size for good, because the result stays
   * in memory until the caller gets the list.
   *
   * @param drawing - The drawing.
   * @param layers - What the blocks around it add.
   */
  private draw(drawing: WrittenDrawing, layers: Layer[]): void {
    const { start, end, template } = drawing;
    const svg =
      template instanceof ExprError
        ? template
        : this.withBudget(start, layers, (budget, scope, resolver) =>
            drawTemplate(template, budget, scope, this.options, resolver),
          );
    if (svg instanceof ExprError) {
      this.drawings.push({ start, end, error: svg });
      return;
    }
    // It is kept until the whole answer is done.
    this.budget.size -= svg.length;
    this.drawings.push({ start, end, svg });
  }

  /**
   * Refuses every drawing in a block, once each. That costs something, too: a
   * loop could do it any number of times.
   *
   * @param block - The block.
   * @param error - Why.
   */
  private refuse(block: AnswerBlock, error: ExprError): void {
    if (this.isSpent) {
      if (this.givenUp.has(block)) return;
      this.givenUp.add(block);
    }
    for (const part of block.held)
      if (part.type === "block") this.refuse(part, part.error ?? error);
      else {
        this.parts--;
        const { start, end } = part;
        this.drawings.push({ start, end, error });
      }
  }

  /**
   * Shows what an `{#each}` holds, once for each item.
   *
   * The list and the variables of all rounds are worked out first, as if they
   * were one drawing, and then the body is shown once for each. So a list that
   * can't be taken apart refuses all rounds. What a round gives
   * is shared with several drawings, so none of them may change it.
   *
   * When the answer has nothing left, the rounds that remain are refused all at
   * once, each drawing in the body one time. Without that, a loop over a
   * million items would give a million refusals, which takes time and memory
   * that no budget counts.
   *
   * @param block - The block.
   * @param each - What it repeats.
   * @param layers - What the blocks around it add.
   */
  private repeat(
    block: AnswerBlock,
    each: NonNullable<AnswerBlock["each"]>,
    layers: Layer[],
  ): void {
    const rounds = this.withBudget(block.start, layers, (budget, scope) =>
      listItems(evalInDrawing(each.src, scope, budget), budget).map(
        (item, i) => {
          spend(budget, ROUND_COST);
          // Several drawings see the item, and none may change it for the next.
          share(item);
          // A fallback in the pattern can use the names around the loop. As in
          // `scopeOf`, create gives any.
          chargeNames(budget, Object.keys(scope).length + each.names.length);
          const inner = Object.assign(Object.create(null) as Scope, scope);
          bindItem(each.item, item, inner, budget);
          const names = Object.create(null) as Scope;
          for (const name of each.names) {
            share(inner[name]);
            names[name] = inner[name];
          }
          if (each.index !== null) names[each.index] = i;
          return names;
        },
      ),
    );
    if (rounds instanceof ExprError) {
      this.refuse(block, rounds);
      return;
    }
    const [branch] = block.branches;
    if (!branch) return;
    const definitions = branch.body.written;
    for (const names of rounds) {
      if (this.isSpent) {
        // One refusal of each drawing stands for all rounds that are left.
        this.refuse(block, tooMuchWork());
        return;
      }
      this.show(branch.body.parts, [...layers, { names, definitions }]);
    }
  }

  /**
   * Shows the branch of an `{#if}` whose condition holds, if any does.
   *
   * The conditions are worked out in order and only up to the first that holds,
   * as in JavaScript, and they are paid for from the answer's budget. When one
   * is refused, nobody knows which branch was meant, so all drawings of the
   * block are refused. The branch's own definitions join the layers around its
   * drawings.
   *
   * @param block - The block.
   * @param layers - What the blocks around it add.
   */
  private choose(block: AnswerBlock, layers: Layer[]): void {
    const branch = this.withBudget(block.start, layers, (budget, scope) =>
      block.branches.find(
        ({ src }) => src === null || evalInDrawing(src, scope, budget),
      ),
    );
    if (branch instanceof ExprError) this.refuse(block, branch);
    else if (branch)
      this.show(branch.body.parts, [
        ...layers,
        { names: {}, definitions: branch.body.written },
      ]);
  }
}

/**
 * Counts how many of some places stand before another one, by halving the list
 * again and again. An answer can define a name thousands of times and read it in
 * thousands of drawings, and no budget counts this search.
 *
 * @param all - The places, in order.
 * @param place - The other one.
 * @returns The count, which is also where in the list the first one stands that
 *   does not start before it.
 */
function countBefore(all: readonly { start: number }[], place: number): number {
  let low = 0;
  let high = all.length;
  while (low < high) {
    const middle = Math.floor((low + high) / 2);
    if ((all[middle]?.start ?? place) < place) low = middle + 1;
    else high = middle;
  }
  return low;
}

/**
 * Finds the last of some places before another one.
 *
 * @param all - The places, in order.
 * @param place - The other one.
 * @returns The last that starts before it, or the first of all when none does;
 *   undefined for an empty list.
 */
export const lastBefore = <T extends { start: number }>(
  all: readonly T[],
  place: number,
): T | undefined => all[Math.max(0, countBefore(all, place) - 1)];

/**
 * The refusal of a drawing that the others have left no work for.
 *
 * @returns The error.
 */
const tooMuchWork = (): ExprError =>
  new ExprError(
    "The answer needs too much work: its drawings are too many or too " +
      "large, or take more than twice maxSteps together",
    "too-much-work",
  );

/**
 * The scope inside some blocks. It is made anew for each budget, because a
 * definition in a block is worked out, and paid for, by the drawing that uses
 * it.
 *
 * @param scope - The caller's names.
 * @param layers - What the blocks add.
 * @param budget - Who pays.
 * @returns The scope.
 */
function scopeOf(scope: Scope, layers: Layer[], budget: Budget): Scope {
  let inner = scope;
  for (const { names, definitions } of layers) {
    chargeNames(budget, Object.keys(inner).length + Object.keys(names).length);
    // A copy without a prototype, as every scope is; create gives any.
    inner = Object.assign(Object.create(null) as Scope, inner, names);
    inner = defineIn(definitions, inner, budget);
  }
  return inner;
}

/**
 * Every drawing in a ChatGPT answer, as SVG files of their own.
 *
 * The `{@body const …}` lines of the answer give the drawings their names, in
 * the state the page first shows. A drawing inside an `{#each}` gives one SVG
 * for each round, and one inside an `{#if}` is only there when the condition
 * holds. A drawing in a code block or in inline code is an example and is left
 * out.
 *
 * @param answer - The answer's text, as ChatGPT wrote it.
 * @param options - What to use for the color and font of the page, names the
 *   drawings can see, and how much work each may take; the defaults and no names
 *   when left out.
 * @returns The drawings in the order the page shows them, each with its place
 *   in the answer and either its SVG or the reason it was refused. One that is
 *   refused, such as the last one of an answer that was cut off, doesn't affect
 *   the others. The SVGs are not sanitized: a script or a link in one stays.
 * @throws {TypeError} When the scope holds a value a drawing can't use.
 * @throws {RangeError} When `maxSteps` is no whole number from 1 up.
 * @throws {ExprError} With `too-large` for an answer of more than two million
 *   characters, before anything in it is read.
 */
export function drawingsInAnswer(
  answer: string,
  { scope = {}, maxSteps, ...options }: DrawingOptions = {},
): AnswerDrawing[] {
  if (answer.length > MAX_ANSWER)
    throw new ExprError("The answer is too long", "too-large");
  const names = callerScope(scope);
  const top = refusing(() => readAnswer(answer));
  const run = new Run(top, names, options, maxSteps);
  run.show(top.parts, []);
  return run.drawings;
}
