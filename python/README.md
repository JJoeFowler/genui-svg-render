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
| `genui_svg_to_svg(markup, options=None)` | Runs the template, then makes the result standalone SVG. |
| `expand_template(markup, budget=None)` | Runs the blocks and expressions only. |
| `to_valid_svg(svg, options=None)` | Renames JSX attributes and completes the root of literal SVG. |
| `eval_expr(source, scope=None, budget=None)` | Evaluates one expression. |
| `ExprError` | Raised for a drawing that is broken, unsupported or over the limits. Its `code`, a `RefusalCode`, says which. |
| `RefusalCode` | The codes, listed in the shared cases' README. |
| `Budget`, `drawing_budget()` | The limit on the work one drawing may do. |
| `SvgOptions` | The color (`ink`) and `font` for the root element. |
| `UNDEFINED` | JavaScript's `undefined`, as a value of its own; `null` is `None`. |

[What a drawing may hold](https://github.com/JJoeFowler/genui-svg-render/blob/main/docs/drawings.md) lists the parts of JavaScript and of the template that work, the ones that are refused, and the limits.

## Treat drawings as untrusted

This library is made for drawings that come from ChatGPT. It can't check that one did, and even a real one is written by a model, which may have copied something harmful from what it read.

- **The output is not sanitized, on purpose.** The library gives what ChatGPT wrote, so a `<script>`, an `onload` attribute or a link to another host in the drawing is still in the SVG. Show the result where none of that runs or loads, such as in an `<img>` element or drawn to a picture, or sanitize it first. Don't insert it into a page's HTML as it is.
- **The budget is not a hard limit on time or memory.** It refuses runaway templates it can count, not every one. Run untrusted drawings where they can be stopped, such as in a process of their own with a timeout.
- **A small SVG can stand for billions of shapes.** Nested `<use>` copies, patterns, masks, clips, and markers multiply when they are drawn, and the library does not count them. Count them, or draw with a timeout, before giving the result to a browser.
- **Catch `ExprError`,** and keep the drawing as its source when conversion fails.
- **Set `ink` and `font` yourself.** They are escaped, so they can't break out of their attribute, but a `url(…)` in one can still load something from another host.

## Where it can differ from the TypeScript package

Both give the same output for the same drawing, with these exceptions:

- A power such as `x ** 2.4` can have another last digit, in about one value in ten thousand. JavaScript leaves that digit to the computer's own C library, so two computers can also differ.
- `sin`, `cos` and `tan` have the digits Node.js gives. A browser may round the last one differently.
- A function inside a list that is written out as text gives `function () { [native code] }`. In JavaScript it is the library's own compiled code, which changes with each build.
- An expression with tens of thousands of operators in a row, or a call with more than a hundred thousand arguments, can fill JavaScript's call stack, which refuses it. Python evaluates it.
- Python is slower, and one expression of nearly 2,000,000 characters can use more than 1 GB of memory while it is read.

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

The tests run the [shared cases](https://github.com/JJoeFowler/genui-svg-render/blob/main/cases/README.md), which both packages must pass. To look for differences nobody thought of, build the TypeScript package, then run random expressions and drawings through both:

```bash
npm ci && npm run build                                      # in typescript/
uv run --locked python scripts/compare_with_typescript.py    # in python/
```

It compares each result or refusal, and how much of the work limit is left, and prints what differs. `--seed` picks other inputs and `--count` sets how many. It needs Node.js 22.18 or newer. When it finds a difference, fix it and add it to the shared cases.
