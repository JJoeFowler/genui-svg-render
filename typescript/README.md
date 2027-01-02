# genui-svg-render (TypeScript)

**Turns the drawings ChatGPT makes in its answers into ordinary SVG pictures, in TypeScript and JavaScript.**

<a href="https://raw.githubusercontent.com/JJoeFowler/genui-svg-render/main/cases/drawings/chat-07-analogue-clock-showing-10-10.svg"><img src="https://raw.githubusercontent.com/JJoeFowler/genui-svg-render/main/cases/drawings/chat-07-analogue-clock-showing-10-10.svg" alt="A clock showing ten past ten, drawn by ChatGPT, with its parts named" width="620"></a>

_A drawing ChatGPT made, as this package turns it into SVG. [See more, large](https://github.com/JJoeFowler/genui-svg-render/blob/main/docs/gallery.md)._

ChatGPT's drawings look like SVG, but they're small programs that no browser or image viewer can open. This package works out what one draws and gives you the finished picture as SVG text, which you can save as a file or show on a page. It has no runtime dependencies, reads no files, makes no network calls, and never uses `eval` or `new Function`.

This guide is about using it in TypeScript and JavaScript. Everything else has pages of its own:

- [What the library is for, and how it works](https://github.com/JJoeFowler/genui-svg-render/#readme)
- [What a drawing may hold](https://github.com/JJoeFowler/genui-svg-render/blob/main/docs/drawings.md), and what to do when one is refused
- [Picture gallery](https://github.com/JJoeFowler/genui-svg-render/blob/main/docs/gallery.md)
- [The Python package](https://github.com/JJoeFowler/genui-svg-render/tree/main/python), which gives the same results

**Not published yet.** No version of this package is on npm.

## Contents

- [Install](#install)
- [Use](#use)
    - [All drawings of an answer](#all-drawings-of-an-answer)
    - [One drawing](#one-drawing)
    - [Settings to know about](#settings-to-know-about)
- [What it exports](#what-it-exports)
- [Develop](#develop)
- [Shared cases](#shared-cases)
- [Where it comes from](#where-it-comes-from)

## Install

It needs Node.js 22 or newer. It uses nothing that only Node.js has, so a bundler can also put it into a web page or a browser extension. The install command will be here once the first version is published. Until then you can install it from a copy of the repository. Build it first:

```bash
npm ci && npm run build                          # in the repository's typescript/ folder
npm install <path to the repository>/typescript  # in your own project
```

## Use

### All drawings of an answer

If you have the answer's whole text, as ChatGPT wrote it, give that to `drawingsInAnswer`. ChatGPT often works out its numbers first and draws afterwards, so a drawing often uses names that stand elsewhere in the answer. This function finds them, together with every drawing:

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

It returns the drawings in order. `start` and `end` say where each stands in the text, so `answer.slice(start, end)` is its source. One that is refused has an `error` in place of its `svg`, and the others are still there. A drawing inside a loop gives one entry for each round, all with the same place. [Names from outside the drawing](https://github.com/JJoeFowler/genui-svg-render/blob/main/docs/drawings/names-from-outside.md) says what the function reads around a drawing.

### One drawing

If you have just the drawing, give its text to `genuiSvgToSvg`. Pass only the part from `<svg` to `</svg>`, because anything around it is copied into the result. A drawing that uses a name from elsewhere in the answer is refused with the code `unknown-name`. A drawing it can't convert throws an `ExprError`, so catch that and keep the original text:

```ts
import { ExprError, genuiSvgToSvg } from "genui-svg-render";

const template = '<svg viewBox="0 0 30 10">{#each [5, 15, 25] as x}<circle cx={x} cy="5" r="4"/>{/each}</svg>';

try {
    const svg = genuiSvgToSvg(template); // three circles, side by side
} catch (error) {
    if (!(error instanceof ExprError)) throw error;
    // Show the template as it is; error.code says why it was refused.
}
```

If your program knows the values itself, pass them as `scope`: `genuiSvgToSvg(template, { scope: { heights: [4, 7, 5] } })`.

### Settings to know about

**The work a drawing may take.** Most drawings are done in a moment. One made to be slow can take about 10 seconds. With a lower limit it's done after about 1 second, or refused with the code `too-much-work`:

```ts
genuiSvgToSvg(template, { maxSteps: 8_000_000 });
```

[How long a drawing may take](https://github.com/JJoeFowler/genui-svg-render/blob/main/docs/drawings/how-long.md) says when to lower or raise it.

**Drawings from people you don't know.** The output is not sanitized, on purpose: a script or a link in the drawing is still in the SVG. Show it in an `<img>` element, where scripts never run. [Drawings from other sources](https://github.com/JJoeFowler/genui-svg-render/blob/main/docs/drawings/from-other-sources.md) has the whole list of what to do.

## What it exports

Most programs need only `drawingsInAnswer`, or `genuiSvgToSvg` for a single drawing. The others are the steps of that, for when you want just one of them, and the types that go with them.

| Export                                    | What it does                                                                                                           |
| ----------------------------------------- | ---------------------------------------------------------------------------------------------------------------------- |
| `drawingsInAnswer(answer, options?)`      | Finds every drawing in an answer and converts each.                                                                    |
| `genuiSvgToSvg(markup, options?)`         | Runs the template, then makes the result standalone SVG.                                                               |
| `expandTemplate(markup, budget?, scope?)` | Runs the blocks and expressions only.                                                                                  |
| `toValidSvg(svg, options?)`               | Writes names the way SVG does, and adds what a separate SVG file needs.                                                |
| `evalExpr(source, scope?, budget?)`       | Evaluates an expression. `scope` holds simple values, arrays and plain objects, no getters.                            |
| `ExprError`                               | Thrown for a drawing that is broken, unsupported or over the limits; its `code` says which.                            |
| `RefusalCode`                             | The [codes](https://github.com/JJoeFowler/genui-svg-render/blob/main/docs/drawings/error-codes.md) a refusal can have. |
| `Budget`, `drawingBudget(maxSteps?)`      | The limit on the work one drawing may do, for `expandTemplate` and `evalExpr`.                                         |
| `SvgOptions`                              | The color (`ink`) and `font` for the root element.                                                                     |
| `DrawingOptions`                          | The same with `scope`, values the drawing can use by name, and `maxSteps`.                                             |
| `AnswerDrawing`                           | One drawing of an answer: `start`, `end`, and `svg` or `error`.                                                        |

[What a drawing may hold](https://github.com/JJoeFowler/genui-svg-render/blob/main/docs/drawings.md) lists the parts of JavaScript and of the template that work, the ones that are refused, and the limits.

## Develop

Node.js 22.12 or newer is needed for the development tools. In this folder:

```bash
npm ci
npm run check
```

`npm run build` writes the library to `dist/`.

## Shared cases

Most tests are not written in TypeScript. They are the shared cases of the conformance suite in [`cases/`](https://github.com/JJoeFowler/genui-svg-render/blob/main/cases/README.md), plain data that both packages must pass, and `npm test` runs them all. Add a case there for any behavior that can be written as an input and what it must give; keep a TypeScript test only for what cannot, such as which names the package exports.

[Add a case](https://github.com/JJoeFowler/genui-svg-render/blob/main/docs/test-cases/add-a-case.md) explains how, step by step. The results of cases for behavior that the library had when it was copied come from the source it was copied from. For one of those, write the case without its result, then run this with a checkout of [ai-chat-exporter](https://github.com/nikolaylosev/ai-chat-exporter), which is only read:

```bash
node scripts/upstream-cases.js <path to the checkout> --write
```

Without `--write` it only checks, and lists every case that differs. It needs Node.js 22.18 or newer, and a checkout that has the commit this library was copied from. It leaves out the files that hold what this library changed or added since it was copied, such as those named `fixes.jsonl`. [Where the expected results come from](https://github.com/JJoeFowler/genui-svg-render/blob/main/docs/test-cases/expected-results.md) lists them.

## Where it comes from

The evaluator and renderer began as work contributed to [ai-chat-exporter](https://github.com/nikolaylosev/ai-chat-exporter) under the MIT License; the package carries that notice in `THIRD_PARTY_NOTICES`.
