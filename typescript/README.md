# genui-svg-render (TypeScript)

Turns a ChatGPT generative-UI drawing template, an `<svg>` written in JSX with Svelte-style blocks and expressions, into plain SVG. It works on strings only, with no runtime dependencies: it reads no files, makes no network calls, and never uses `eval` or `new Function`.

**Not published yet.** No version of this package is on npm.

## Use

```ts
import { genuiSvgToSvg } from "genui-svg-render";

const svg = genuiSvgToSvg('<svg viewBox="0 0 30 10">{#each [5, 15, 25] as x}<circle cx={x} cy="5" r="4"/>{/each}</svg>');
```

| Export                                    | What it does                                                                                |
| ----------------------------------------- | ------------------------------------------------------------------------------------------- |
| `genuiSvgToSvg(markup, options?)`         | Runs the template, then makes the result standalone SVG.                                    |
| `drawingsInAnswer(answer, options?)`      | Finds every drawing in an answer and converts each.                                         |
| `expandTemplate(markup, budget?, scope?)` | Runs the blocks and expressions only.                                                       |
| `toValidSvg(svg, options?)`               | Renames JSX attributes and completes the root of literal SVG.                               |
| `evalExpr(source, scope?, budget?)`       | Evaluates an expression. `scope` holds simple values, arrays and plain objects, no getters. |
| `ExprError`                               | Thrown for a drawing that is broken, unsupported or over the limits; its `code` says which. |
| `RefusalCode`                             | The codes, listed in the shared cases' README.                                              |
| `Budget`, `drawingBudget(maxSteps?)`      | The limit on the work one drawing may do, for `expandTemplate` and `evalExpr`.              |
| `SvgOptions`                              | The color (`ink`) and `font` for the root element.                                          |
| `DrawingOptions`                          | The same with `scope`, values the drawing can use by name, and `maxSteps`.                  |
| `AnswerDrawing`                           | One drawing of an answer: `start`, `end`, and `svg` or `error`.                             |

[What a drawing may hold](https://github.com/JJoeFowler/genui-svg-render/blob/main/docs/drawings.md) lists the parts of JavaScript and of the template that work, the ones that are refused, and the limits.

### All drawings of an answer

A drawing often uses names that ChatGPT defined earlier in the same answer. By itself such a drawing is refused with the code `unknown-name`. If you have the answer's whole text, give that to `drawingsInAnswer` instead:

```ts
import { drawingsInAnswer } from "genui-svg-render";

const answer = `Three bars:

{@body const heights = [4, 7, 5]}
<svg viewBox="0 0 30 10">{#each heights as h, i}<rect x={i * 10} y={10 - h} width="8" height={h}/>{/each}</svg>`;

for (const { start, end, svg, error } of drawingsInAnswer(answer)) {
    if (error) console.warn(`Kept as text: ${error.code}`);
    else console.log(`From ${start} to ${end}: ${svg}`);
}
```

It returns the drawings in order. `start` and `end` say where each stands in the text, so `answer.slice(start, end)` is its source. One that is refused has an `error` in place of its `svg`, and the others are still there. A drawing inside a loop gives one entry for each round, all with the same place. [Names from outside the drawing](https://github.com/JJoeFowler/genui-svg-render/blob/main/docs/drawings.md#names-from-outside-the-drawing) says what the function reads around a drawing.

If your program knows the values itself, pass them as `scope`: `genuiSvgToSvg(template, { scope: { heights: [4, 7, 5] } })`.

### Drawings that take long

We do our best to show what ChatGPT showed, and its drawings can be elaborate. So a drawing may take a lot of work before it is refused with the code `too-much-work`: 85,000,000 steps, five times what the heaviest real drawing we know needs. Most are done in a moment, and one made to be slow can take about 10 seconds, and a whole answer of them about 20 seconds.

You can change that with `maxSteps`:

```ts
genuiSvgToSvg(template, { maxSteps: 8_000_000 });
```

Lower it when the drawings come from strangers, or when a web page or a server must answer quickly: with 8,000,000 steps, the slowest drawing we know took about 1 second. Raise it when a drawing you want to see is refused and the message names this setting. For `drawingsInAnswer` it counts for each drawing, and all of them together may take twice as many. [How long a drawing may take](https://github.com/JJoeFowler/genui-svg-render/blob/main/docs/drawings.md#how-long-a-drawing-may-take) says more.

## Treat drawings as untrusted

This library is made for drawings that come from ChatGPT. It can't check that one did, and even a real one is written by a model, which may have copied something harmful from what it read.

- **The output is not sanitized, on purpose.** The library gives what ChatGPT wrote, so a `<script>`, an `onload` attribute or a link to another host in the drawing is still in the SVG. Show the result where none of that runs or loads, such as in an `<img>` element or drawn to a picture, or sanitize it first. Don't insert it into a page's HTML as it is.
- **The limit on work is high, and no hard limit on time or memory.** Set [`maxSteps`](#drawings-that-take-long) lower for drawings from strangers, and run them where they can be stopped, such as in a worker with a timeout.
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

For a behavior the library had when it was copied, a case's expected result is never written by hand. It comes from the source the library was copied from. Write the case without its result, then run this with a checkout of [ai-chat-exporter](https://github.com/nikolaylosev/ai-chat-exporter), which is only read:

```bash
node scripts/upstream-cases.js <path to the checkout> --write
```

Without `--write` it only checks, and lists every case that differs. It needs Node.js 22.18 or newer, and the pinned commit present in the checkout. It leaves out the files that hold what this library changed or added since it was copied, such as those named `fixes.jsonl`. [Where the expected results come from](https://github.com/JJoeFowler/genui-svg-render/blob/main/cases/README.md#where-the-expected-results-come-from) lists them.

## Where it comes from

The evaluator and renderer began as work contributed to [ai-chat-exporter](https://github.com/nikolaylosev/ai-chat-exporter) under the MIT License; the package carries that notice in `THIRD_PARTY_NOTICES`.
