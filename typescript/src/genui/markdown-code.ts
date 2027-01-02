/**
 * Where the code in an answer's Markdown ends.
 *
 * A drawing in a code block or in inline code is an example, so the reader of
 * an answer (answer.ts) passes over both. How far each goes depends on the lists
 * and quotations around it, which Markdown writes at the start of every line.
 * This module follows those, as CommonMark says, and nothing else of Markdown.
 *
 * It is read from front to back with the answer, and each line once or twice:
 * once to see where code ends, and once more when it turned out to be outside.
 */

/**
 * The end of a line. CommonMark has these three, and not the two rarer ones of
 * JavaScript.
 */
const LINE_END = /\r\n?|\n/g;

/** The width of a tab: it goes on to the next column that this divides. */
const TAB_WIDTH = 4;

/** From so many columns on, a line is code by its indentation alone. */
const CODE_INDENT = 4;

/** So many marks or more start a block of code. */
const FENCE_MARKS = 3;

/** The marks of a code block, at the start of what a line says. */
const FENCE = /`{3,}|~{3,}/y;

/** The same with nothing but space after them, as a block ends. */
const CLOSING_FENCE = /(`{3,}|~{3,})[ \t]*(?=[\r\n]|$)/y;

/** A heading, which is always one line. */
const HEADING = /#{1,6}(?=[ \t\r\n]|$)/y;

/** The line of `=` or `-` under a paragraph that makes it a heading. */
const UNDERLINE = /(?:=+|-+)[ \t]*(?=[\r\n]|$)/y;

/** What starts an item of a list. CommonMark allows nine digits. */
const ITEM_MARKER = /(?:[-+*]|(\d{1,9})[.)])(?=[ \t\r\n]|$)/y;

/** What a line across the page is made of, with space between. */
const RULE_MARKS = "-*_";

/** So many of them make one. */
const RULE_LENGTH = 3;

/** A list item or a quotation that is open. */
type Container =
  | {
      /** Tells it from a list item. */
      type: "quote";
    }
  | {
      /** Tells it from a quotation. */
      type: "item";

      /** How many columns a line must be indented by to belong to it. */
      width: number;
    };

/**
 * A place in a line, with its column. The space up to the next character has
 * been looked at already, so a tab can be taken in parts: only `column` moves.
 */
interface Cursor {
  /** The column up to which the line is taken. */
  column: number;

  /** Where the next character that is no space or tab stands. */
  next: number;

  /** The column of that character. */
  nextColumn: number;
}

/** A line, as far as it is about code. */
interface Line {
  /** Where it starts. */
  start: number;

  /** Where its text starts, after the marks of its containers and space. */
  rest: number;

  /** By how many columns that is indented in its innermost container. */
  indent: number;

  /** Whether it goes on with the paragraph or markup of the line before. */
  isContinued: boolean;
}

/**
 * What the last line was, as far as the next one depends on it: a paragraph,
 * which the next line may go on with even outside its container; markup of the
 * page, which has no such right; or anything that ends with its line.
 */
type Leaf = "paragraph" | "markup" | "none";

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

/**
 * Finds where the pieces of code in an answer end, from front to back.
 *
 * It keeps the list items and quotations that are open at the line it has
 * reached. A line belongs to an item when it is indented as far as the item's
 * text, and to a quotation when it has its `>`. One that doesn't closes them,
 * and a code block inside with them. Only a paragraph goes on without these
 * marks, which CommonMark calls a lazy line.
 */
export class MarkdownCode {
  /** The open lists' items and quotations, from the outside in. */
  private readonly containers: Container[] = [];

  /**
   * Where in `containers` the quotations are. An empty line belongs to every
   * item up to the next of these, and is thus done in one step: hundreds of
   * thousands of empty lines can follow as many items inside each other.
   */
  private readonly quotes: number[] = [];

  /** Where the first line starts that was not read yet. */
  private nextLine = 0;

  /** The last line read, or null before the first. */
  private line: Line | null = null;

  /** What that line was. */
  private leaf: Leaf = "none";

  /** Whether the innermost container is an item without any text so far. */
  private isItemEmpty = false;

  /** Where the runs of backticks start, in order, by their length. */
  private runs: Map<number, number[]> | null = null;

  /**
   * How many runs of each length the reading has passed. Since it only goes
   * forward, no run before these is ever asked for again.
   */
  private readonly passedRuns = new Map<number, number>();

  /** Where the paragraph that was looked at last ends. */
  private paragraphEnd = 0;

  /**
   * Starts at the beginning of an answer.
   *
   * @param text - The answer.
   */
  constructor(private readonly text: string) {}

  /**
   * Finds where a piece of code ends.
   *
   * A block starts where a line's text starts, with three marks or more. It
   * ends at a line that holds only the same mark, at least as many times, or
   * where the list item or quotation around it ends, or with the answer.
   * Backticks with another backtick later in their line can't start a block,
   * since Markdown allows none in a block's first line.
   *
   * Indented by four columns or more, the marks are no fence: CommonMark takes
   * all of it for code by its indentation. That ends at the first line with
   * less, so the search for the closing marks ends there as well. Only the code
   * up to the closing marks is passed over, though the indented text may go on:
   * parts of the page are often indented that far, and a drawing among them
   * must not be lost. In the middle of a paragraph such a line is only more of
   * its text.
   *
   * Other backticks are inline code. It ends at the next run of exactly as many
   * in the same paragraph. A paragraph ends at an empty line, and at a line that
   * starts something new, such as the next item of a list. A backtick after a
   * backslash is only a character, and so are marks that start no code. Only
   * the marks themselves are passed over then: skipping more would hide a
   * drawing after them.
   *
   * @param start - Where its first mark is, never before that of an earlier
   *   call.
   * @param marks - Its marks, as many as stand there: backticks, or tildes.
   * @returns The place after it, or just after the marks when they start no
   *   code.
   */
  endOf(start: number, marks: string): number {
    const after = start + marks.length;
    this.readUpTo(start);

    const { line } = this;
    if (
      line?.rest === start &&
      marks.length >= FENCE_MARKS &&
      this.isFence(start) &&
      !(line.isContinued && line.indent >= CODE_INDENT)
    )
      return this.endOfBlock(marks, line.indent >= CODE_INDENT);

    if (marks.startsWith("~")) return after;
    // Of several, a backslash takes only the first; the rest is asked for next.
    if (this.isEscaped(start)) return start + 1;

    const close = this.nextRun(marks.length, after);
    if (close === undefined) return after;
    return close < this.endOfParagraph(start) ? close + marks.length : after;
  }

  /**
   * Whether the marks at the start of a line can start a block of code.
   *
   * @param at - Where the line's text starts.
   * @returns True for three tildes or more, and for as many backticks without
   *   another one later in the line.
   */
  private isFence(at: number): boolean {
    const marks = matchAt(FENCE, this.text, at)?.[0];
    if (marks === undefined) return false;
    if (marks.startsWith("~")) return true;
    const stop = /[`\r\n]/g;
    stop.lastIndex = at + marks.length;
    return stop.exec(this.text)?.[0] !== "`";
  }

  /**
   * Whether a character has a backslash before it that counts. Of two in a row
   * the first only makes the second a character.
   *
   * @param at - Where the character is.
   * @returns True after an odd number of backslashes.
   */
  private isEscaped(at: number): boolean {
    let first = at;
    while (this.text.charAt(first - 1) === "\\") first--;
    return (at - first) % 2 === 1;
  }

  /**
   * The next run of exactly as many backticks. The runs are listed by their
   * length when the first inline code is met, so the answer is gone through
   * once. Nothing is searched with a pattern made from the marks: an answer can
   * have tens of thousands in a row, and an engine refuses a pattern that long.
   *
   * @param length - How many.
   * @param from - Where to start, never before an earlier call's.
   * @returns Where it starts, or undefined when there is none.
   */
  private nextRun(length: number, from: number): number | undefined {
    if (!this.runs) {
      this.runs = new Map();
      for (const { 0: run, index } of this.text.matchAll(/`+/g)) {
        const same = this.runs.get(run.length);
        if (same) same.push(index);
        else this.runs.set(run.length, [index]);
      }
    }
    const all = this.runs.get(length) ?? [];
    let passed = this.passedRuns.get(length) ?? 0;
    while ((all[passed] ?? from) < from) passed++;
    this.passedRuns.set(length, passed);
    return all[passed];
  }

  /**
   * Where the paragraph around a place ends, by reading on to the first line
   * that doesn't go on with it. It is kept until the reading has passed it: a
   * paragraph can hold any number of backticks.
   *
   * @param at - The place, in a line that was read.
   * @returns Where that line starts, or the end of the text.
   */
  private endOfParagraph(at: number): number {
    if (at < this.paragraphEnd) return this.paragraphEnd;
    while (this.nextLine < this.text.length)
      if (!this.readLine().isContinued) {
        this.paragraphEnd = this.line?.start ?? this.nextLine;
        return this.paragraphEnd;
      }
    this.paragraphEnd = this.text.length;
    return this.paragraphEnd;
  }

  /**
   * Finds the end of the block of code whose first line was read last.
   *
   * A line outside one of its containers ends it, and is not taken, so that it
   * is read again as an ordinary line.
   *
   * @param marks - The marks it starts with.
   * @param isIndented - Whether it is code by its indentation.
   * @returns The end of its last line, or the start of the line that ended it.
   */
  private endOfBlock(marks: string, isIndented: boolean): number {
    const { text } = this;
    this.leaf = "none";
    while (this.nextLine < text.length) {
      const start = this.nextLine;
      const { matched, cursor, isBlank } = this.matchContainers(start);
      if (matched < this.containers.length) return start;

      const isCode = cursor.nextColumn - cursor.column >= CODE_INDENT;
      if (isIndented && !isCode && !isBlank) return start;
      const lineEnd = this.takeLine(cursor.next);
      if (isCode !== isIndented) continue;
      const closing = matchAt(CLOSING_FENCE, text, cursor.next)?.[1];
      if (closing?.startsWith(marks)) return lineEnd;
    }
    return text.length;
  }

  /**
   * Reads lines until the one that a place is in was read.
   *
   * @param at - The place.
   */
  private readUpTo(at: number): void {
    while (this.nextLine <= at && this.nextLine < this.text.length)
      this.readLine();
  }

  /**
   * Notes that a line was read.
   *
   * @param from - Any place in it.
   * @returns Where it ends, before the characters that end it.
   */
  private takeLine(from: number): number {
    LINE_END.lastIndex = from;
    const found = LINE_END.exec(this.text);
    const end = found?.index ?? this.text.length;
    this.nextLine = end + (found?.[0].length ?? 0);
    return end;
  }

  /**
   * Goes over the spaces and tabs at a place.
   *
   * @param at - The place.
   * @param column - Its column.
   * @returns The cursor, with nothing of the space taken.
   */
  private cursorAt(at: number, column: number): Cursor {
    let next = at;
    let nextColumn = column;
    for (; ; next++) {
      const character = this.text.charAt(next);
      if (character === " ") nextColumn++;
      else if (character === "\t")
        nextColumn += TAB_WIDTH - (nextColumn % TAB_WIDTH);
      else return { column, next, nextColumn };
    }
  }

  /**
   * Whether nothing but space is left of a line.
   *
   * @param cursor - The place in it.
   * @returns True at the end of the line or the text.
   */
  private isAtLineEnd({ next }: Cursor): boolean {
    const character = this.text.charAt(next);
    return character === "" || character === "\n" || character === "\r";
  }

  /**
   * Takes the mark of a quotation, with one column of the space after it.
   *
   * @param cursor - The place of its `>`.
   * @returns The place after it.
   */
  private afterQuoteMark(cursor: Cursor): Cursor {
    const after = this.cursorAt(cursor.next + 1, cursor.nextColumn + 1);
    if (after.nextColumn > after.column) after.column++;
    return after;
  }

  /**
   * Sees to which of the open containers a line belongs, from the outside in.
   *
   * @param start - Where the line starts.
   * @returns How many it belongs to, the place after their marks, and whether
   *   nothing follows there.
   */
  private matchContainers(start: number): {
    matched: number;
    cursor: Cursor;
    isBlank: boolean;
  } {
    const { containers, quotes } = this;
    let cursor = this.cursorAt(start, 0);
    let isBlank = this.isAtLineEnd(cursor);
    let matchedQuotes = 0;
    let matched = 0;
    while (matched < containers.length) {
      if (isBlank) {
        matched = quotes[matchedQuotes] ?? containers.length;
        break;
      }
      const container = containers[matched];
      const indent = cursor.nextColumn - cursor.column;
      if (container?.type === "item") {
        if (indent < container.width) break;
        cursor.column += container.width;
      } else {
        if (indent >= CODE_INDENT || this.text.charAt(cursor.next) !== ">")
          break;
        cursor = this.afterQuoteMark(cursor);
        isBlank = this.isAtLineEnd(cursor);
        matchedQuotes++;
      }
      matched++;
    }
    return { matched, cursor, isBlank };
  }

  /**
   * Closes the innermost containers.
   *
   * @param kept - How many stay open.
   */
  private closeTo(kept: number): void {
    const { containers, quotes } = this;
    while (containers.length > kept) containers.pop();
    while ((quotes.at(-1) ?? -1) >= kept) quotes.pop();
  }

  /**
   * Reads the next line, which changes what is open.
   *
   * First come the containers that are open already, then those the line starts
   * itself. What is left says whether it goes on with the paragraph before it.
   * It does when it has text and that text starts nothing new; then it may even
   * lack the marks of the paragraph's containers, and these stay open.
   *
   * A list item with another number than 1 can't start in the middle of a
   * paragraph. It can where the line lacks the marks of the paragraph's
   * containers, as the `2.` after `> text` does: the paragraph is inside the
   * quotation, and the line is not. CommonMark's words could be read the other
   * way. GitHub and the usual programs for Markdown all start a list there, and
   * what they show is what a reader sees.
   *
   * Markup of the page at the start of a line counts as a paragraph without
   * that last right, up to an empty line. CommonMark wouldn't see a code block
   * in it. A person who writes three backticks there means one, though, so it
   * is taken for one.
   *
   * @returns The line.
   */
  private readLine(): Line {
    const { text, containers } = this;
    const start = this.nextLine;
    const before = this.leaf;
    const { matched, cursor: first, isBlank } = this.matchContainers(start);
    const isInside = matched === containers.length;
    if (isBlank) {
      // An item whose first two lines are empty ends with the second.
      this.closeTo(isInside && this.isItemEmpty ? matched - 1 : matched);
      this.isItemEmpty = false;
      return this.finishLine(start, first, false, "none");
    }

    const cursor = this.openContainers(
      first,
      matched,
      isInside && before === "paragraph",
    );
    const isNew = cursor !== first;
    const indent = cursor.nextColumn - cursor.column;
    this.isItemEmpty = isNew && this.isAtLineEnd(cursor);
    if (this.isItemEmpty) return this.finishLine(start, cursor, false, "none");

    const isOneLine =
      indent < CODE_INDENT &&
      (this.isFence(cursor.next) ||
        matchAt(HEADING, text, cursor.next) !== null ||
        this.isRule(cursor.next));
    const canContinue = isInside ? before !== "none" : before === "paragraph";
    if (!isNew && !isOneLine && canContinue) {
      const isUnderline =
        isInside &&
        before === "paragraph" &&
        indent < CODE_INDENT &&
        matchAt(UNDERLINE, text, cursor.next) !== null;
      return this.finishLine(
        start,
        cursor,
        true,
        isUnderline ? "none" : before,
      );
    }

    if (!isNew) this.closeTo(matched);
    if (isOneLine || indent >= CODE_INDENT)
      return this.finishLine(start, cursor, false, "none");
    const isMarkup = text.charAt(cursor.next) === "<";
    return this.finishLine(
      start,
      cursor,
      false,
      isMarkup ? "markup" : "paragraph",
    );
  }

  /**
   * Keeps what was found out about a line.
   *
   * @param start - Where it starts.
   * @param cursor - Where its text starts.
   * @param isContinued - Whether it goes on with the line before.
   * @param leaf - What it is.
   * @returns The line.
   */
  private finishLine(
    start: number,
    cursor: Cursor,
    isContinued: boolean,
    leaf: Leaf,
  ): Line {
    this.takeLine(cursor.next);
    this.leaf = leaf;
    this.line = {
      start,
      rest: cursor.next,
      indent: cursor.nextColumn - cursor.column,
      isContinued,
    };
    return this.line;
  }

  /**
   * Opens the list items and quotations that a line starts, one inside the
   * other, as in `- > 1. text`. The containers it doesn't belong to are closed
   * when the first is opened.
   *
   * Right after a paragraph, a number other than 1 starts no list, and neither
   * does a mark with nothing after it: both are far more often a part of the
   * sentence. A line across the page, such as `* * *`, is no list either.
   *
   * @param first - The place after the marks of the containers it belongs to.
   * @param matched - How many those are.
   * @param isInParagraph - Whether the line could go on with a paragraph.
   * @returns The place after all marks; the same object when it starts none.
   */
  private openContainers(
    first: Cursor,
    matched: number,
    isInParagraph: boolean,
  ): Cursor {
    const { text, containers } = this;
    let cursor = first;
    for (;;) {
      const at = cursor.next;
      const indent = cursor.nextColumn - cursor.column;
      if (indent >= CODE_INDENT) return cursor;
      const isFirst = cursor === first;

      if (text.charAt(at) === ">") {
        if (isFirst) this.closeTo(matched);
        this.quotes.push(containers.length);
        containers.push({ type: "quote" });
        cursor = this.afterQuoteMark(cursor);
        continue;
      }

      const marker = matchAt(ITEM_MARKER, text, at);
      if (!marker || this.isRule(at)) return cursor;
      const [mark, number] = marker;
      const after = this.cursorAt(
        at + mark.length,
        cursor.nextColumn + mark.length,
      );
      const isEmpty = this.isAtLineEnd(after);
      if (isFirst && isInParagraph)
        if (isEmpty || (number !== undefined && Number(number) !== 1))
          return cursor;

      // With five columns of space or more, all but the first are a part of the
      // text, which is then code by its indentation.
      const space = after.nextColumn - after.column;
      const taken = isEmpty || space > CODE_INDENT ? 1 : space;
      if (isFirst) this.closeTo(matched);
      containers.push({ type: "item", width: indent + mark.length + taken });
      if (!isEmpty) after.column += taken;
      cursor = after;
    }
  }

  /** Where the last line looked at by `isRule` ends; -1 before the first. */
  private ruleLineEnd = -1;

  /** From where on that line holds nothing but one mark of a rule and space. */
  private ruleFrom = 0;

  /** Where the third of these marks from its end is; -1 when there is none. */
  private ruleUntil = -1;

  /**
   * Whether a line is a rule across the page from a place on: three marks or
   * more of one kind, with nothing but space between them.
   *
   * A line of a million `-` has as many places that a list could start at. So
   * it is gone through once, from its end, and then each place is only compared
   * with what was found.
   *
   * @param at - The place, where a mark may stand.
   * @returns True for a rule.
   */
  private isRule(at: number): boolean {
    const { text } = this;
    if (!RULE_MARKS.includes(text.charAt(at))) return false;
    if (at >= this.ruleLineEnd) {
      LINE_END.lastIndex = at;
      this.ruleLineEnd = LINE_END.exec(text)?.index ?? text.length;
      this.ruleUntil = -1;
      let mark = "";
      let count = 0;
      let place = this.ruleLineEnd - 1;
      for (; place >= at; place--) {
        const character = text.charAt(place);
        if (character === " " || character === "\t") continue;
        mark ||= character;
        if (character !== mark) break;
        count++;
        if (count === RULE_LENGTH) this.ruleUntil = place;
      }
      this.ruleFrom = place + 1;
    }
    return at >= this.ruleFrom && at <= this.ruleUntil;
  }
}
