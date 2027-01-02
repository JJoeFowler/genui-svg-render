# genui-svg-render (Python)

**Turns the drawings ChatGPT makes in its answers into ordinary SVG pictures, in Python.**

<a href="https://raw.githubusercontent.com/JJoeFowler/genui-svg-render/main/cases/drawings/chat-07-analogue-clock-showing-10-10.svg"><img src="https://raw.githubusercontent.com/JJoeFowler/genui-svg-render/main/cases/drawings/chat-07-analogue-clock-showing-10-10.svg" alt="A clock showing ten past ten, drawn by ChatGPT, with its parts named" width="620"></a>

*A drawing ChatGPT made, as this package turns it into SVG. [See more, large](https://github.com/JJoeFowler/genui-svg-render/blob/main/docs/gallery.md).*

ChatGPT's drawings look like SVG, but they're small programs that no browser or image viewer can open. This package works out what one draws and gives you the finished picture as SVG text, which you can save as a file or show on a page. It has no dependencies, reads no files, makes no network calls, and never turns a drawing into Python code. You don't need Node.js or any JavaScript.

This guide is about using it in Python. Everything else has pages of its own:

- [What the library is for, and how it works](https://github.com/JJoeFowler/genui-svg-render/#readme)
- [What a drawing may hold](https://github.com/JJoeFowler/genui-svg-render/blob/main/docs/drawings.md), and what to do when one is refused
- [Picture gallery](https://github.com/JJoeFowler/genui-svg-render/blob/main/docs/gallery.md)
- [The TypeScript package](https://github.com/JJoeFowler/genui-svg-render/tree/main/typescript), which gives the same results

**Not published yet.** No version of this package is on PyPI.

## Contents

- [Install](#install)
- [Use](#use)
    - [All drawings of an answer](#all-drawings-of-an-answer)
    - [One drawing](#one-drawing)
    - [Settings to know about](#settings-to-know-about)
- [What it offers](#what-it-offers)
- [Develop](#develop)
- [Compare with the TypeScript package](#compare-with-the-typescript-package)

## Install

It needs Python 3.12 or newer. The install command will be here once the first version is published. Until then you can install it from a copy of the repository. In the environment of your own project:

```bash
pip install <path to the repository>/python
```

## Use

### All drawings of an answer

If you have the answer's whole text, as ChatGPT wrote it, give that to `drawings_in_answer`. ChatGPT often works out its numbers first and draws afterwards, so a drawing often uses names that stand elsewhere in the answer. This function finds them, together with every drawing:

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

It returns the drawings in order. `start` and `end` say where each stands in the text, so `answer[drawing.start:drawing.end]` is its source. One that is refused has an `error` in place of its `svg`, and the others are still there. A drawing inside a loop gives one entry for each round, all with the same place. [Names from outside the drawing](https://github.com/JJoeFowler/genui-svg-render/blob/main/docs/drawings/names-from-outside.md) says what the function reads around a drawing.

### One drawing

If you have just the drawing, give its text to `genui_svg_to_svg`. Pass only the part from `<svg` to `</svg>`, because anything around it is copied into the result. A drawing that uses a name from elsewhere in the answer is refused with the code `unknown-name`. A drawing it can't convert raises an `ExprError`, so catch that and keep the original text:

```python
from genui_svg_render import ExprError, genui_svg_to_svg

template = '<svg viewBox="0 0 30 10">{#each [5, 15, 25] as x}<circle cx={x} cy="5" r="4"/>{/each}</svg>'

try:
    svg = genui_svg_to_svg(template)  # three circles, side by side
except ExprError as error:
    print(f"Refused: {error.code}")  # keep the template as it is
```

If your program knows the values itself, pass them as `scope`: `genui_svg_to_svg(template, scope={"heights": [4, 7, 5]})`.

### Settings to know about

**The work a drawing may take.** Most drawings are done in a moment. One made to be slow can take almost 2 minutes. With a lower limit it's done after about 25 seconds, or refused with the code `too-much-work`:

```python
genui_svg_to_svg(template, max_steps=8_000_000)
```

[How long a drawing may take](https://github.com/JJoeFowler/genui-svg-render/blob/main/docs/drawings/how-long.md) says when to lower or raise it.

**Drawings from people you don't know.** The output is not sanitized, on purpose: a script or a link in the drawing is still in the SVG. Show it in an `<img>` element, where scripts never run. [Drawings from other sources](https://github.com/JJoeFowler/genui-svg-render/blob/main/docs/drawings/from-other-sources.md) has the whole list of what to do.

## What it offers

Most programs need only `drawings_in_answer`, or `genui_svg_to_svg` for a single drawing. The others are the steps of that, for when you want just one of them, and the types that go with them.

| Name | What it does |
| --- | --- |
| `drawings_in_answer(answer, options=None, *, scope=None, max_steps=85_000_000)` | Finds every drawing in an answer and converts each. |
| `genui_svg_to_svg(markup, options=None, *, scope=None, max_steps=85_000_000)` | Runs the template, then makes the result standalone SVG. `scope` holds values the drawing can use by name. |
| `AnswerDrawing` | One drawing of an answer: `start`, `end`, and `svg` or `error`; the other of the two is None. |
| `expand_template(markup, budget=None, *, scope=None)` | Runs the blocks and expressions only. |
| `to_valid_svg(svg, options=None)` | Writes names the way SVG does, and adds what a separate SVG file needs. |
| `eval_expr(source, scope=None, budget=None)` | Evaluates one expression. |
| `ExprError` | Raised for a drawing that is broken, unsupported or over the limits. Its `code`, a `RefusalCode`, says which. |
| `RefusalCode` | The [codes](https://github.com/JJoeFowler/genui-svg-render/blob/main/docs/drawings/error-codes.md) a refusal can have. |
| `Budget`, `drawing_budget(max_steps=85_000_000)` | The limit on the work one drawing may do, for `expand_template` and `eval_expr`. |
| `SvgOptions` | The color (`ink`) and `font` for the root element. |
| `UNDEFINED` | JavaScript's `undefined`, as a value of its own; `null` is `None`. |

[What a drawing may hold](https://github.com/JJoeFowler/genui-svg-render/blob/main/docs/drawings.md) lists the parts of JavaScript and of the template that work, the ones that are refused, and the limits.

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

The tests run the conformance suite, the [shared cases](https://github.com/JJoeFowler/genui-svg-render/blob/main/cases/README.md), which both packages must pass. To look for differences nobody thought of, build the TypeScript package, then run random expressions, drawings and answers through both:

```bash
npm ci && npm run build                                      # in typescript/
uv run --locked python scripts/compare_with_typescript.py    # in python/
```

It compares each result or refusal, and how much of the work limit is left, and prints what differs. `--seed` picks other inputs and `--count` sets how many. It needs Node.js 22.18 or newer. When it finds a difference, fix it and add it to the shared cases.
