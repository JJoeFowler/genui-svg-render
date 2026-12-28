/**
 * Runs before `npm pack` and `npm publish` (the `prepack` script): builds the
 * library from a clean `dist/`, and copies the repository's `LICENSE` and
 * `THIRD_PARTY_NOTICES` into this folder.
 *
 * The copies are needed because npm packs only files inside the package's own
 * folder, while both files live at the repository's root, where the Python
 * package will read them too. The copies are ignored by Git. A missing file
 * fails the packing, so the package can't be published without its notices.
 */
import { execSync } from "node:child_process";
import { copyFileSync, rmSync } from "node:fs";

// Removed first, so a file left from an earlier build can't be published.
rmSync(new URL("../dist", import.meta.url), { recursive: true, force: true });
execSync("npm run build", {
  cwd: new URL("..", import.meta.url),
  stdio: "inherit",
});
for (const fileName of ["LICENSE", "THIRD_PARTY_NOTICES"]) {
  copyFileSync(
    new URL(`../../${fileName}`, import.meta.url),
    new URL(`../${fileName}`, import.meta.url),
  );
}
