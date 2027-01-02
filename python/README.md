# genui-svg-render (Python)

Turns a ChatGPT generative-UI drawing template, an `<svg>` written in JSX with Svelte-style blocks and expressions, into plain SVG. It works on text only, with no dependencies: it reads no files, makes no network calls, and never turns a drawing into Python code. It is the Python counterpart of the [TypeScript package](https://github.com/JJoeFowler/genui-svg-render/tree/main/typescript), and both must give the same result for the same drawing.

**Not published yet.** No version of this package is on PyPI.

## Use

```python
from genui_svg_render import genui_svg_to_svg

svg = genui_svg_to_svg(
    '<svg viewBox="0 0 30 10">{#each [5, 15, 25] as x}<circle cx={x} cy="5" r="4"/>{/each}</svg>'
)
```

| Name | What it does |
| --- | --- |
| `genui_svg_to_svg(markup, options=None, *, scope=None, max_steps=85_000_000)` | Runs the template, then makes the result standalone SVG. `scope` holds values the drawing can use by name. |
| `drawings_in_answer(answer, options=None, *, scope=None, max_steps=85_000_000)` | Finds every drawing in an answer and converts each. |
| `AnswerDrawing` | One drawing of an answer: `start`, `end`, and `svg` or `error`; the other of the two is None. |
| `expand_template(markup, budget=None, *, scope=None)` | Runs the blocks and expressions only. |
| `to_valid_svg(svg, options=None)` | Renames JSX attributes and completes the root of literal SVG. |
| `eval_expr(source, scope=None, budget=None)` | Evaluates one expression. |
| `ExprError` | Raised for a drawing that is broken, unsupported or over the limits. Its `code`, a `RefusalCode`, says which. |
| `RefusalCode` | The codes, listed in the shared cases' README. |
| `Budget`, `drawing_budget(max_steps=85_000_000)` | The limit on the work one drawing may do, for `expand_template` and `eval_expr`. |
| `SvgOptions` | The color (`ink`) and `font` for the root element. |
| `UNDEFINED` | JavaScript's `undefined`, as a value of its own; `null` is `None`. |

[What a drawing may hold](https://github.com/JJoeFowler/genui-svg-render/blob/main/docs/drawings.md) lists the parts of JavaScript and of the template that work, the ones that are refused, and the limits.

### All drawings of an answer

A drawing often uses names that ChatGPT defined earlier in the same answer. By itself such a drawing is refused with the code `unknown-name`. If you have the answer's whole text, give that to `drawings_in_answer` instead:

```python
from genui_svg_render import drawings_in_answer

answer = """Three bars:

{@body const heights = [4, 7, 5]}
<svg viewBox="0 0 30 10">{#each heights as h, i}<rect x={i * 10} y={10 - h} width="8" height={h}/>{/each}</svg>"""

for drawing in drawings_in_answer(answer):
    if drawing.error is not None:
        print(f"Kept as text: {drawing.error.code}")
    else:
        print(f"From {drawing.start} to {drawing.end}: {drawing.svg}")
```

It returns the drawings in order. `start` and `end` say where each stands in the text, so `answer[drawing.start:drawing.end]` is its source. One that is refused has an `error` in place of its `svg`, and the others are still there. A drawing inside a loop gives one entry for each round, all with the same place. [Names from outside the drawing](https://github.com/JJoeFowler/genui-svg-render/blob/main/docs/drawings.md#names-from-outside-the-drawing) says what the function reads around a drawing.

If your program knows the values itself, pass them as `scope`: `genui_svg_to_svg(template, scope={"heights": [4, 7, 5]})`.

### Drawings that take long

We do our best to show what ChatGPT showed, and its drawings can be elaborate. So a drawing may take a lot of work before it is refused with the code `too-much-work`: 85,000,000 steps, five times what the heaviest real drawing we know needs. Most are done in a moment, and one made to be slow can take almost 2 minutes, and a whole answer of them about 4 and a half.

You can change that with `max_steps`:

```python
genui_svg_to_svg(template, max_steps=8_000_000)
```

Lower it when the drawings come from strangers, or when a web page or a server must answer quickly: with 8,000,000 steps, the slowest drawing we know took about 25 seconds. Raise it when a drawing you want to see is refused and the message names this setting. For `drawings_in_answer` it counts for each drawing, and all of them together may take twice as many. [How long a drawing may take](https://github.com/JJoeFowler/genui-svg-render/blob/main/docs/drawings.md#how-long-a-drawing-may-take) says more.

## Treat drawings as untrusted

This library is made for drawings that come from ChatGPT. It can't check that one did, and even a real one is written by a model, which may have copied something harmful from what it read.

- **The output is not sanitized, on purpose.** The library gives what ChatGPT wrote, so a `<script>`, an `onload` attribute or a link to another host in the drawing is still in the SVG. Show the result where none of that runs or loads, such as in an `<img>` element or drawn to a picture, or sanitize it first. Don't insert it into a page's HTML as it is.
- **The limit on work is high, and no hard limit on time or memory.** Set [`max_steps`](#drawings-that-take-long) lower for drawings from strangers, and run them where they can be stopped, such as in a process of their own with a timeout.
- **A small SVG can stand for billions of shapes.** Nested `<use>` copies, patterns, masks, clips, and markers multiply when they are drawn, and the library does not count them. Count them, or draw with a timeout, before giving the result to a browser.
- **Catch `ExprError`,** and keep the drawing as its source when conversion fails.
- **Set `ink` and `font` yourself.** They are escaped, so they can't break out of their attribute, but a `url(…)` in one can still load something from another host.

## Where it can differ from the TypeScript package

Both give the same output for the same drawing, with these exceptions:

- `sin`, `cos`, `tan`, `exp`, `log` and the other functions of `Math` have the digits Node.js gives. A browser may round the last one differently. Powers are the same everywhere, because both packages work them out themselves.
- A place in an answer is counted in Python's characters, and in TypeScript in JavaScript's, which counts an emoji as two.
- An expression with about ten thousand operators in a row or more, a call with more than a hundred thousand arguments, `JSON.stringify` of more than about a thousand lists inside each other, or dozens of calls inside each other that each hold dozens of nested blocks, can fill JavaScript's call stack. TypeScript then refuses it with the code `native-error`, and Python evaluates it.
- `toUpperCase()` and `toLowerCase()` know the letters of the Unicode version that Python has, and in TypeScript those of the JavaScript engine. For a letter that is newer than one of them, the two can differ.
- Python is about ten to twenty times slower, and one expression of nearly 2,000,000 characters can use almost 1 GB of memory while it is read.

## Develop

Python 3.12 or newer and [uv](https://docs.astral.sh/uv/) are needed. In this folder:

```bash
uv sync --locked
uv run --locked ruff format --check .
uv run --locked ruff check .
uv run --locked mypy --strict .
uv run --locked pytest
```

`LICENSE` and `THIRD_PARTY_NOTICES` here are copies of the files in the repository's root, because a Python package can only include files from its own folder. A test fails when a copy differs.

## Compare with the TypeScript package

The tests run the [shared cases](https://github.com/JJoeFowler/genui-svg-render/blob/main/cases/README.md), which both packages must pass. To look for differences nobody thought of, build the TypeScript package, then run random expressions, drawings and answers through both:

```bash
npm ci && npm run build                                      # in typescript/
uv run --locked python scripts/compare_with_typescript.py    # in python/
```

It compares each result or refusal, and how much of the work limit is left, and prints what differs. `--seed` picks other inputs and `--count` sets how many. It needs Node.js 22.18 or newer. When it finds a difference, fix it and add it to the shared cases.
