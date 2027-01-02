# The format of a case

[<kbd>← Previous: Add a case</kbd>](add-a-case.md) [<kbd>All pages</kbd>](../../cases/README.md#the-pages) [<kbd>Next: Values JSON can't hold →</kbd>](values.md)

Every case is a JSON object on a line of its own. It has a name, a few words about the mistake it would catch, an input, and what must come out:

```json
{"name":"doubles-a-width","guards":"a calculated width is off","op":"expand","markup":"<rect width={2 * 21}/>","svg":"<rect width=\"42\"/>"}
```

There are three kinds, and each has its own fields: for a single expression, for a piece of a drawing or a whole one, and for a whole answer.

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

---

[<kbd>← Previous: Add a case</kbd>](add-a-case.md) [<kbd>All pages</kbd>](../../cases/README.md#the-pages) [<kbd>Next: Values JSON can't hold →</kbd>](values.md)
