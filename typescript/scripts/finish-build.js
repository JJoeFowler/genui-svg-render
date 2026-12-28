/**
 * Runs after the compiler. `genui/svg.ts` is an exact copy of
 * ai-chat-exporter's and imports "./expr" with no extension, which Node cannot
 * load, so this adds ".js" to that import in the built code and declarations.
 * It then loads the built package as Node would. It fails when there is no such
 * import, so it is removed, with `src/genui/tsconfig.json`, by the change that
 * first edits the file.
 */
import { readFileSync, writeFileSync } from "node:fs";

for (const name of ["svg.js", "svg.d.ts"]) {
  const file = new URL(`../dist/genui/${name}`, import.meta.url);
  const built = readFileSync(file, "utf8");
  const fixed = built.replace(/(from\s+)(['"])\.\/expr\2/g, "$1$2./expr.js$2");
  if (fixed === built) throw new Error(`No "./expr" import in ${name}`);
  writeFileSync(file, fixed);
}
await import(new URL("../dist/index.js", import.meta.url).href);
