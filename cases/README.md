# Shared cases

The behavior every implementation of this library must have, as plain data: an input, and the output or refusal it must give. The TypeScript tests run every case here, and a Python package will run the same files.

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
| `budget` | Optional: `steps` and `size` still allowed; each is 2,000,000 when left out |
| `value` | The value the expression must give |
| `refuses` | In place of `value`: the reason the expression must be refused |

## Template cases

A template case has `name` and `guards` as above, and:

| Field | Meaning |
| --- | --- |
| `op` | `expand` runs the template's blocks and expressions; `valid` turns JSX names and the root element into standalone SVG; `drawing` does both |
| `markup` or `markupFile` | The input. A file's text is read without its leading and trailing whitespace |
| `options` | Optional, for `valid` and `drawing`: `ink` and `font` |
| `budget` | Optional, for `expand` |
| `svg` or `svgFile` | The exact output. A file holds the output and nothing else, with no final newline added |
| `refuses` | In place of the output: the reason the markup must be refused |
| `reviewed` | Optional, with `svgFile`: whether a person has looked at the drawing |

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
| `too-large` | the markup passed its length cap |
| `too-deep` | brackets, calls, or blocks are nested too deeply |
| `unknown-name` | it names something that is not in scope or among the allowed globals |
| `blocked` | it reaches for a property or function that is never allowed |
| `unsupported-property` | it reads an inherited property that is not on the allowed list |
| `syntax` | the expression is not in the supported language |
| `bad-escape` | a `\u` or `\x` escape is malformed |
| `bad-type` | a value is the wrong kind for what is done with it |
| `bad-template` | a block is unclosed, misplaced, or malformed |
| `native-error` | a built-in method the expression called raised an error |

## Limits a runner applies to every case

- A refusal must come within 3 seconds in TypeScript and 10 in Python, which is slower.
- The cases must leave the language's built-in objects unchanged.

## SVG files from other projects

`suites/resvg/` holds 119 SVG files from the tests of [resvg](https://github.com/linebender/resvg), unchanged, at commit `d08bae066591076d8a77abf5b834ad19b91ea9c2`. Each shows one feature of SVG, and its path is the one it has under `crates/resvg/tests/tests/` there. They are used under the MIT License. Its two notices are beside them, because resvg took many of the files from [resvg-test-suite](https://github.com/linebender/resvg-test-suite). None of this is in the published package.

Each file is used twice: as it is, and rewritten as a drawing with JSX names, expressions, and blocks, in `suites/resvg-drawings/`. Both must give the same result, in `suites/resvg-expected/`. Four files have CSS rules in braces, which a drawing cannot have outside CDATA, so they must be refused.

`typescript/scripts/suite-cases.js` writes these cases from the original files. A separate test, `tools/cases/tests/test_expected_svg.py`, reads every expected SVG with another XML parser and checks that it means the same as the original.

## Where the expected results come from

Files named `fixes.jsonl` hold what this library changed on purpose after it was copied. The old source gives another result for most of them, so theirs come from this library and are read by a person or an AI model before they are added.

The cases in `suites/` are described above, and `drawings/typical.jsonl` holds drawings written for this library, of the kinds ChatGPT makes most: charts, tables, timelines, and networks. All other results are produced by running the source this library was copied from, the [ai-chat-exporter](https://github.com/nikolaylosev/ai-chat-exporter) evaluator and renderer of version 0.11.2, commit `3fd3e0cf055cf4c31b3b1ef7bec38fe9b31864a7`, never written by hand. `typescript/scripts/upstream-cases.js` checks them against that source or writes them; [the TypeScript README](../typescript/README.md#shared-cases) says how to run it.

A result produced by this library or the old source could be wrong in both. So `typescript/tests/node-reference.test.ts` has Node.js itself compute every expression that has a value, and run every drawing's template, and compares the results.

The results in `expressions/math.jsonl` have the last digit that Node.js gives, on every system. A browser may be built with another `sin` and `cos`, whose last digit can differ. Powers that depend on the system's own C library are left out.
