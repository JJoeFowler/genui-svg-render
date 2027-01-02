/**
 * What is text and what is markup in the tags and braces of a page.
 *
 * Around the drawings of an answer stand parts of a page, such as
 * `<Card title="…">` and `{rows.map(row => <p>{row}</p>)}`. Their texts in
 * quotes, template literals, regular expressions and comments can hold anything,
 * an `<svg>` or a brace included, and none of it means what it says elsewhere.
 * This module finds those parts, so that the reader of an answer (answer.ts) can
 * pass over them.
 *
 * It reads the words and signs of JavaScript, JSX and Svelte, and knows just
 * enough of their grammar to tell where a value can stand. That serves two
 * purposes. It tells a text from an apostrophe and a regular expression from a
 * division. And it tells an expression from a sentence: an answer is text, in
 * which a person writes `{` or `<` for other reasons, and there two words stand
 * side by side, which in an expression they never do. Such a brace or tag is
 * given up, and everything in it counts as the plain text it is.
 *
 * So most mistakes here leave a drawing in the list. One can also take a drawing
 * out, when a sentence happens to be right code: in
 * `Type '{' <svg>…</svg> and '}' after it.` the brace holds the text
 * `' <svg>…</svg> and '`.
 *
 * Time: one try goes over each character a few times at most. A pattern here
 * takes what it matched, or it fails within a few characters. Those that could
 * read far and then fail are built so that they can't: each says how. But a try
 * that fails as a whole was for nothing, and the next one may start right after
 * its first character. So every try is charged to the answer's `LookAhead`, up
 * to the last character it has looked at.
 */

import type { LookAhead } from "./look-ahead.js";

/** What is passed over: the text from `start` up to `end`. */
interface Hidden {
  /** Where it starts. */
  readonly start: number;

  /** The place after it. */
  readonly end: number;
}

/**
 * A bracket or piece of markup that is open, with what has to be known to go on
 * once what is inside it has ended.
 */
type Frame =
  | {
      /** Code in brackets, or in the `${…}` of a template literal. */
      type: "code";

      /** Where its bracket is. */
      start: number;

      /** The bracket that ends it. */
      closer: ")" | "]" | "}";

      /**
       * Whether it can hold statements or the keys of an object: a `{` inside
       * an expression can, and one of the page can't.
       */
      isBody: boolean;

      /**
       * Whether it is the head of a statement, as in `if (…)`. What follows it
       * is the next statement, and not something that goes on with a value.
       */
      isHead: boolean;

      /** How many `?` in it still wait for their `:`. */
      questions: number;
    }
  | {
      /** The text of a template literal. */
      type: "template";

      /** Where its backtick is. */
      start: number;
    }
  | {
      /** A tag, from its name to its `>`. */
      type: "tag";

      /** Its name. */
      name: string;

      /** Whether the next attribute may start here: space stands before it. */
      isSeparated: boolean;

      /** Whether an attribute with a value came already. */
      hasValue: boolean;
    }
  | {
      /** What stands between a tag and its closing one. */
      type: "children";

      /** The name of both; empty for `<>`. */
      name: string;
    };

/**
 * What may come next in code.
 *
 * - `start`: a value, or the end of the bracket, as after a `(` or a comma.
 * - `value`: a value and nothing else, as after a `+`.
 * - `name`: the name of a property, as after a dot.
 * - `sign`: anything that goes on with a value or ends it, but no other value.
 * - `after-parenthesis`: the same, or the body of a function or an `if`.
 * - `after-body`: the same, or the next statement.
 */
type Expected =
  "start" | "value" | "name" | "sign" | "after-parenthesis" | "after-body";

/** Space in code and in tags. */
const SPACE = /\s+/y;

/** What ends a line in JavaScript. */
const LINE_BREAK = /[\n\r\u2028\u2029]/;

/** The same, for a search. */
const NEXT_LINE_BREAK = /[\n\r\u2028\u2029]/g;

/**
 * A name, a word of JavaScript or the digits of a number. Everything outside
 * ASCII counts as a letter, except for space. Listed are all signs of ASCII
 * that no name can have.
 */
// eslint-disable-next-line no-control-regex -- leaves out all other signs
const WORD = /[^\x00-#%&'()*+,\-./:;<=>?@[\\\]^`{|}~\x7f\s]+/y;

/** The words after which a value or a statement follows, or nothing. */
const WORDS_BEFORE_VALUE = new Set(
  (
    "await case catch const delete do else finally for function if let " +
    "new return switch throw try typeof var void while yield"
  ).split(" "),
);

/**
 * The words whose `(…)` is the head of a statement. Only there does a slash after
 * the `)` start a regular expression, as in `if (a) /b/.test(c)`. After any other
 * it divides, as in `(a + b) / 2`.
 */
const WORDS_BEFORE_HEAD = new Set(["for", "if", "while"]);

/** The words that a `*` belongs to when it follows them. */
const WORDS_BEFORE_STAR = new Set(["function", "yield"]);

/**
 * The words that can stand before a name or alone, as in `async x => …`,
 * `{get size() {…}}` and `break outer`. Some are ordinary names elsewhere, as in
 * `async = true`.
 */
const WORDS_BEFORE_NAME = new Set(["async", "break", "continue", "get", "set"]);

/** The words that stand between two values. */
const WORDS_BETWEEN_VALUES = new Set(["as", "in", "instanceof", "of"]);

/** A sign between two values. The longest must come first. */
const SIGN_BETWEEN =
  /=>|[=!]==?|\*\*=?|&&=?|\|\|=?|\?\?=?|<<=?|>>>?=?|[<>]=?|[-+*/%&|^]=?|=/y;

/** A sign before a value. With a `=` after it, it stands between two. */
const SIGN_BEFORE = /\.\.\.|\+\+|--|[-+!](?!=)|~/y;

/** A sign after a value, which goes on: `i++`, and the `!` of TypeScript. */
const SIGN_AFTER = /\+\+|--|!(?!=)/y;

/**
 * The dots before a property: `a.b` and `a?.b`. The second is none before a
 * digit, as in `a?.5:1`.
 */
const DOT = /\.|\?\.(?![0-9])/y;

/** The dot of a number such as `.5`. */
const DECIMAL_POINT = /\.(?=[0-9])/y;

/** What can end a text in quotes, for each kind, or hide its end. */
const IN_TEXT = { '"': /["\\\n\r]/g, "'": /['\\\n\r]/g } as const;

/** The same in a template literal. */
const IN_TEMPLATE = /[`\\]|\$\{/g;

/** The same in a regular expression, where brackets hide a slash. */
const IN_PATTERN = /[/\\[\]\n\r\u2028\u2029]/g;

/** The letters that can stand behind a regular expression, as in `/a/gi`. */
const FLAGS = /^[dgimsuvy]*$/;

/** What matters between a tag and its closing one. */
const IN_CHILDREN = /[{<]/g;

/** The start of a drawing. */
const DRAWING = /<svg(?=[\s/>])/y;

/**
 * The start of any other tag. A name can have dots, as in `<Card.Title>`. What
 * follows it is checked apart (`AFTER_NAME`), so that the length of a name that
 * starts no tag is known, and charged.
 */
const TAG = /<([A-Za-z][\w.:-]*)/y;

/** What can follow a tag's name, besides the end of the answer. */
const AFTER_NAME = /[\s/>]/;

/**
 * A closing tag. Its name ends before a `<` or `{`, where the reading would stop
 * next anyway. Otherwise each `</` of a long row of them would be read on to the
 * row's end, only to find no `>`.
 */
const CLOSING_TAG = /<\/([^\s<>{]*)\s*>/y;

/**
 * The name of an attribute, with what Svelte adds to one, as in
 * `on:click|once`. HTML allows nearly every sign in a name. Nobody uses that, and
 * in a sentence after a `<` it would let signs pass that stand in no tag.
 */
const ATTRIBUTE = /[A-Za-z_$:@-][\w$.:@|-]*/y;

/**
 * What stands between an attribute and its value. Where it finds space but no
 * `=`, that space is passed over next.
 */
const EQUALS = /\s*=\s*/y;

/** A value without quotes. */
const BARE_VALUE = /[^\s"'=<>`{}]+/y;

/** The elements that HTML never closes. */
const NEVER_CLOSED = new Set(
  "area base br col embed hr img input link meta source track wbr".split(" "),
);

/**
 * How a brace of the page starts when it holds a tag of Svelte: `{#if`, `{:else`
 * or `{@const`. Where it finds only space, that is passed over next.
 */
const SVELTE_TAG = /\{\s*[#:@][A-Za-z]*/y;

/**
 * The same for a closing tag such as `{/if}`, up to its `}`. It is one only when
 * that follows, since a regular expression starts with a slash, too. Space after
 * the slash is a mistake, but it must not make the rest of the line one.
 */
const SVELTE_END = /\{\s*\/\s*[A-Za-z]+\s*/y;

/**
 * The same with a space after the word of a block. What follows is a mistake, as
 * in `{/if note}`, and isn't read as code: a regular expression could reach into
 * a tag further on, and hide the drawings before that.
 */
const MISTAKEN_END = /\/\s*(?:each|if|await)\s/;

/**
 * Matches a pattern at exactly one place.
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
 * Finds the texts and comments in the tags and braces of an answer, from front
 * to back.
 *
 * The reader shows it each tag and each `{` of the page that it comes to. It
 * reads that to its end, with everything inside, and notes what is to be passed
 * over. What is inside was then read already and is not read again. Once the
 * answer's `LookAhead` is used up it reads nothing more, and all that follows
 * counts as plain text.
 */
export class PageLexer {
  /** What to pass over, in order. */
  readonly hidden: Hidden[] = [];

  /** The comments among these: where each ends, by where it starts. */
  readonly commentEnds = new Map<number, number>();

  /** The same the other way around. */
  readonly commentStarts = new Map<number, number>();

  /** Where each `{` ends that was read, by its place. */
  private readonly closed = new Map<number, number>();

  /** Up to where the last tag or brace went that was read to its end. */
  private knownUntil = 0;

  /**
   * Starts at the beginning of an answer.
   *
   * @param text - The answer.
   * @param ahead - Counts what is read.
   * @param endOfDrawing - Finds where the drawing ends whose `<svg` is at a
   *   place; null when it never does, for which it may have read to the end.
   */
  constructor(
    private readonly text: string,
    private readonly ahead: LookAhead,
    private readonly endOfDrawing: (start: number) => number | null,
  ) {}

  /**
   * Reads a tag or a brace of the page.
   *
   * @param start - Where its `<` or `{` is, never before that of an earlier
   *   call.
   * @returns The place after a tag's `>`, or that of the `}` which closes a
   *   brace. Null for one that is only text, and for a tag in something that
   *   was read before.
   */
  read(start: number): number | null {
    if (start < this.knownUntil) return this.closed.get(start) ?? null;
    if (this.ahead.isUsedUp) return null;

    const reading = new Reading(this.text, start, this.endOfDrawing);
    const isRead = reading.run();
    this.ahead.charge(start, Math.max(reading.at, reading.reached));
    if (!isRead) return null;
    for (const part of reading.hidden) this.hidden.push(part);
    for (const { start: from, end } of reading.comments) {
      this.commentEnds.set(from, end);
      this.commentStarts.set(end, from);
    }
    for (const { start: from, end } of reading.braces)
      this.closed.set(from, end);
    this.knownUntil = reading.at;
    return this.closed.get(start) ?? reading.at;
  }
}

/**
 * One try to read a tag or a brace to its end.
 *
 * It takes one word or sign at a time and keeps what is open in a list, so that
 * no nesting can fill the call stack. Each step says whether what it found can
 * stand there; the first that can't ends the try.
 */
class Reading {
  /** What to pass over, in order; none inside another. */
  readonly hidden: Hidden[] = [];

  /** The comments among these. */
  readonly comments: Hidden[] = [];

  /** The braces that were closed: each with the place of its `}`. */
  readonly braces: Hidden[] = [];

  /**
   * The end of what was looked at past `at`. Only the search for the end of a
   * closing tag such as `{/if}` looks further than what it takes.
   */
  reached = 0;

  /** What is open, the innermost last. */
  private readonly open: Frame[] = [];

  /** How many template literals are open. */
  private templates = 0;

  /** What may come next, while code is read. */
  private expected: Expected = "start";

  /** Whether a line ended since the last word or sign of code. */
  private isNewLine = false;

  /** Whether the last word of code waits for the head of its statement. */
  private isBeforeHead = false;

  /** Whether the last word of code may have a name after it, as `async` may. */
  private isBeforeName = false;

  /** Whether the last word of code may have a `*` after it, as `yield` may. */
  private isBeforeStar = false;

  /**
   * Starts at a tag or a brace.
   *
   * @param text - The answer.
   * @param at - Where its `<` or `{` is. Then the place reached so far, which
   *   is also how far a failed try has read.
   * @param endOfDrawing - As for `PageLexer`.
   */
  constructor(
    private readonly text: string,
    public at: number,
    private readonly endOfDrawing: (start: number) => number | null,
  ) {}

  /**
   * Reads to the end.
   *
   * @returns Whether it is a tag or a brace with an end.
   */
  run(): boolean {
    const isOpen =
      this.text.charAt(this.at) === "{" ? this.openBrace() : this.openTag();
    if (!isOpen) return false;
    for (let frame = this.open.at(-1); frame; frame = this.open.at(-1))
      if (!this.step(frame)) return false;
    return true;
  }

  /**
   * Takes the next piece of whatever is open.
   *
   * @param frame - The innermost of what is open.
   * @returns Whether that could stand there.
   */
  private step(frame: Frame): boolean {
    switch (frame.type) {
      case "code":
        return this.readCode(frame);
      case "template":
        return this.readTemplate(frame);
      case "tag":
        return this.readTag(frame);
      case "children":
        return this.readChildren(frame);
    }
  }

  /**
   * Gives up because something never ends.
   *
   * @returns False, with the whole rest counted as read.
   */
  private failAtEnd(): false {
    this.at = this.text.length;
    return false;
  }

  /**
   * Notes something to pass over, and goes on after it. What is inside a
   * template literal is passed over with it.
   *
   * @param start - Where it starts.
   * @param end - The place after it.
   */
  private hide(start: number, end: number): void {
    if (this.templates === 0) this.hidden.push({ start, end });
    this.at = end;
  }

  /**
   * Passes over a comment of JavaScript, which starts here.
   *
   * One with a line break in it counts as one, as JavaScript has it: the next
   * statement can start after it without a `;`.
   *
   * @returns Whether it ends. One of a line always does.
   */
  private readComment(): boolean {
    const { text, at } = this;
    let end: number;
    if (text.startsWith("//", at)) {
      NEXT_LINE_BREAK.lastIndex = at;
      end = NEXT_LINE_BREAK.exec(text)?.index ?? text.length;
    } else {
      end = text.indexOf("*/", at + 2) + 2;
      if (end < 2) return this.failAtEnd();
      this.isNewLine ||= LINE_BREAK.test(text.slice(at, end));
    }
    if (this.templates === 0) this.comments.push({ start: at, end });
    this.hide(at, end);
    return true;
  }

  /**
   * Passes over space.
   *
   * @returns The space, or an empty text when none is here.
   */
  private skipSpace(): string {
    const space = matchAt(SPACE, this.text, this.at)?.[0] ?? "";
    this.at += space.length;
    return space;
  }

  /**
   * Opens a brace of the page: a child, an attribute, or the value of one.
   *
   * A tag of Svelte starts with a word of its own, and what follows that is read
   * like any other code. The text in an `{@html …}` is the exception: the page
   * shows that as markup, so a drawing in it is a drawing, and nothing may be
   * hidden.
   *
   * @returns Whether it can be read. The end of a block with more than its word
   *   can't.
   */
  private openBrace(): boolean {
    const start = this.at;
    const isOfPage = this.open.length === 0;
    const end = matchAt(SVELTE_END, this.text, start)?.[0] ?? "";
    const isEnd = end !== "" && this.text.charAt(start + end.length) === "}";
    this.reached = Math.max(this.reached, start + end.length);
    if (isOfPage && !isEnd && MISTAKEN_END.test(end)) return false;
    const tag = isEnd
      ? end
      : (matchAt(SVELTE_TAG, this.text, start)?.[0] ?? "{");
    this.at += tag.length;
    this.openCode(start, "}", false);
    return !tag.endsWith("@html");
  }

  /**
   * Starts to read code in brackets.
   *
   * @param start - Where its bracket is.
   * @param closer - The bracket that ends it.
   * @param isBody - Whether it can hold statements or an object's keys.
   * @param isHead - Whether it is the head of a statement.
   */
  private openCode(
    start: number,
    closer: ")" | "]" | "}",
    isBody: boolean,
    isHead = false,
  ): void {
    this.open.push({
      type: "code",
      start,
      closer,
      isBody,
      isHead,
      questions: 0,
    });
    this.expected = "start";
    this.isNewLine = false;
  }

  /**
   * Opens the tag here.
   *
   * @returns Whether it is one. A `<` before a number or a space is not.
   */
  private openTag(): boolean {
    const tag = matchAt(TAG, this.text, this.at);
    if (!tag) {
      this.at++;
      return false;
    }
    const [whole, name = ""] = tag;
    this.at += whole.length;
    const next = this.text.charAt(this.at);
    if (next !== "" && !AFTER_NAME.test(next)) return false;
    this.open.push({ type: "tag", name, isSeparated: false, hasValue: false });
    return true;
  }

  /**
   * Reads an element that starts here: a drawing as a whole, and of any other
   * its tag, or the `<>` that groups several.
   *
   * @returns Whether one starts here and, for a drawing, ends.
   */
  private openElement(): boolean {
    const { text, at } = this;
    if (matchAt(DRAWING, text, at)) {
      const end = this.endOfDrawing(at);
      if (end === null) return this.failAtEnd();
      this.at = end;
      this.endElement();
      return true;
    }
    if (!text.startsWith("<>", at)) return this.openTag();
    this.at += 2;
    this.open.push({ type: "children", name: "" });
    return true;
  }

  /** Goes on after an element. In code it is a value like any other. */
  private endElement(): void {
    if (this.open.at(-1)?.type === "code") this.expected = "sign";
  }

  /**
   * Reads the next word or sign of code.
   *
   * What may stand here depends on what came before. So two values side by side
   * are no code, except where a new statement can start: in a body, on a new
   * line or after a `)` or `}`.
   *
   * @param frame - The brackets around it.
   * @returns Whether it can stand here.
   */
  private readCode(frame: Frame & { type: "code" }): boolean {
    const { text } = this;
    const space = this.skipSpace();
    if (space) {
      this.isNewLine ||= LINE_BREAK.test(space);
      return true;
    }
    if (text.startsWith("//", this.at) || text.startsWith("/*", this.at))
      return this.readComment();

    const { at, expected, isBeforeHead, isBeforeName, isBeforeStar } = this;
    this.isBeforeHead = false;
    this.isBeforeName = false;
    this.isBeforeStar = false;
    const character = text.charAt(at);
    const isValue = expected === "start" || expected === "value";
    const isStatement =
      frame.isBody &&
      (expected === "after-parenthesis" ||
        expected === "after-body" ||
        (expected === "sign" && this.isNewLine));
    this.isNewLine = false;

    const word = matchAt(WORD, text, at)?.[0];
    if (word !== undefined) {
      this.at += word.length;
      const canStand = isValue || isStatement || isBeforeName;
      return this.readWord(word, canStand, frame, isBeforeHead);
    }
    switch (character) {
      case "":
        return false;
      case '"':
      case "'":
        // A text can also be the name of a getter, in an object.
        return (
          (isValue || isStatement || (isBeforeName && frame.isBody)) &&
          this.readText(character)
        );
      case "`":
        // After a value it is the text of a tag function, such as css`…`.
        if (expected === "name") return false;
        this.open.push({ type: "template", start: at });
        this.templates++;
        this.at++;
        return true;
      case "(":
      case "[":
        // After a name's dot it can only be that of `?.`.
        this.at++;
        if (character === "(") this.openCode(at, ")", false, isBeforeHead);
        else this.openCode(at, "]", false);
        return true;
      case "{":
        if (!isValue && !isStatement && expected !== "after-parenthesis")
          return false;
        this.at++;
        this.openCode(at, "}", true);
        return true;
      case ")":
      case "]":
      case "}":
        return character === frame.closer && this.closeCode(frame);
      case "<":
        // After a value it means "less than".
        if (isValue) return this.openElement();
        break;
      case "/":
        // After a `}` in a body the next statement starts. That an object is
        // divided there makes no sense, so nobody writes it.
        if (isValue || (frame.isBody && expected === "after-body"))
          return this.readPattern();
        break;
      case "*":
        // What follows is the same as after the word alone.
        if (!isBeforeStar) break;
        this.at++;
        return true;
      case "#":
        // The `#` of a private name, as in `this.#count`.
        if (expected !== "name") return false;
        this.at++;
        return true;
    }
    return this.readSign(frame, isValue, isStatement);
  }

  /**
   * Takes a word of code.
   *
   * @param word - The word.
   * @param isValue - Whether a value can stand here.
   * @param frame - The brackets around it.
   * @param isBeforeHead - Whether the word before it waits for the head of its
   *   statement. Only the `await` of `for await (…)` can stand between the two.
   * @returns Whether it can stand here.
   */
  private readWord(
    word: string,
    isValue: boolean,
    frame: Frame & { type: "code" },
    isBeforeHead: boolean,
  ): boolean {
    if (this.expected === "name") {
      // Any word can name a property, `of` and `default` too.
      this.expected = "sign";
      return true;
    }
    if (WORDS_BETWEEN_VALUES.has(word)) {
      this.expected = "start";
      return true;
    }
    if (!isValue) return false;
    this.isBeforeHead =
      frame.isBody &&
      (WORDS_BEFORE_HEAD.has(word) || (isBeforeHead && word === "await"));
    // All but `async` stand in an object or a body only.
    this.isBeforeName =
      WORDS_BEFORE_NAME.has(word) && (frame.isBody || word === "async");
    this.expected = WORDS_BEFORE_VALUE.has(word) ? "start" : "sign";
    this.isBeforeStar = WORDS_BEFORE_STAR.has(word);
    return true;
  }

  /**
   * Takes a sign of code that is no bracket.
   *
   * @param frame - The brackets around it.
   * @param isValue - Whether a value must or can stand here.
   * @param isStatement - Whether a new statement can start here.
   * @returns Whether it can stand here.
   */
  private readSign(
    frame: Frame & { type: "code" },
    isValue: boolean,
    isStatement: boolean,
  ): boolean {
    const { text, at, expected } = this;
    if (expected === "name") return false;
    if (isValue || isStatement) {
      // After a body it could as well stand between two values, which comes to
      // the same.
      const before = matchAt(SIGN_BEFORE, text, at);
      if (before) return this.take(before[0], "value");
    }
    if (isValue) {
      // The dot of `.5` stands before a value, and that of `a.b` after one.
      if (matchAt(DECIMAL_POINT, text, at)) return this.take(".", "name");
      // Only a list, a body and the head of a loop can have an empty place.
      if (expected === "value") return false;
    }

    const character = text.charAt(at);
    // A `;` ends a statement, or a part of `for (…; …; …)`.
    const canEndStatement = frame.isBody || frame.closer === ")";
    if (character === "," || (character === ";" && canEndStatement))
      return this.take(character, "start");
    if (character === ":") return this.readColon(frame);
    if (isValue) return false;

    const dot = matchAt(DOT, text, at);
    if (dot) return this.take(dot[0], "name");
    const after = matchAt(SIGN_AFTER, text, at);
    if (after) return this.take(after[0], "sign");
    const between = matchAt(SIGN_BETWEEN, text, at);
    if (between) return this.take(between[0], "value");
    if (character !== "?") return false;
    frame.questions++;
    return this.take(character, "value");
  }

  /**
   * Goes on after a sign that can stand where it does.
   *
   * @param sign - The sign.
   * @param expected - What may come next.
   * @returns True.
   */
  private take(sign: string, expected: Expected): true {
    this.at += sign.length;
    this.expected = expected;
    return true;
  }

  /**
   * Takes a `:`, which belongs to the last `?` if one is open. Otherwise it
   * stands after an object's key or a `case`, or before a type in the
   * parameters of TypeScript. A brace of the page has none of these: there it
   * is a sentence, or a rule of CSS.
   *
   * @param frame - The brackets around it.
   * @returns Whether it can stand here.
   */
  private readColon(frame: Frame & { type: "code" }): boolean {
    if (frame.questions > 0) {
      frame.questions--;
      return this.take(":", "value");
    }
    this.take(":", "start");
    return frame.isBody || frame.closer === ")";
  }

  /**
   * Closes the innermost brackets.
   *
   * @param frame - What they are.
   * @returns Whether they can close here: not after a sign that needs a value,
   *   and not before the `:` of a `?`.
   */
  private closeCode(frame: Frame & { type: "code" }): boolean {
    const { at, expected } = this;
    if (expected === "value" || expected === "name" || frame.questions > 0)
      return false;
    if (frame.closer === "}") this.braces.push({ start: frame.start, end: at });
    this.at++;
    this.open.pop();
    const around = this.open.at(-1);
    if (around?.type === "tag") around.isSeparated = true;
    this.expected = frame.isHead
      ? "start"
      : frame.closer === ")"
        ? "after-parenthesis"
        : frame.closer === "}"
          ? "after-body"
          : "sign";
    return true;
  }

  /**
   * Passes over a text in quotes. It ends in its line, unless a backslash stands
   * before the line's end.
   *
   * @param quote - Its quote, which is here.
   * @returns Whether it ends.
   */
  private readText(quote: '"' | "'"): boolean {
    const { text, at: start } = this;
    const pattern = IN_TEXT[quote];
    for (let at = start + 1; ;) {
      pattern.lastIndex = at;
      const stop = pattern.exec(text);
      if (!stop) return this.failAtEnd();
      const [found] = stop;
      if (found === quote) {
        this.hide(start, stop.index + 1);
        this.expected = "sign";
        return true;
      }
      if (found !== "\\") {
        this.at = stop.index;
        return false;
      }
      // The end of a line can be two characters.
      at = stop.index + (text.startsWith("\r\n", stop.index + 1) ? 3 : 2);
    }
  }

  /**
   * Passes over a regular expression with its flags. It ends in its line, and a
   * slash between `[` and `]` doesn't end it. With any other word right behind it,
   * as in `/if} … {/if}`, it is none.
   *
   * @returns Whether it ends and is one.
   */
  private readPattern(): boolean {
    const { text, at: start } = this;
    let isInBrackets = false;
    for (let at = start + 1; ;) {
      IN_PATTERN.lastIndex = at;
      const stop = IN_PATTERN.exec(text);
      if (!stop) return this.failAtEnd();
      const [found] = stop;
      at = stop.index + 1;
      if (found === "\\") at++;
      else if (found === "[") isInBrackets = true;
      else if (found === "]") isInBrackets = false;
      else if (found !== "/") {
        this.at = stop.index;
        return false;
      } else if (!isInBrackets) {
        const flags = matchAt(WORD, text, at)?.[0] ?? "";
        if (!FLAGS.test(flags)) return false;
        this.hide(start, at + flags.length);
        this.expected = "sign";
        return true;
      }
    }
  }

  /**
   * Reads on in the text of a template literal, up to its end or to the code in
   * its next `${…}`.
   *
   * It is passed over as a whole, with that code: whatever the code gives
   * becomes text.
   *
   * @param frame - The literal.
   * @returns Whether it goes on or ends.
   */
  private readTemplate(frame: Frame & { type: "template" }): boolean {
    IN_TEMPLATE.lastIndex = this.at;
    const stop = IN_TEMPLATE.exec(this.text);
    if (!stop) return this.failAtEnd();
    const [found] = stop;
    this.at = stop.index + found.length;
    if (found === "\\") this.at++;
    else if (found === "${") this.openCode(stop.index + 1, "}", false);
    else {
      this.open.pop();
      this.templates--;
      this.hide(frame.start, this.at);
      this.expected = "sign";
    }
    return true;
  }

  /**
   * Reads the next attribute of a tag, or its end.
   *
   * A value in quotes goes on to the same quote, over any number of lines. After
   * it only space, a brace or the end of the tag can follow. That tells a real
   * one from a quote somebody forgot to close: the next quote is then the one
   * before another value, and letters follow it.
   *
   * @param frame - The tag.
   * @returns Whether it can stand there.
   */
  private readTag(frame: Frame & { type: "tag" }): boolean {
    const { text } = this;
    if (this.skipSpace()) {
      frame.isSeparated = true;
      return true;
    }
    const { at } = this;
    const isClosingItself = text.startsWith("/>", at);
    if (isClosingItself || text.charAt(at) === ">") {
      this.at += isClosingItself ? 2 : 1;
      this.open.pop();
      const isPageTag = this.open.length === 0;
      if (isPageTag || isClosingItself || NEVER_CLOSED.has(frame.name))
        this.endElement();
      else this.open.push({ type: "children", name: frame.name });
      return true;
    }
    if (text.charAt(at) === "{") return this.openBrace();
    if (!frame.isSeparated) return false;
    if (
      text.startsWith("/*", at) ||
      (text.startsWith("//", at) && this.canHaveLineComment(frame))
    )
      return this.readComment();

    const attribute = matchAt(ATTRIBUTE, text, at);
    if (!attribute) return false;
    this.at += attribute[0].length;
    frame.isSeparated = false;
    const equals = matchAt(EQUALS, text, this.at);
    if (!equals) return true;
    this.at += equals[0].length;
    frame.hasValue = true;
    const quote = text.charAt(this.at);
    if (quote === "{") return true;
    if (quote !== '"' && quote !== "'") {
      const value = matchAt(BARE_VALUE, text, this.at);
      this.at += value?.[0].length ?? 0;
      return value !== null;
    }
    const end = text.indexOf(quote, this.at + 1) + 1;
    if (end === 0) return this.failAtEnd();
    this.hide(this.at, end);
    return true;
  }

  /**
   * Whether a `//` in a tag can start a comment: as the first thing in its line,
   * or after an attribute with a value. Elsewhere it is far more often a
   * division in a formula with a `<`, and the rest of its line is a sentence.
   *
   * @param frame - The tag.
   * @returns True when it can.
   */
  private canHaveLineComment(frame: Frame & { type: "tag" }): boolean {
    if (frame.hasValue) return true;
    let before = this.at;
    while (/[^\S\n\r]/.test(this.text.charAt(before - 1))) before--;
    return /[\n\r]/.test(this.text.charAt(before - 1));
  }

  /**
   * Reads on between a tag and its closing one, up to the next that matters.
   * Everything else there is text, apostrophes included.
   *
   * @param frame - The element.
   * @returns Whether the next piece can stand there. A closing tag with another
   *   name can't.
   */
  private readChildren(frame: Frame & { type: "children" }): boolean {
    const { text } = this;
    IN_CHILDREN.lastIndex = this.at;
    const next = IN_CHILDREN.exec(text);
    if (!next) return this.failAtEnd();
    const { index: at } = next;
    this.at = at;
    if (next[0] === "{") return this.openBrace();
    if (text.startsWith("<!--", at)) {
      const end = text.indexOf("-->", at + 4) + 3;
      if (end < 3) return this.failAtEnd();
      this.hide(at, end);
      return true;
    }
    const closing = matchAt(CLOSING_TAG, text, at);
    if (closing) {
      this.at += closing[0].length;
      this.open.pop();
      this.endElement();
      return closing[1] === frame.name;
    }
    if (/[A-Za-z>]/.test(text.charAt(at + 1))) return this.openElement();
    this.at++;
    return true;
  }
}
