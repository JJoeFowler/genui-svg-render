# Where the expected results come from

[<kbd>← Previous: Where the drawings come from</kbd>](drawings.md) [<kbd>All pages</kbd>](../../cases/README.md#the-pages)

Every case says what must come out. This page says how we know that it's right, file by file. The file names are those in [cases/](../../cases/README.md).

## Who decided them

This library began as a copy of code from another project, [ai-chat-exporter](https://github.com/nikolaylosev/ai-chat-exporter). Running that old code gave most of the results, and where nothing else is said here, a result comes from there. These are the exceptions.

Files named `fixes.jsonl` hold what this library changed on purpose since then. The old code gives another result for most of them. A short one is worked out from what JavaScript or SVG says. A long one is this library's own output, read by a person or an AI model before it is added.

`expressions/statements.jsonl`, `expressions/building.jsonl`, `templates/definitions.jsonl`, and `answers/answers.jsonl` hold abilities the old source doesn't have. The values in the first two were worked out by running each expression in Node.js. Their refusals, and the results in the other two, were decided for this library.

The results in `gallery/` come from this library too, because most of those answers define names outside the drawing. `reviewed` stays false for each of them until a person has looked at its pictures.

The cases in `suites/` are described in [Where the drawings come from](drawings.md#svg-files-from-other-projects), and `drawings/typical.jsonl` holds drawings written for this library, of common kinds: charts, tables, timelines, and networks. All other results come from the old code: the evaluator and renderer of ai-chat-exporter, version 0.11.2, commit `3fd3e0cf055cf4c31b3b1ef7bec38fe9b31864a7`. `typescript/scripts/upstream-cases.js` checks them against that source or writes them; [the TypeScript README](../../typescript/README.md#shared-cases) says how to run it.

## Checked against real JavaScript

This library and the old source could share the same mistake. So `typescript/tests/node-reference.test.ts` has Node.js itself compute every expression that has a value, and run the template of every drawing and answer kept in a file, and compares the results. It leaves out the few cases that differ from JavaScript on purpose, such as one gallery drawing with a minus right before a power.

<details>
<summary><b>The last digit of a number</b></summary>

The results in `expressions/math.jsonl` have the last digit that Node.js gives, on every system. A browser may be built with another `sin` and `cos`, whose last digit can differ. Powers are worked out by the library's own code, the same in both packages, because JavaScript leaves their last digit to the computer it runs on. Node.js 26 agrees with every one of them, and Node.js 22 is one step off for a few, so the comparison allows a few steps for a power. A step is the distance to the next number a computer can hold. In the drawings kept in files it allows the same for any number that isn't whole, since a power can be a part of it: Node.js 22 needs 4 at most, and 16 are allowed. Whole numbers, signs, zeros, and any number in an `id`, a `class`, an `href`, or a `url(…)` must be the same.

</details>

---

[<kbd>← Previous: Where the drawings come from</kbd>](drawings.md) [<kbd>All pages</kbd>](../../cases/README.md#the-pages)
