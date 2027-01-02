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
 * goes further than the drawings it is about. For the first step, `MarkdownCode`
 * knows where the code in the text ends, and `PageLexer` which parts of a tag
 * or of a `{…}` are only text or a comment.
 *
 * Reading costs no steps, so the first step keeps a count of its own: whatever
 * it looks at ahead of its place goes through `LookAhead`.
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
import {
  DefinitionList,
  DefinitionPlace,
  enterDefinitions,
  RunningDefinitions,
  withoutNames,
  type PlacedDefinition,
  type Surroundings,
} from "./definitions.js";
import {
  bindItem,
  callerScope,
  evalInDrawing,
  matchBrace,
  startNext,
  useDefinitions,
  type Pattern,
} from "./expr.js";
import { MarkdownCode } from "./markdown-code.js";
import { LookAhead } from "./look-ahead.js";
import { PageLexer } from "./page-lexer.js";
import {
  blockToken,
  drawTemplate,
  listItems,
  readTemplate,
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
   * Whether its tag is only text when its end never comes. So it is for one in a
   * drawing that never ends, which may be a part of that drawing. And so it is,
   * outside all other blocks, for an `{#await}` and for a tag without its `}`,
   * which may be a word in a sentence.
   */
  isDoubtful: boolean;
}

/** What stands beside each other in the answer or in one of its blocks. */
interface Contents {
  /** The drawings, and the blocks that hold any, in order. */
  parts: (WrittenDrawing | AnswerBlock)[];

  /** The definitions, each with the place where its tag stands. */
  definitions: DefinitionList;
}

/**
 * Contents with nothing in them yet.
 *
 * @returns A new object each time.
 */
const noContents = (): Contents => ({
  parts: [],
  definitions: new DefinitionList(),
});

/**
 * Adds a definition.
 *
 * @param contents - Where it stands.
 * @param definition - The definition, which comes after those already there.
 */
function addDefinition(contents: Contents, definition: PlacedDefinition): void {
  contents.definitions.add(definition);
}

/** What stands for the list of an `{#each}` whose tag can't be read. */
const UNREAD_EACH: AnswerBlock["each"] = {
  src: "",
  item: "_",
  names: [],
  index: null,
};

/**
 * Blocks nested deeper than this are not nested any further, and nothing in
 * them is shown.
 */
const MAX_BLOCKS = 64;

/**
 * What can start something that matters between drawings: code, a drawing, a
 * brace, a comment, or any other tag, whose attributes can hold source that is
 * only text.
 */
const PIECE = /`+|~{3,}|<svg(?=[\s/>])|<[A-Za-z]|\{|<!--/g;

/**
 * How a definition, a block or its end starts. Together with `BRANCH` these are
 * the `{…}` this reads; any other belongs to a part of the page.
 *
 * Any amount of space may stand in it. Each `{` has only the space after it to
 * look at, and no other `{` looks at the same. That holds for `BRANCH`, too.
 *
 * Space after the `#` or `/` is a mistake, as it is in a drawing. Such a tag
 * counts as what it was meant to be, and its block is refused (`readTag`). A
 * definition has no block, and only one meaning, so with space after its `@` it
 * is read like a right one.
 *
 * Only space, a comment or the `}` can follow the word of an end. With another
 * sign there, as in `{/if/.test(name)}`, it is a regular expression.
 */
const TAG_IN_BRACES =
  /\{\s*(?:@\s*(?:body|module|const)\b|#\s*(?:each|if|await)\b|\/\s*(?:each|if|await)(?=[\s}]|\/\*))/y;

/** The space in such a tag that may not be there. */
const SPACE_IN_TAG = /^([#/@])\s+/;

/** What a closing tag holds: its word, and after it what may not be there. */
const CLOSING_TAG = /^\/(each|if|await)\b\s*([\s\S]*)$/;

/** What ends a comment of one line, as in JavaScript. */
const LINE_END = /[\n\r\u2028\u2029]/g;

/** Space between the parts of a tag's start. */
const SPACE_AT = /\s*/y;

/**
 * More characters than the longest word that `TAG_IN_BRACES` and `BRANCH` look
 * for, together with the one that shows where it ends.
 */
const WORD_LENGTH = 12;

/**
 * What can only be meant as a branch of a block, right or wrong: a colon with a
 * word, a number or nothing after it, such as `{:else}`, `{:otherwise}` or
 * `{:}`, and `else` in any other spelling, such as `{else if b}`, `{elsif b}`,
 * `{@else}` or `{/else}`. Everything outside ASCII counts as a letter.
 *
 * In an open block it must not be taken for a part of the page, since that would
 * put the drawings of two branches into one. No expression starts with a colon
 * or with the word `else`. `elseif`, `elsif` and `elif` could be names, but who
 * writes them in an `{#if}` means a branch. A longer word such as `{elsewhere}`
 * is an expression, and a colon with another sign, as in `{:)}`, is text.
 */
const BRANCH =
  // eslint-disable-next-line no-control-regex -- leaves out all of ASCII
  /\{\s*(?:(?:[:@#/]\s*)?(?:else(?:if)?|elsif|elif)(?![\w$]|[^\x00-\x7f\s])|:\s*(?:[\w$}]|[^\x00-\x7f\s]))/y;

/**
 * What a block's tag can't hold when its end was found by its braces alone: the
 * next tag, or a drawing. An end found behind these belongs to something else.
 */
const PAST_TAG = new RegExp(
  `${TAG_IN_BRACES.source}|${BRANCH.source}|<svg(?=[\\s/>])`,
);

/**
 * What can end a drawing or hide its end, outside its tags. A `</svg` with space
 * but no `>` after it is read no further than that space.
 */
const IN_CONTENT = /\{|<svg(?=[\s/>])|<\/svg\s*>|<!--|<!\[CDATA\[|<[A-Za-z/]/g;

/** The same inside a tag. */
const IN_TAG = /[{"'>]/g;

/** What starts a drawing. */
const OPENS_SVG = "<svg";

/** Where a drawing that never ends is taken to end. */
const SVG_TAG = /<svg(?=[\s/>])|<\/svg\s*>/g;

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
 * The first match of a pattern at exactly one place.
 *
 * @param pattern - A pattern with the `y` flag.
 * @param text - The text.
 * @param at - The place.
 * @returns The match, or null.
 */
function matchAt(
  pattern: RegExp,
  text: string,
  at: number,
): RegExpExecArray | null {
  pattern.lastIndex = at;
  return pattern.exec(text);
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

/** What can follow a choice. */
const ENDS_CHOICE = /(?:[};,:]|&&|\|\||\?\?)/y;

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
 * condition stands directly before the drawing, with only space, comments and
 * `(` between; what can follow a choice stands directly after it; and the brace
 * around both is closed further on. For a `:` a `?` must have come before it in
 * the same brace, too. What can follow includes the sign of another condition:
 * in `{a && <svg>…</svg> || b}` the drawing is a choice as well.
 *
 * It is told of everything in the order it stands, but for the texts and
 * comments of the page, where a brace or a `?` means nothing.
 */
class Conditions {
  /** The braces open now, the innermost last. */
  private readonly open: OpenBrace[] = [];

  /**
   * Starts at the beginning of an answer.
   *
   * @param text - The answer.
   * @param page - Knows the comments in the braces read so far.
   * @param ahead - Counts what is looked at.
   */
  constructor(
    private readonly text: string,
    private readonly page: PageLexer,
    private readonly ahead: LookAhead,
  ) {}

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
    for (const { 0: found } of this.ahead.slice(from, to).matchAll(IN_PAGE)) {
      if (found === "?") {
        const innermost = this.open.at(-1);
        if (innermost) innermost.hasQuestion = true;
      } else if (found === "}")
        this.refuseChosen(
          new ExprError(
            "A condition such as {a ? b : c} around a drawing is not " +
              "supported; {#if} is",
            "bad-template",
          ),
        );
    }
  }

  /**
   * Refuses the drawings that a condition may choose in any brace still open.
   * That is for an answer that is given up: nobody knows whether the brace would
   * have been closed.
   */
  giveUp(): void {
    while (this.open.length > 0) this.refuseChosen(givenUp());
  }

  /**
   * Closes the innermost brace and refuses the drawings noted in it.
   *
   * @param error - Why, for those that have no refusal of their own.
   */
  private refuseChosen(error: ExprError): void {
    for (const drawing of this.open.pop()?.chosen ?? [])
      if (!(drawing.template instanceof ExprError)) drawing.template = error;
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
    const { commentStarts, commentEnds } = this.page;
    let before = drawing.start;
    for (;;) {
      const comment = commentStarts.get(before);
      if (comment !== undefined) before = comment;
      else if (BEFORE_CHOSEN.test(text.charAt(before - 1))) before--;
      else break;
    }
    let after = drawing.end;
    for (;;) {
      const comment = commentEnds.get(after);
      if (comment !== undefined) after = comment;
      else if (AFTER_CHOSEN.test(text.charAt(after))) after++;
      else break;
    }
    this.ahead.charge(before, drawing.start);
    this.ahead.charge(drawing.end, after);

    const sign = text.slice(Math.max(around.start + 1, before - 2), before);
    ENDS_CHOICE.lastIndex = after;
    const isAtEnd = ENDS_CHOICE.test(text);
    const isChosen = /^(?:&&|\|\||\?\?)$/.test(sign)
      ? isAtEnd
      : sign.endsWith("?")
        ? text.charAt(after) === ":"
        : sign.endsWith(":") && around.hasQuestion && isAtEnd;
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
 * @returns The place after it. Nothing behind that was read.
 * @throws {ExprError} With `bad-template` when the drawing never ends, and as
 *   `matchBrace` does.
 */
function endOfDrawing(text: string, start: number): number {
  let depth = 0;
  let at = start;
  /** Whether the tag being read is an `<svg …>`; null outside a tag. */
  let isSvgTag: boolean | null = null;
  for (;;) {
    const stop = matchFrom(isSvgTag === null ? IN_CONTENT : IN_TAG, text, at);
    if (!stop) break;
    const [found] = stop;
    at = stop.index + found.length;
    if (found === "{") at = matchBrace(text, stop.index) + 1;
    else if (found === '"' || found === "'") {
      // An expression inside the quotes can hold the same quote.
      const inQuotes = new RegExp(`[{${found}]`, "g");
      let part = matchFrom(inQuotes, text, at);
      while (part?.[0] === "{")
        part = matchFrom(inQuotes, text, matchBrace(text, part.index) + 1);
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
 * The refusal of everything that stands where the answer was given up.
 *
 * @returns The error.
 */
const givenUp = () =>
  new ExprError(
    "The answer makes its reader look ahead too often",
    "too-much-work",
  );

/**
 * Finds the drawings of an answer and what they depend on.
 *
 * The answer is read from front to back. Code, comments and the tags of
 * blocks are passed over as a whole, so nothing in them counts. Of any other tag
 * or brace of the page only the texts and comments are passed over
 * (`PageLexer`), since a drawing can stand in it: `<Card icon={<svg>…</svg>}>`
 * holds one, and `<Card title="<svg>…</svg>">` doesn't. Blocks and definitions are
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
 * A comment that never ends is only text, and reading goes on right after its
 * `<!--`. An XML or HTML reader would hide the rest of the answer. Here the mark
 * is far more often a word in a sentence about comments, and then every drawing
 * after it would be lost.
 *
 * A brace that is no block's tag is part of the page, and reading goes on inside
 * it. It is noted for a drawing that a condition in it chooses (`Conditions`).
 *
 * A drawing that can't be read is kept with its refusal, so that it has its
 * place in the list.
 *
 * Once the `LookAhead` of the answer is used up, the answer is given up at that
 * place. What was finished before stays. From there on no end is looked for any
 * more: each further drawing is refused, each `{` is only text, and so the
 * blocks that are open never close. They are refused with all that is in them,
 * the doubtful ones too, since nobody knows what would have come. So is a
 * drawing that a condition may choose in a brace that is still open.
 *
 * @param text - The answer.
 * @returns Its contents. A block without a drawing in it is left out.
 */
function readAnswer(text: string): Contents {
  const top = noContents();
  const code = new MarkdownCode(text);
  /** Where the drawings end that `PageLexer` came to first, by their start. */
  const knownEnds = new Map<number, number>();
  const ahead = new LookAhead(text);
  const page = new PageLexer(text, ahead, (start) => {
    try {
      const end = ahead.endFrom(start, () => endOfDrawing(text, start));
      knownEnds.set(start, end);
      return end;
    } catch {
      return null;
    }
  });
  const conditions = new Conditions(text, page, ahead);
  /** The blocks open now, the innermost last. */
  const open: AnswerBlock[] = [];
  /** Where the last drawing that never ended is taken to end. */
  let doubtfulUntil = 0;
  /** How many open blocks past `MAX_BLOCKS` are not nested. */
  let ignored = 0;

  /**
   * Where the tag of a block or a definition ends.
   *
   * `PageLexer` is asked first, because only it knows a regular expression: the
   * quote in `{#if /'/.test(a)}` starts no text. What it can't read may still be
   * a tag with a mistake in it, whose drawings have to be refused, so then the
   * braces are only counted.
   *
   * For a block or a branch, an end that is found so counts only when no other
   * tag and no drawing stands before it. In `{:else it's}B{/if} isn't }` the
   * quotes would pair up, and the last brace would close the tag.
   *
   * @param start - Where its `{` is.
   * @param end - Where `PageLexer` found its `}`, or null.
   * @param isDefinition - Whether it is the tag of a definition.
   * @returns Where its `}` is, or null when it never closes.
   */
  const endOfTag = (
    start: number,
    end: number | null,
    isDefinition: boolean,
  ): number | null => {
    if (end !== null) return end;
    let close: number;
    try {
      close = ahead.endFrom(start, () => matchBrace(text, start));
    } catch {
      return null;
    }
    const isPastTag =
      !isDefinition && PAST_TAG.test(ahead.slice(start + 1, close));
    return isPastTag ? null : close;
  };

  /**
   * How a brace starts when the comments before its first word are left out, such
   * as `{:else` for `{/* note *\/ :else}`.
   *
   * Svelte allows no comment there, so such a tag is a mistake. It must not be
   * taken for text, though: the drawings of both branches would be shown. Once
   * a comment follows a colon, only a branch can be meant, and which one
   * doesn't matter, since its block is refused.
   *
   * @param start - Where the brace is.
   * @returns Its start without comments, and where its word is; null when it has
   *   no comment, or one that never ends.
   */
  const startBehindComments = (
    start: number,
  ): { start: string; wordAt: number } | null => {
    let at = start + 1;
    let sign = "";
    let hasComment = false;
    for (;;) {
      const space = matchAt(SPACE_AT, text, at)?.[0].length ?? 0;
      // Many braces can stand in one comment and look at the same space.
      if (hasComment) ahead.charge(at, at + space);
      at += space;
      const isLineComment = text.startsWith("//", at);
      if (isLineComment || text.startsWith("/*", at)) {
        if (sign === ":") return { start: "{:}", wordAt: at };
        const line = isLineComment ? ahead.search(LINE_END, at) : null;
        const end = isLineComment
          ? line && line.index + line[0].length
          : ahead.after("*/", at + 2);
        if (end === null) return null;
        at = end;
        hasComment = true;
      } else if (sign === "" && /[#:@/]/.test(text.charAt(at))) {
        sign = text.charAt(at);
        at++;
      } else break;
    }
    if (!hasComment) return null;
    return { start: `{${sign}${text.slice(at, at + WORD_LENGTH)}`, wordAt: at };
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
   * @param isMention - Whether its tag may be only a word in a sentence. Then it
   *   is doubtful, unless it stands in a block that is not.
   */
  const push = (
    start: number,
    each: AnswerBlock["each"],
    src: string | null,
    error: ExprError | null,
    isMention = false,
  ) => {
    open.push({
      type: "block",
      start,
      each,
      branches: [{ src, body: noContents() }],
      held: [],
      error,
      isDoubtful:
        start < doubtfulUntil ||
        (isMention && open.every((block) => block.isDoubtful)),
    });
  };

  /**
   * Reads the tag of a branch, such as `{:else}`, into the innermost block.
   *
   * Only an `{#if}` has branches here, and none after its `{:else}`. With any
   * other tag nobody knows which of the block's drawings was meant, so the block
   * gets a refusal and all of them are refused. So it does when the tag never
   * closes: what comes after it may belong to the next branch.
   *
   * It is only called inside a block. Outside one such a tag is text.
   *
   * @param inner - What its braces hold, or null when it never closes.
   * @returns Whether it is one of the two that are known, `{:else}` and
   *   `{:else if …}`. Of any other only the start was understood, and a drawing
   *   can stand in the rest.
   */
  const addBranch = (inner: string | null): boolean => {
    const current = open.at(-1);
    if (!current || ignored > 0) return inner !== null;
    let token: ReturnType<typeof blockToken> = null;
    let error = new ExprError(
      inner === null ? "A branch that never closes" : "Unknown branch",
      "bad-template",
    );
    try {
      if (inner !== null) token = blockToken(inner);
    } catch (refusal) {
      error = asRefusal(refusal);
    }
    if (token?.t !== "elseif" && token?.t !== "else") {
      current.error ??= error;
      return false;
    }
    if (current.each)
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
    return true;
  };

  /**
   * The blocks that an `{#await}` opened. They count as an `{#if}` that is
   * refused, and are only kept apart to find their own `{/await}`.
   */
  const awaits = new Set<AnswerBlock>();

  /**
   * The word of a block.
   *
   * @param block - The block.
   * @returns What stands in its closing tag.
   */
  const wordOf = (block: AnswerBlock): "each" | "if" | "await" =>
    block.each !== null ? "each" : awaits.has(block) ? "await" : "if";

  /**
   * Closes the innermost block of a kind, and those left open inside it with a
   * refusal, since they never closed. An end that closes nothing is only text.
   *
   * @param word - The word in the closing tag.
   * @param mistake - What is wrong with that tag, or null. Then the block is
   *   refused.
   */
  const endBlock = (word: "each" | "if" | "await", mistake: string | null) => {
    if (!open.some((block) => wordOf(block) === word)) return;
    for (
      let block = open.at(-1);
      block && wordOf(block) !== word;
      block = open.at(-1)
    )
      close(neverClosed());
    const ended = open.at(-1);
    if (ended && mistake !== null)
      ended.error ??= new ExprError(mistake, "bad-template");
    close(null);
  };

  /**
   * Refuses a block because of an end that may be none, as in `{/if it's}`,
   * `{/if "<svg>…</svg>"}` or `{/* c *\/ /if}/.test(x)}`. Whether the block ends
   * there isn't known either, so it stays open until an end that is right, and
   * the drawings up to there are refused with it.
   *
   * It is the innermost block of that kind, and those inside it are refused, too.
   * With none of that kind the end is text, like any end that closes nothing.
   *
   * @param tag - How the end starts, such as `{/if`.
   * @param isMention - Whether it may be only a word in a sentence. Otherwise no
   *   open block is one either, and a refused one stays so even without an end.
   */
  const refuseUnclearEnd = (tag: string, isMention: boolean) => {
    const outermost = open.findLastIndex((block) =>
      tag.endsWith(wordOf(block)),
    );
    if (outermost < 0) return;
    for (const block of open.slice(outermost))
      block.error ??= new ExprError("An end that isn't clear", "bad-template");
    if (!isMention) for (const block of open) block.isDoubtful = false;
  };

  /**
   * Opens an `{#await}`, which shows one of its branches as a promise goes on.
   * No drawing can wait for one, so those in it are refused.
   *
   * Outside any other block it can be a mention, which is doubtful like a tag in
   * a drawing that was cut off: without its end it is taken for a word in a
   * sentence and costs no drawing. Inside another block it is not. There a
   * `{:else}` after it may be the other block's, and as plain text it would let
   * both branches be shown.
   *
   * @param start - Where its tag is.
   */
  const pushAwait = (start: number) => {
    push(
      start,
      null,
      null,
      new ExprError(
        "An {#await} around a drawing is not supported",
        "bad-template",
      ),
      true,
    );
    const block = open.at(-1);
    if (block) awaits.add(block);
  };

  /**
   * Whether another block would be nested too deeply. Then it is only counted,
   * and the deepest one kept is refused.
   *
   * @returns True when it must not be opened.
   */
  const isTooDeep = (): boolean => {
    const deepest = open.at(-1);
    if (!deepest || open.length < MAX_BLOCKS) return false;
    ignored++;
    deepest.error ??= new ExprError("Blocks nested too deeply", "too-deep");
    return true;
  };

  /**
   * Opens a block whose tag has a mistake that a mention in a sentence has as
   * well: it never closes, as in `{#if it's false}…{/if}`, or it has space after
   * its `#`, as in `{# if a}…{/if}`.
   *
   * Its drawings are refused when its end comes, such as `{/if}`, because then a
   * block was meant. Without an end it is a word in a sentence, such as "Svelte
   * has {#if for this", and costs no drawing. Inside another block it is taken
   * for a block in any case: it may have been meant to hide what follows.
   *
   * @param start - Where its tag is.
   * @param tag - How the tag starts, such as `{#if`.
   * @param mistake - What is wrong with it.
   */
  const pushMistaken = (start: number, tag: string, mistake: string) => {
    if (isTooDeep()) return;
    if (tag.endsWith("await")) pushAwait(start);
    else
      push(
        start,
        tag.endsWith("each") ? UNREAD_EACH : null,
        null,
        new ExprError(mistake, "bad-template"),
        true,
      );
  };

  /**
   * Reads the tag of a definition, a block or its end.
   *
   * A definition goes to the innermost open block, and an opening tag starts a
   * new one. A closing tag goes to `endBlock`.
   *
   * An opening tag that can't be read still opens a block, with its refusal, so
   * that its closing tag finds it. Blocks past `MAX_BLOCKS` are only counted,
   * and refuse the deepest one kept.
   *
   * With space after its `#` or `/` a tag is a mistake, and so it is with a
   * comment before its word. `{# if a}` opens a block that is refused, and
   * `{/ if}` closes one, which is refused then. So does a closing tag with
   * anything after its word, such as `{/if note}`.
   *
   * @param start - Where it is.
   * @param tag - How it starts, such as `{#if`.
   * @param written - What its braces hold.
   * @param known - What is known to be wrong with it, or null.
   */
  const readTag = (
    start: number,
    tag: string,
    written: string,
    known: string | null,
  ) => {
    const inner = written.replace(SPACE_IN_TAG, "$1");
    const mistake =
      known ??
      (inner === written
        ? null
        : `Space after the ${inner.charAt(0)} of a tag`);
    if (mistake !== null && inner.startsWith("#")) {
      pushMistaken(start, tag, mistake);
      return;
    }
    const isOpening = inner.startsWith("#");
    if (isOpening && isTooDeep()) return;
    if (ignored > 0 && !inner.startsWith("@")) {
      if (inner.startsWith("/")) ignored--;
      return;
    }
    if (inner.startsWith("#await")) {
      // With nothing to wait for, it is only mentioned.
      if (inner !== "#await") pushAwait(start);
      return;
    }
    const [, word, rest] = CLOSING_TAG.exec(inner) ?? [];
    if (word === "each" || word === "if" || word === "await") {
      const isMistaken = rest !== "";
      endBlock(
        word,
        mistake ?? (isMistaken ? "Something after the word of a tag" : null),
      );
      return;
    }
    let token: ReturnType<typeof blockToken>;
    try {
      token = blockToken(inner);
    } catch (error) {
      if (isOpening)
        push(
          start,
          inner.startsWith("#each") ? UNREAD_EACH : null,
          null,
          asRefusal(error),
        );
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
    }
  };

  /** How many of the texts and comments in `page.hidden` were passed. */
  let passed = 0;

  /**
   * Goes over the page up to a place, without the texts and comments before it.
   * One that holds the place, or starts there, is passed over to its end, and so
   * is each that follows it at once. A row of a million backticks can be half a
   * million empty texts, and the reading would take up the rest of the row again
   * after each.
   *
   * @param from - Where the reading is.
   * @param to - The place.
   * @returns Where to read on: the place, or the end of what holds it.
   */
  const passOver = (from: number, to: number): number => {
    let reached = from;
    for (
      let part = page.hidden[passed];
      part && part.start <= Math.max(reached, to);
      part = page.hidden[passed]
    ) {
      passed++;
      // A tag or a drawing that was read as a whole can hold some, too.
      if (part.start < reached) continue;
      conditions.pass(reached, part.start);
      reached = part.end;
    }
    if (reached < to) conditions.pass(reached, to);
    return Math.max(reached, to);
  };

  let at = 0;
  for (
    let piece = ahead.search(PIECE, at);
    piece;
    piece = ahead.search(PIECE, at)
  ) {
    const [found] = piece;
    const start = piece.index;
    const reached = passOver(at, start);
    if (reached > start) {
      at = reached;
      continue;
    }
    at = start + found.length;
    if (found === "<svg") {
      let end = knownEnds.get(start);
      let template: WrittenDrawing["template"];
      try {
        if (ahead.isUsedUp) throw givenUp();
        end ??= ahead.endFrom(start, () => endOfDrawing(text, start));
        template = readTemplate(ahead.slice(start, end));
      } catch (error) {
        template = asRefusal(error);
      }
      if (end !== undefined) at = end;
      else {
        // Found by its text alone when its braces or tags don't match: its own
        // `</svg>`, or else the next drawing. Then this one was cut off, or it
        // is only a word in a sentence, and what stands between the two may
        // belong to the next one.
        const next = ahead.search(SVG_TAG, at);
        const isCutOff = next?.[0] === OPENS_SVG;
        end = next ? next.index + (isCutOff ? 0 : next[0].length) : text.length;
        if (isCutOff) doubtfulUntil = end;
        else at = end;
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
      at = ahead.after("-->", at) ?? at;
    } else if (found === "{") {
      const end = page.read(start);
      let tag = matchAt(TAG_IN_BRACES, text, start)?.[0];
      // Outside any block the word of a branch is only text.
      let isBranch = open.length > 0 && matchAt(BRANCH, text, start) !== null;
      let mistake: string | null = null;
      // Where the word of the tag is, when a comment stands before it.
      let wordAt: number | null = null;
      if (tag === undefined && !isBranch && !ahead.isUsedUp) {
        const behind = startBehindComments(start);
        if (behind !== null) {
          tag = matchAt(TAG_IN_BRACES, behind.start, 0)?.[0];
          isBranch =
            open.length > 0 && matchAt(BRANCH, behind.start, 0) !== null;
          mistake = "A comment before the word of a tag";
          wordAt = behind.wordAt;
          if (tag?.includes("/") && end !== null) {
            // `page` could only read it as a regular expression, such as `/if}/`.
            // That is hardly meant, and neither is clear enough to draw.
            refuseUnclearEnd(tag, false);
            tag = undefined;
          }
        }
      }
      if ((tag !== undefined || isBranch) && !ahead.isUsedUp) {
        const isDefinition = tag?.includes("@") ?? false;
        const close = endOfTag(start, end, isDefinition);
        const inner =
          close === null ? null : ahead.slice(start + 1, close).trim();
        let isRead = inner !== null;
        if (isBranch) isRead = addBranch(inner);
        else if (tag !== undefined && inner !== null && close !== null) {
          let written = inner;
          if (wordAt !== null)
            // Without the comment a definition is a right one. Of any other tag
            // only the word counts, since its block is refused.
            written = isDefinition
              ? `@${text.slice(wordAt, close)}`.trim()
              : tag.slice(1);
          readTag(start, tag, written, mistake);
        } else if (tag?.includes("#"))
          pushMistaken(start, tag, "The tag of a block never closes");
        else if (tag?.includes("/")) refuseUnclearEnd(tag, true);
        if (isRead && close !== null) {
          at = close + 1;
          continue;
        }
        // Only its start counts, and reading goes on inside it.
      }
      // No expression, but what starts so is a comment all the same.
      if (end === null && text.startsWith("{/*", start))
        at = ahead.after("*/", at + 2) ?? at;
      conditions.openBrace(start);
    } else if (found.startsWith("<"))
      // Only for what it hides; a drawing in it is found on the way.
      page.read(start);
    else at = code.endOf(start, found);
  }
  passOver(at, text.length);
  if (ahead.isUsedUp) conditions.giveUp();
  for (let block = open.at(-1); block; block = open.at(-1)) {
    if (ahead.isUsedUp) block.isDoubtful = false;
    close(ahead.isUsedUp ? givenUp() : neverClosed());
  }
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

/**
 * The steps a whole answer may use.
 *
 * Past 2^53 - 1 a number can no longer hold every whole number, so that taking
 * one step off could change nothing. `maxSteps` may be as large as that, so the
 * answer's share stops there, too. Nobody can wait for so many steps, so no
 * answer notices.
 *
 * @param maxSteps - The steps of one drawing.
 * @returns `STEP_BUDGETS` times as many, but no more than can be counted.
 */
export const stepsOfAnswer = (maxSteps: number): number =>
  Math.min(maxSteps * STEP_BUDGETS, Number.MAX_SAFE_INTEGER);

/** The same for the size of what is made. */
const SIZE_BUDGETS = 3;

/**
 * The longest answer that is read, in characters. The longest real one known
 * has less than a tenth of that.
 */
const MAX_ANSWER = 2_000_000;

/**
 * How many drawings and blocks of an answer are gone through, each round of a
 * loop counted again. Without it a loop could give any number of tiny ones.
 *
 * Every drawing after that is refused with `too-much-work` (`Run.reasonFor`).
 * All are still in the list, since a caller must learn about every drawing of
 * the text. What a loop has left is refused only once, so the list can't grow
 * past what the answer's own length allows.
 */
const MAX_PARTS = 50_000;

/**
 * What a round of a loop around a drawing counts for in size, besides the names
 * copied for it. The variables of all rounds are kept until the last one is
 * shown, and this many rounds more than `MAX_PARTS` could never be shown.
 */
const ROUND_COST = 64;

/** What the blocks around a drawing add to its names, from the outside in. */
interface Layer {
  /** The variables of a loop's round. */
  names: Scope;

  /** The definitions beside the drawing or around it. */
  definitions: DefinitionList;

  /**
   * Tells this block, and this round of it, from all others. It is a part of
   * what decides the random numbers of its definitions, so that each round has
   * its own.
   */
  round: string;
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

  /** The refusal of every drawing that comes after nothing was left. */
  private readonly nothingLeft = tooMuchWork();

  /** The caller's names, without those the answer defines itself. */
  private readonly scope: Scope;

  /**
   * What decides the random numbers of the answer's definitions, together with
   * where each stands. It is another one each time an answer is converted, and
   * stays the same for all of its drawings (random.ts).
   */
  private readonly seed = `${String(Math.random())}${String(Math.random())}`;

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
    private readonly top: Contents,
    scope: Scope,
    private readonly options: SvgOptions,
    maxSteps: number | undefined,
  ) {
    this.full = drawingBudget(maxSteps);
    this.budget = {
      steps: stepsOfAnswer(this.full.steps),
      size: this.full.size * SIZE_BUDGETS,
      depth: 0,
    };
    // The caller's own names are the caller's to limit.
    const others = drawingBudget();
    this.scope = withoutNames(top.definitions.names, scope, others);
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
   * Why a drawing is refused that has a reason of its own, such as a mistake in
   * its template or in a block around it.
   *
   * Once nothing is left for the answer, that comes first, for every drawing
   * alike. A caller can tell by it that the answer was given up there and that a
   * higher limit may show more. Otherwise the last drawings would seem to have
   * been looked at.
   *
   * @param error - Its own reason.
   * @returns That, or the one for an answer with nothing left.
   */
  private reasonFor(error: ExprError): ExprError {
    return this.isSpent ? this.nothingLeft : error;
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
   * @param work - What to do, given the budget and what it can see.
   * @returns What `work` returned, or the refusal.
   */
  private withBudget<T>(
    start: number,
    layers: Layer[],
    work: (budget: Budget, around: Surroundings) => T,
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
    try {
      const around = this.surroundingsOf(start, layers);
      useDefinitions(budget, around.place?.find ?? (() => undefined));
      return work(budget, around);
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
   * What a place in the answer can see: the caller's names, the definitions
   * outside any block, and what each block around the place adds.
   *
   * It is made anew for each budget, because a definition is worked out, and
   * paid for, by the drawing that uses it. What a loop's round and the
   * definitions of a block need is charged. Those outside any block are not
   * gone through here, but looked up by name.
   *
   * @param start - The place. It tells also which definitions of the blocks
   *   around it stand before it, since the places in an answer count through.
   * @param layers - What the blocks add.
   * @returns The names and definitions.
   * @throws {ExprError} With `too-much-work` when the budget runs out.
   */
  private surroundingsOf(start: number, layers: Layer[]): Surroundings {
    const { budget, top } = this;
    let { scope, seed } = this;
    const outermost = new RunningDefinitions(
      top.definitions,
      scope,
      budget,
      seed,
    );
    let place: DefinitionPlace | null = new DefinitionPlace(
      outermost,
      start,
      null,
    );
    for (const { names, definitions, round } of layers) {
      chargeNames(
        budget,
        Object.keys(scope).length + Object.keys(names).length,
      );
      // A copy without a prototype, as every scope is; create gives any.
      scope = Object.assign(Object.create(null) as Scope, scope, names);
      seed += `:${round}`;
      ({ scope, place } = enterDefinitions(
        definitions,
        start,
        { scope, place },
        budget,
        seed,
      ));
    }
    return { scope, place };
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
   * A drawing that could not be read has its reason already. Any other is run
   * and finished with what is left of the answer's budget. The length of its
   * SVG is then charged to the answer, because the result stays in memory until
   * the caller gets the list. It is charged to the answer and not to the
   * drawing, whose own work is done by then. An SVG the answer can't pay is
   * dropped, and the drawing refused like any other for which nothing is left:
   * the finished SVG can be a few times longer than the markup that was paid
   * for.
   *
   * @param drawing - The drawing.
   * @param layers - What the blocks around it add.
   */
  private draw(drawing: WrittenDrawing, layers: Layer[]): void {
    const { start, end, template } = drawing;
    const svg =
      template instanceof ExprError
        ? this.reasonFor(template)
        : this.withBudget(start, layers, (budget, around) =>
            drawTemplate(template, budget, around, this.options),
          );
    if (svg instanceof ExprError) {
      this.drawings.push({ start, end, error: svg });
      return;
    }
    try {
      spend(this.budget, svg.length, 0);
      this.drawings.push({ start, end, svg });
    } catch {
      // `spend` refuses for no other reason, and its message is about a single
      // drawing. Below 0 means that it asked for more than there was.
      this.budget.size = 0;
      this.drawings.push({ start, end, error: tooMuchWork() });
    }
  }

  /**
   * Refuses every drawing in a block, once each. That costs something, too: a
   * loop could do it any number of times. Each is a part, and once nothing is
   * left it gets the same reason as a drawing outside a block does.
   *
   * @param block - The block.
   * @param error - Why, as long as something is left.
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
        this.drawings.push({ start, end, error: this.reasonFor(error) });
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
    const rounds = this.withBudget(block.start, layers, (budget, { scope }) =>
      listItems(evalInDrawing(each.src, scope, budget), budget).map(
        (item, i) => {
          spend(budget, ROUND_COST);
          // Several drawings see the item, and none may change it for the next.
          share(item);
          // A fallback in the pattern can use the names around the loop. As in
          // `surroundingsOf`, create gives any.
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
    const { definitions } = branch.body;
    for (const [i, names] of rounds.entries()) {
      if (this.isSpent) {
        // One refusal of each drawing stands for all rounds that are left.
        this.refuse(block, tooMuchWork());
        return;
      }
      const round = `${String(block.start)}/${String(i)}`;
      this.show(branch.body.parts, [...layers, { names, definitions, round }]);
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
    const branch = this.withBudget(block.start, layers, (budget, { scope }) =>
      block.branches.find(
        ({ src }) => src === null || evalInDrawing(src, scope, budget),
      ),
    );
    if (branch instanceof ExprError) this.refuse(block, branch);
    else if (branch)
      this.show(branch.body.parts, [
        ...layers,
        {
          names: {},
          definitions: branch.body.definitions,
          round: String(block.start),
        },
      ]);
  }
}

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
