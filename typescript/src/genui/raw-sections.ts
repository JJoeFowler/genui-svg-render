/**
 * The parts of markup whose text is not markup: comments, CDATA, processing
 * instructions and the document type. A quote, a brace or an `&` in one of them
 * means nothing, so whoever reads markup must step over them whole.
 */

/** How the simple sections open and close. A document type has its own rule. */
const SECTIONS = [
  ["<!--", "-->"],
  ["<![CDATA[", "]]>"],
  ["<?", "?>"],
] as const;

/**
 * What a document type is read by: what can hide a mark, a declared name, and
 * the marks themselves.
 */
const DOCTYPE_PART = /<!--|<\?|<!ENTITY\s+([^\s%"']+)|["'[\]>]/g;

/** What hides everything in it from a document type, with how each ends. */
const HIDES = new Map([
  ["<!--", "-->"],
  ["<?", "?>"],
  ['"', '"'],
  ["'", "'"],
]);

/**
 * Finds where the next `closer` ends, from a position on, or null when there is
 * none.
 */
type Seek = (closer: string, from: number) => number | null;

/**
 * Makes a `Seek` for one reading of a text from start to end. That a closing
 * mark is missing is remembered: looking for it again from each of a hundred
 * thousand `<!--` would take the square of the length.
 *
 * @param source - The text. Its positions must be asked for in increasing
 *   order.
 * @returns The `Seek`.
 */
function seekIn(source: string): Seek {
  const missing = new Set<string>();
  return (closer, from) => {
    if (missing.has(closer)) return null;
    const found = source.indexOf(closer, from);
    if (found >= 0) return found + closer.length;
    missing.add(closer);
    return null;
  };
}

/**
 * Reads the document type at `at`. It ends at the first `>` outside the
 * brackets its declarations are in, and outside quotes, comments and
 * instructions, which can hold a bracket of their own.
 *
 * @param source - The markup.
 * @param at - Where the `<!DOCTYPE` is.
 * @returns The position after it, or null when it never ends, and the names it
 *   gives a meaning of its own with `<!ENTITY`.
 */
export function readDoctype(
  source: string,
  at: number,
): { end: number | null; entities: string[] } {
  const after = seekIn(source);
  const entities: string[] = [];
  let inBrackets = false;
  DOCTYPE_PART.lastIndex = at + "<!DOCTYPE".length;
  for (;;) {
    const part = DOCTYPE_PART.exec(source);
    if (!part) return { end: null, entities };
    const [mark, entity] = part;
    const next = DOCTYPE_PART.lastIndex;
    const closer = HIDES.get(mark);
    if (closer !== undefined)
      DOCTYPE_PART.lastIndex = after(closer, next) ?? next;
    else if (entity !== undefined) entities.push(entity);
    else if (mark === "[") inBrackets = true;
    else if (mark === "]") inBrackets = false;
    else if (!inBrackets) return { end: next, entities };
  }
}

/**
 * Prepares to step over the raw sections of one text.
 *
 * A section that never closes is not one, so its text is read as ordinary
 * markup.
 *
 * @param source - The markup.
 * @returns A function that takes the position of a `<` and gives the position
 *   after the section opening there, or that same position when none does.
 */
export function rawSections(source: string): (at: number) => number {
  const after = seekIn(source);
  let hasOpenDoctype = false;
  return (at) => {
    for (const [opener, closer] of SECTIONS)
      if (source.startsWith(opener, at))
        return after(closer, at + opener.length) ?? at;
    if (!source.startsWith("<!DOCTYPE", at)) return at;

    // One that never ends was read to the last character: once is enough. It is
    // then taken to end at its first `>`.
    const end = hasOpenDoctype ? null : readDoctype(source, at).end;
    hasOpenDoctype ||= end === null;
    return end ?? after(">", at) ?? at;
  };
}
