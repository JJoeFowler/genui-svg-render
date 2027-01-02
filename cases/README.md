# The conformance suite

How do you make sure that two separate programs always draw the same picture? You give both the same exam.

This folder is that exam. It holds more than 1,400 test cases, called shared cases. Each one says: for this input, the library must give exactly this output, or refuse it for this reason. They are plain data and belong to no programming language, so TypeScript and Python take the very same ones, and a version in a third language could, too.

This is one of them. `expr` is a list of four calculations as JavaScript would write them, and `value` is what they must come to. `guards` says which mistake the case would catch:

```json
{"name":"groups-powers-before-products","guards":"operators group in another order than in JavaScript","expr":"[2 * 3 ** 2, 7 % 4 * 2, 8 - 3 - 2, 16 / 4 / 2]","value":[18,6,3,2]}
```

The cases for whole drawings are easier to look at than to read: the [picture gallery](../docs/gallery.md) shows the ones ChatGPT made, and [the library's own test pictures](../docs/gallery/library-tests.md) has the others.

**The cases are also the exact definition of what the library does.** Where a guide and a case disagree, the case is right.

## What's in the folders

| Folder | What its cases check |
| --- | --- |
| `expressions/` | Single formulas, such as `2 * 3 ** 2` |
| `templates/` | Small pieces of a drawing: one loop, one condition, one attribute |
| `answers/` | Whole answers: finding every drawing, and the names, loops and conditions around it |
| `drawings/` | Whole drawings: 15 that ChatGPT made, 12 of common kinds, and 11 harmful or broken ones |
| `gallery/` | 150 more of ChatGPT's answers, with the 287 pictures in them |
| `suites/` | SVG files from another project's tests, one feature each |

If you found a drawing that comes out wrong, or want to change what the library does, this is the place to start: write the case first, then make both packages pass it. [Add a case](../docs/test-cases/add-a-case.md) goes through it step by step.

## The pages

Each page has buttons that lead to the next and back.

| Page | What it's about |
| --- | --- |
| [Add a case](../docs/test-cases/add-a-case.md) | Step by step, for a drawing that comes out wrong |
| [The format of a case](../docs/test-cases/format.md) | Every field, for expressions, drawings and answers |
| [Values JSON can't hold](../docs/test-cases/values.md) | How a case writes `NaN`, `undefined`, or a very long text |
| [Files and runners](../docs/test-cases/files.md) | What a program that runs the cases has to do |
| [Where the drawings come from](../docs/test-cases/drawings.md) | ChatGPT's answers, and the SVG files of another project |
| [Where the expected results come from](../docs/test-cases/expected-results.md) | How we know that a result is right |
| [Error codes](../docs/drawings/error-codes.md) | The reasons a case can name for a refusal. This one belongs to the pages about drawings |

[<kbd>Start: Add a case →</kbd>](../docs/test-cases/add-a-case.md)
