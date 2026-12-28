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
 * Prepares to step over the raw sections of one text.
 *
 * A section that never closes is not one, so its text is read as ordinary
 * markup. That a closing mark is missing is remembered: looking for it again
 * from each of a hundred thousand `<!--` would take the square of the length.
 *
 * @param source - The markup.
 * @returns A function that takes the position of a `<` and gives the position
 *   after the section opening there, or that same position when none does.
 */
export function rawSections(source: string): (at: number) => number {
  const missing = new Set<string>();

  /** The position after the next `closer`, or null when there is none. */
  const after = (closer: string, from: number): number | null => {
    if (missing.has(closer)) return null;
    const found = source.indexOf(closer, from);
    if (found >= 0) return found + closer.length;
    missing.add(closer);
    return null;
  };

  return (at) => {
    for (const [opener, closer] of SECTIONS)
      if (source.startsWith(opener, at))
        return after(closer, at + opener.length) ?? at;
    if (!source.startsWith("<!DOCTYPE", at)) return at;

    const end = after(">", at);
    if (end === null) return at;

    // Declarations in brackets have a `>` of their own: the type ends after them.
    const bracket = source.slice(at, end).indexOf("[");
    if (bracket < 0) return end;
    const declared = after("]", at + bracket);
    return (declared === null ? null : after(">", declared)) ?? end;
  };
}
