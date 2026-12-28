/**
 * Runs before `npm pack` and `npm publish` (the `prepack` script): builds the
 * library from a clean `dist/`, and copies the repository's `LICENSE` into this
 * folder.
 *
 * The copy is needed because npm packs only files inside the package's own
 * folder, while the license lives at the repository's root. The copy is
 * ignored by Git. A missing file fails the packing, so the package can't be
 * published without its license.
 */
import { execSync } from "node:child_process";
import { copyFileSync, rmSync } from "node:fs";

// Removed first, so a file left from an earlier build can't be published.
rmSync(new URL("../dist", import.meta.url), { recursive: true, force: true });
execSync("npm run build", {
  cwd: new URL("..", import.meta.url),
  stdio: "inherit",
});
copyFileSync(
  new URL("../../LICENSE", import.meta.url),
  new URL("../LICENSE", import.meta.url),
);
