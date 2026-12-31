# genui-svg-render (TypeScript)

Turns a ChatGPT generative-UI drawing template, an `<svg>` written in JSX with Svelte-style blocks and expressions, into plain SVG. It works on strings only, with no runtime dependencies: it reads no files, makes no network calls, and never uses `eval` or `new Function`.

**Not published yet.** No version of this package is on npm.

## Use

```ts
import { genuiSvgToSvg } from "genui-svg-render";

const svg = genuiSvgToSvg('<svg viewBox="0 0 30 10">{#each [5, 15, 25] as x}<circle cx={x} cy="5" r="4"/>{/each}</svg>');
```

| Export                              | What it does                                                                                |
| ----------------------------------- | ------------------------------------------------------------------------------------------- |
| `genuiSvgToSvg(markup, options?)`   | Runs the template, then makes the result standalone SVG.                                    |
| `expandTemplate(markup, budget?)`   | Runs the blocks and expressions only.                                                       |
| `toValidSvg(svg, options?)`         | Renames JSX attributes and completes the root of literal SVG.                               |
| `evalExpr(source, scope?, budget?)` | Evaluates an expression. `scope` holds simple values, arrays and plain objects, no getters. |
| `ExprError`                         | Thrown for a drawing that is broken, unsupported or over the limits; its `code` says which. |
| `RefusalCode`                       | The codes, listed in the shared cases' README.                                              |
| `Budget`, `drawingBudget()`         | The limit on the work one drawing may do.                                                   |
| `SvgOptions`                        | The color (`ink`) and `font` for the root element.                                          |

[What a drawing may hold](https://github.com/JJoeFowler/genui-svg-render/blob/main/docs/drawings.md) lists the parts of JavaScript and of the template that work, the ones that are refused, and the limits.

## Treat drawings as untrusted

This library is made for drawings that come from ChatGPT. It can't check that one did, and even a real one is written by a model, which may have copied something harmful from what it read.

- **The output is not sanitized, on purpose.** The library gives what ChatGPT wrote, so a `<script>`, an `onload` attribute or a link to another host in the drawing is still in the SVG. Show the result where none of that runs or loads, such as in an `<img>` element or drawn to a picture, or sanitize it first. Don't insert it into a page's HTML as it is.
- **The budget is not a hard limit on time or memory.** It refuses runaway templates it can count, not every one. Run untrusted drawings where they can be stopped, such as in a worker with a timeout.
- **A small SVG can stand for billions of shapes.** Nested `<use>` copies, patterns, masks, clips, and markers multiply when they are drawn, and the library does not count them. Count them, or draw with a timeout, before giving the result to a browser.
- **Catch every error,** and keep the drawing as its source when conversion fails.
- **Set `ink` and `font` yourself.** They are escaped, so they can't break out of their attribute, but a `url(…)` in one can still load something from another host.

## Develop

Node.js 22.12 or newer is needed for the development tools. In this folder:

```bash
npm ci
npm run check
```

`npm run build` writes the library to `dist/`.

## Shared cases

Most tests are not written in TypeScript. They are the shared cases in [`cases/`](https://github.com/JJoeFowler/genui-svg-render/blob/main/cases/README.md), plain data that both packages must pass, and `npm test` runs them all. Add a case there for any behavior that can be written as an input and what it must give; keep a TypeScript test only for what cannot, such as which names the package exports.

A case's expected result is never written by hand. It comes from the source the library was copied from. Write the case without its result, then run this with a checkout of [ai-chat-exporter](https://github.com/nikolaylosev/ai-chat-exporter), which is only read:

```bash
node scripts/upstream-cases.js <path to the checkout> --write
```

Without `--write` it only checks, and lists every case that differs. It needs Node.js 22.18 or newer, and the pinned commit present in the checkout. It leaves out the cases in files named `fixes.jsonl`, which hold what this library changed on purpose since it was copied.

## Where it comes from

The evaluator and renderer began as work contributed to [ai-chat-exporter](https://github.com/nikolaylosev/ai-chat-exporter) under the MIT License; the package carries that notice in `THIRD_PARTY_NOTICES`.
