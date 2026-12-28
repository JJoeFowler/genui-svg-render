# genui-svg-render (Python)

Turns a ChatGPT generative-UI drawing template, an `<svg>` written in JSX with Svelte-style blocks and expressions, into plain SVG. It is the Python counterpart of the [TypeScript package](https://github.com/JJoeFowler/genui-svg-render/tree/main/typescript), and both must give the same result for the same drawing.

**Not published yet, and not finished.** No version of this package is on PyPI, and so far it evaluates a drawing's expressions but cannot draw yet.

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
