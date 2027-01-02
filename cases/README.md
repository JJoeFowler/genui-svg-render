# Shared cases

The behavior every implementation of this library must have, as plain data: an input, and the output or refusal it must give. The TypeScript and Python tests both run every case here, so together the cases are the library's conformance suite: a package in another language would have to pass them too.

## Contents

- [Files](#files)
- [Expression cases](#expression-cases)
- [Template cases](#template-cases)
- [Answer cases](#answer-cases)
- [Values JSON cannot hold](#values-json-cannot-hold)
- [Refusals](#refusals)
- [Limits a runner applies to every case](#limits-a-runner-applies-to-every-case)
- [Drawings ChatGPT made](#drawings-chatgpt-made)
- [SVG files from other projects](#svg-files-from-other-projects)
- [Where the expected results come from](#where-the-expected-results-come-from)

## Files

Each `*.jsonl` file holds one case per line, as a JSON object, with no blank lines. A case's markup or expected SVG can instead be in a `*.genui` or `*.svg` file beside it. Those two kinds of file are stored byte for byte.

A runner reads every file in this folder except this one and the `LICENSE-*` files under `suites/`. It must fail, and not skip, on an unknown field, a repeated name, a `*.jsonl` file with no cases, a `*.genui` or `*.svg` file no case names, and any other kind of file.

## Expression cases

| Field | Meaning |
| --- | --- |
| `name` | A name no other case has, in lowercase with hyphens |
| `guards` | One line saying what goes wrong if the case fails |
| `expr` | The expression's source |
| `scope` | Optional: the names the expression can see |
| `budget` | Optional: `steps` and `size` still allowed; 8,000,000 and 4,000,000 when left out |
| `value` | The value the expression must give |
| `refuses` | In place of `value`: the reason the expression must be refused |
| `budgetLeft` | Optional, beside either of them: how many `steps`, how much `size`, or both must be left of the budget afterwards |

`budgetLeft` is for what a result can't show: two packages that refuse the same input can still have used up different amounts, and in a whole answer the next drawing then has more left in one of them. It names only what the case is about. Less than 0 counts as 0, because how far a budget is overdrawn depends on how an implementation puts its charges together. Where two packages differ, the rules at the top of `typescript/src/genui/budget.ts` decide which number is right.

## Template cases

A template case has `name` and `guards` as above, and:

| Field | Meaning |
| --- | --- |
| `op` | What to do. `expand` runs the template's blocks and expressions; `valid` turns JSX names and the root element into standalone SVG; `drawing` does both; `answer` is for [answer cases](#answer-cases) |
| `markup` or `markupFile` | The input. A file's text is read without its leading and trailing whitespace |
| `options` | Optional, for `valid` and `drawing`: `ink` and `font`, and for `drawing` also `maxSteps`, the steps it may take |
| `scope` | Optional, for `expand` and `drawing`: the names the drawing can see |
| `budget`, `budgetLeft` | Optional, for `expand`, as for an [expression case](#expression-cases) |
| `svg` or `svgFile` | The exact output. A file holds the output and nothing else, with no final newline added |
| `refuses` | In place of the output: the reason the markup must be refused |
| `reviewed` | Optional, with `svgFile`: whether a person has looked at the drawing, or at every drawing of an answer |

## Answer cases

An answer case is a template case whose `op` is `answer`. Its `markup` is a whole answer, it can have `scope` and `options`, and in place of an output it has `drawings`: a list of what must be found, in order. Each entry has:

| Field | Meaning |
| --- | --- |
| `start`, `end` | The drawing's place in the answer, in UTF-16 code units: its first character, and the one after its last |
| `svg` or `svgFile` | The exact output, here or in a file as for a template case |
| `refuses` | In place of the output: the reason this drawing must be refused |

So a long answer can be a file of its own: `markupFile` names the `*.genui` file with the whole answer, the definitions and loops around a drawing included, and each entry of `drawings` names an `*.svg` file. The places count from the first character of the file's text that isn't whitespace.

## Values JSON cannot hold

An object with one key starting with `$` stands for a value:

| Written | Stands for |
| --- | --- |
| `{"$undefined": true}` | `undefined` |
| `{"$number": "NaN"}` | `NaN`; also `"Infinity"`, `"-Infinity"`, and `"-0"` |
| `{"$repeat": [["(", 3], ["1", 1]]}` | The text `(((1`: each piece repeated its number of times. It can stand wherever a string does, `expr`, `markup`, and `svg` included |
| `{"$fill": [0, 3]}` | The array `[0, 0, 0]` |

Numbers are compared as numbers, so `3` and `3.0` are equal, but `0` and `-0` are not, and `true` is not `1`. A lone surrogate is written as its JSON escape, such as `\ud83d`. Strings are counted in UTF-16 code units, as JavaScript counts them: an emoji outside the basic plane has a length of 2.

## Refusals

A refusal is named by its reason, never by its message.

| Code | The input was refused because |
| --- | --- |
| `too-much-work` | it spent the budget's steps or size |
| `too-large` | the markup or the answer passed its length cap |
| `too-deep` | brackets, calls, blocks, definitions, or JSON with a replacer are nested too deeply |
| `unknown-name` | it names something that is not in scope or among the allowed globals |
| `blocked` | it reaches for a property or function that is never allowed, or changes a value that is not its own |
| `unsupported-property` | it reads an inherited property that is not on the allowed list |
| `syntax` | the expression is not in the supported language |
| `bad-escape` | a `\u` or `\x` escape is malformed |
| `bad-type` | a value is the wrong kind for what is done with it |
| `bad-template` | a block is unclosed, misplaced, or malformed, or a drawing never ends |
| `native-error` | JavaScript itself would stop with an error there, such as for a change to a constant |

## Limits a runner applies to every case

- A refusal must come within 20 seconds in TypeScript and 30 in Python. On a desktop computer the slowest takes under two seconds in TypeScript, but the computers that run the checks on GitHub are slower. With the usual limit on steps a drawing may take longer than that, so a case that would use it all up sets a lower one.
- The cases must leave the language's built-in objects unchanged.

## Drawings ChatGPT made

`drawings/corpus.jsonl` holds 15 drawings ChatGPT made, beside a few that were written to do harm. `gallery/` holds 148 more requests, from a bridge rectifier to a comic, which ChatGPT answered with 285 pictures. They were drawn for this repository, and each `*.genui` file is what ChatGPT wrote, unchanged, with the definitions and loops its drawings use. A file that is a single drawing and needs nothing from outside it is a `drawing` case. The other 126 are `answer` cases.

They show that the library handles what ChatGPT really writes, and some of them are the most work of any real drawing we know. The heaviest is `celestial-engine`, with about 16,700,000 steps and a size of 4,500,000. The usual limit on steps is five times that. None of this is in the published packages.

## SVG files from other projects

`suites/resvg/` holds 119 SVG files from the tests of [resvg](https://github.com/linebender/resvg), unchanged, at commit `d08bae066591076d8a77abf5b834ad19b91ea9c2`. Each shows one feature of SVG, and its path is the one it has under `crates/resvg/tests/tests/` there. They are used under the MIT License. Its two notices are beside them, because resvg took many of the files from [resvg-test-suite](https://github.com/linebender/resvg-test-suite). None of this is in the published package.

Each file is used twice: as it is, and rewritten as a drawing with JSX names, expressions, and blocks, in `suites/resvg-drawings/`. Both must give the same result, in `suites/resvg-expected/`. Four files have CSS rules in braces, which a drawing cannot have outside CDATA, so they must be refused.

`typescript/scripts/suite-cases.js` writes these cases from the original files. A separate test, `tools/cases/tests/test_expected_svg.py`, reads every expected SVG with another XML parser and checks that it means the same as the original.

## Where the expected results come from

Files named `fixes.jsonl` hold what this library changed on purpose after it was copied. The old source gives another result for most of them, so theirs come from this library and are read by a person or an AI model before they are added.

`expressions/statements.jsonl`, `expressions/building.jsonl`, `templates/definitions.jsonl`, and `answers/answers.jsonl` hold abilities the old source doesn't have. The values in the first two were worked out by running each expression in Node.js. Their refusals, and the results in the other two, were decided for this library.

The results in `gallery/` come from this library too, because most of those answers define names outside the drawing. `reviewed` stays false for each of them until a person has looked at its pictures.

The cases in `suites/` are described above, and `drawings/typical.jsonl` holds drawings written for this library, of the kinds ChatGPT makes most: charts, tables, timelines, and networks. All other results are produced by running the source this library was copied from, the [ai-chat-exporter](https://github.com/nikolaylosev/ai-chat-exporter) evaluator and renderer of version 0.11.2, commit `3fd3e0cf055cf4c31b3b1ef7bec38fe9b31864a7`, never written by hand. `typescript/scripts/upstream-cases.js` checks them against that source or writes them; [the TypeScript README](../typescript/README.md#shared-cases) says how to run it.

A result produced by this library or the old source could be wrong in both. So `typescript/tests/node-reference.test.ts` has Node.js itself compute every expression that has a value, and run the template of every drawing and answer kept in a file, and compares the results. It leaves out the few cases that differ from JavaScript on purpose, such as one gallery drawing with a minus right before a power.

The results in `expressions/math.jsonl` have the last digit that Node.js gives, on every system. A browser may be built with another `sin` and `cos`, whose last digit can differ. Powers are worked out by the library's own code, the same in both packages, because JavaScript leaves their last digit to the computer it runs on. Node.js 26 agrees with every one of them, and Node.js 22 is one step off for a few, so the comparison allows a few steps for a power. A step is the distance to the next number a computer can hold. In the drawings kept in files it allows the same for any number that isn't whole, since a power can be a part of it: Node.js 22 needs 4 at most, and 16 are allowed. Whole numbers, signs, zeros, and any number in an `id`, a `class`, an `href`, or a `url(…)` must be the same.
