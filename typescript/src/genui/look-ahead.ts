/**
 * The one count of what the reader of an answer looks at ahead of its place.
 *
 * An answer is read from front to back, and that alone grows with its length
 * only. But to know what stands at a place, the reader has to look ahead: for
 * the `}` of a tag, for the `</svg>` of a drawing, for the end of a comment.
 * Often it then goes on right after the place where it stood, and reads the same
 * characters again. An answer can be made so that this happens at each of a
 * million places, and no budget counts it.
 *
 * So everything that looks ahead goes through the `LookAhead` of the answer. It
 * charges each character, whether the look was in vain or not, and a reader
 * doesn't have to prove that it never comes back to one. The exception is
 * markdown-code.ts, which finds code: it reads each line forward, once or twice,
 * and keeps what it found out. The search for the next piece of the answer is
 * charged as well, though it seems to go forward only. Once `MAX_LOOKED_AHEAD`
 * is reached, the answer is given up at that place, as answer.ts describes.
 */

/**
 * How many characters of an answer may be looked at ahead, added up over all
 * looks. An ordinary answer needs each of its characters about twice. One made to
 * be slow needs them thousands of times, and a very long one that names `<svg>`
 * outside code far more than a hundred times can reach the limit as well.
 *
 * It is checked before each piece of the answer. A piece looks at no character
 * more than a few times, so the count ends at most that much above.
 */
const MAX_LOOKED_AHEAD = 16_000_000;

/** Looks ahead in an answer, and counts how far. */
export class LookAhead {
  /** How many characters were looked at. */
  private looked = 0;

  /** From where on a mark is known not to come any more, by the mark. */
  private readonly missing = new Map<string, number>();

  /**
   * Starts with nothing looked at.
   *
   * @param text - The answer.
   */
  constructor(private readonly text: string) {}

  /**
   * Whether so much was looked at that nothing more may be.
   *
   * @returns True from then on.
   */
  get isUsedUp(): boolean {
    return this.looked >= MAX_LOOKED_AHEAD;
  }

  /**
   * Counts a part of the answer as looked at.
   *
   * @param from - Where it starts.
   * @param to - Where it ends.
   */
  charge(from: number, to: number): void {
    this.looked += to - from;
  }

  /**
   * Takes a part of the answer out, to be read.
   *
   * @param from - Where it starts.
   * @param to - Where it ends.
   * @returns The part.
   */
  slice(from: number, to: number): string {
    this.charge(from, to);
    return this.text.slice(from, to);
  }

  /**
   * Finds the next place of a mark such as `-->`. That there is none is
   * remembered, so that no later place asks the rest of the answer again.
   *
   * @param mark - The mark.
   * @param from - Where to start.
   * @returns The place after it, or null when it doesn't come.
   */
  after(mark: string, from: number): number | null {
    if (from >= (this.missing.get(mark) ?? Infinity)) return null;
    const found = this.text.indexOf(mark, from);
    if (found < 0) this.missing.set(mark, from);
    const end = found < 0 ? this.text.length : found + mark.length;
    this.charge(from, end);
    return found < 0 ? null : end;
  }

  /**
   * Finds the first match of a pattern.
   *
   * @param pattern - A pattern with the `g` flag.
   * @param from - Where to start.
   * @returns The match, or null.
   */
  search(pattern: RegExp, from: number): RegExpExecArray | null {
    pattern.lastIndex = from;
    const found = pattern.exec(this.text);
    this.charge(from, found ? pattern.lastIndex : this.text.length);
    return found;
  }

  /**
   * Lets a reader find the end of something. One that throws may have read the
   * whole rest of the answer, so that is what it costs.
   *
   * @param from - Where it starts.
   * @param find - Finds the end, and reads nothing behind it.
   * @returns What `find` returned.
   */
  endFrom(from: number, find: () => number): number {
    let end = this.text.length;
    try {
      end = find();
      return end;
    } finally {
      this.charge(from, end);
    }
  }
}
