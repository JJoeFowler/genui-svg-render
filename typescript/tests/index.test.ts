/**
 * The package's public interface.
 */
import { describe, expect, it } from "vitest";
import * as publicInterface from "../src/index.js";

describe("index", () => {
  /**
   * What the package exports is a promise to its users: a name added by
   * accident would have to be kept, and one dropped would break them. The
   * modules export more than this for each other's use.
   */
  it("index with every module loaded exports only the public names", () => {
    // Arrange: the sorted list of run-time exports, written out by hand; types
    // leave nothing behind at run time.
    const publicNames = [
      "ExprError",
      "drawingBudget",
      "drawingsInAnswer",
      "evalExpr",
      "expandTemplate",
      "genuiSvgToSvg",
      "toValidSvg",
    ];

    // Act: list what a user of the package can import.
    const exportedNames = Object.keys(publicInterface).sort();

    // Assert: exactly those. A list with one more or one less fails, so
    // changing the interface has to be a decision and can't happen by accident.
    expect(exportedNames).toEqual(publicNames);
  });

  /**
   * Callers tell a refused drawing from a bug by this class. A shared case can
   * say that an input is refused, but not what this package throws to say so.
   */
  it("index with a refused expression throws an ExprError that is an Error", () => {
    // Arrange: window, a name that exists in every browser but that no drawing
    // may use, so it's the library that refuses it.
    const source = "window";

    // Act: evaluate it through the public interface and keep what is thrown,
    // because four things about it are checked.
    let thrown: unknown;
    try {
      publicInterface.evalExpr(source);
    } catch (error) {
      thrown = error;
    }

    // Assert: it's the class callers look for, it's an ordinary Error for code
    // that knows nothing about this package, its name reads well in a log, and
    // its code says why, so a program never has to read the message.
    expect(thrown).toBeInstanceOf(publicInterface.ExprError);
    expect(thrown).toBeInstanceOf(Error);
    // Nothing else shows its type; a value that is no error fails here all the
    // same.
    expect((thrown as Error).name).toBe("ExprError");
    // As above.
    expect((thrown as publicInterface.ExprError).code).toBe("unknown-name");
  });
});
