/**
 * The library starts from ai-chat-exporter's evaluator and renderer, byte for
 * byte. This checks the copies against the ids Git gave the files in
 * ai-chat-exporter 0.11.2, commit
 * `3fd3e0cf055cf4c31b3b1ef7bec38fe9b31864a7`. Remove an entry with the
 * change that first edits its file.
 */
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

/** The id Git gives a file: the SHA-1 of a short header and its bytes. */
const gitBlobId = (bytes: Buffer): string =>
  createHash("sha1")
    .update(`blob ${String(bytes.length)}\0`)
    .update(bytes)
    .digest("hex");

describe("copied source files", () => {
  /**
   * A formatter, an editor or a line-ending setting could change a byte without
   * changing any behavior, so no shared case would notice.
   */
  it.each([
    { name: "expr.ts", id: "83cbadf973802bbcece2450c29fb9a3b35144ee1" },
    { name: "svg.ts", id: "2e295892df5ccca01a570f24edfd78cef86fe48e" },
  ])("source file $name has the id it had in ai-chat-exporter", (file) => {
    // Arrange: the copy's bytes, as they are on disk. Reading it as text could hide
    // a changed line ending, which is one of the things looked for.
    const bytes = readFileSync(
      join(import.meta.dirname, "..", "src", "genui", file.name),
    );

    // Act: compute the id Git would give them, without needing Git or the other
    // project here.
    const id = gitBlobId(bytes);

    // Assert: the id recorded from that commit. Any changed byte gives another id.
    expect(id).toBe(file.id);
  });
});
