/**
 * The package's public interface.
 */
import { describe, expect, it } from "vitest";
import * as publicInterface from "../src/index.js";

describe("index", () => {
  /**
   * What the package exports is a promise to its users: a name added by accident
   * would have to be kept, and one dropped would break them. The modules export
   * more than this for each other's use.
   */
  it("index with every module loaded exports only the public names", () => {
    // Arrange: the sorted list of run-time exports, written out by hand; types
    // leave nothing behind at run time.
    const publicNames: string[] = [];

    // Act: list what a user of the package can import.
    const exportedNames = Object.keys(publicInterface).sort();

    // Assert: exactly those. A list with one more or one less fails, so
    // changing the interface has to be a decision and can't happen by accident.
    expect(exportedNames).toEqual(publicNames);
  });
});
