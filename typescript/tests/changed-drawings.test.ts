/**
 * The pictures of the gallery that we changed. They aren't shared cases, because
 * those hold what ChatGPT wrote, but the gallery says that this library made them.
 */
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { drawingsInAnswer } from "../src/index.js";

/** The folder with the changed templates, and the picture of each beside it. */
const FOLDER = join(import.meta.dirname, "../../docs/images/gallery-changed");

/**
 * How long one drawing may take, in milliseconds, the same as a shared case. The
 * celestial engine needs about a second on a desktop computer, but more than
 * the usual five on a slow one, such as GitHub's with Windows.
 */
const ONE_DRAWING_TIMEOUT = 30_000;

const templates = readdirSync(FOLDER).filter((name) => name.endsWith(".genui"));

describe("the changed drawings of the gallery", () => {
  /**
   * Someone who edits a template, or a change in the library, could otherwise
   * leave a picture on the front page that doesn't come from its template.
   */
  it.each(templates)(
    "%s gives the picture beside it",
    (name) => {
      // Arrange: read the template, and the picture that the gallery shows.
      const template = readFileSync(join(FOLDER, name), "utf8");
      const file = join(FOLDER, name.replace(/genui$/, "svg"));
      const picture = readFileSync(file, "utf8");

      // Act: convert it as a whole answer, since it can define names outside.
      const drawings = drawingsInAnswer(template);

      // Assert: it holds exactly one drawing, and that is the picture. Comparing
      // with a plain "===" keeps a difference from printing the whole file.
      expect(drawings).toHaveLength(1);
      expect(drawings[0]?.svg === picture).toBe(true);
    },
    ONE_DRAWING_TIMEOUT,
  );
});
