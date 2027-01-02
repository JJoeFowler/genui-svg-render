# What a drawing may hold

ChatGPT writes a drawing as a template: SVG markup with small pieces of JavaScript inside. The markup says what to draw, and the JavaScript saves ChatGPT from writing the same thing many times. A clock face, for example, needs one line for all twelve hour marks.

These pages are for two kinds of readers. Was a drawing refused, and you want to know why? Begin with [Error codes](drawings/error-codes.md). Do you want to know what the library can handle before you use it? Begin with [The template](drawings/template.md), and go on from there.

<p align="center"><img src="images/parts-of-a-drawing.svg" alt="Markup says what to draw, blocks repeat or choose a part, and expressions work out a value" width="730"></p>

All three are in this line, which draws three circles. `<circle …/>` is markup, `{#each …}` is a block, and `{x * 10}` is an expression:

```text
{#each [1, 2, 3] as x}<circle cx={x * 10} cy="10" r="4"/>{/each}
```

When an expression or a block holds something the library doesn't know, the drawing is refused, instead of giving you a picture that is quietly wrong. The caller gets an `ExprError` with a code, and can keep ChatGPT's code instead. [The list of codes](drawings/error-codes.md) says what each one means. Only tags aren't checked: one that SVG doesn't know is copied as it is.

## The pages

You don't have to read them all, or in this order. Each one has buttons that lead to the next and back.

| Page | What it's about |
| --- | --- |
| [The template](drawings/template.md) | Loops, conditions, and values in the markup |
| [Names from outside the drawing](drawings/names-from-outside.md) | What ChatGPT defines elsewhere in its answer, and how to hand it over |
| [Which drawings are found](drawings/which-drawings.md) | The drawings of an answer that are refused or left out |
| [Expressions](drawings/expressions.md) | The JavaScript that works |
| [Functions with statements](drawings/functions.md) | Small programs inside a drawing |
| [What is refused](drawings/what-is-refused.md) | The JavaScript that doesn't work |
| [Error codes](drawings/error-codes.md) | What each reason for a refusal means |
| [Limits](drawings/limits.md) | How large and how deep a drawing may be |
| [How long a drawing may take](drawings/how-long.md) | The times we measured, and the setting for the work |
| [The finished SVG](drawings/finished-svg.md) | What is changed on the way out |
| [Drawings from other sources](drawings/from-other-sources.md) | What to do when you don't know who wrote a drawing |

The test cases of the [conformance suite](../cases/README.md) are the exact definition. Where these pages and a case disagree, the case is right.

[<kbd>Start: The template →</kbd>](drawings/template.md)
