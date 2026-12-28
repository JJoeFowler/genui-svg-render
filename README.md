# genui-svg-render

Turns the drawings ChatGPT writes in its answers into plain SVG files. There are two packages, one for TypeScript and one for Python, and both give the same result for the same drawing.

ChatGPT can answer with a picture, which it writes as a template: SVG with JavaScript expressions and loops inside. Only its own page can show that. If you save or export chats, this library makes the template into an SVG that any browser or image tool can open.

```text
{#each [5, 15, 25] as x}<circle cx={x} cy="5" r="4"/>{/each}

<circle cx="5" cy="5" r="4"/><circle cx="15" cy="5" r="4"/><circle cx="25" cy="5" r="4"/>
```

**Not published yet.** No version is on npm or PyPI.

## Use

TypeScript or JavaScript ([more](typescript/)):

```ts
import { genuiSvgToSvg } from "genui-svg-render";

const svg = genuiSvgToSvg(template);
```

Python ([more](python/)):

```python
from genui_svg_render import genui_svg_to_svg

svg = genui_svg_to_svg(template)
```

Both work on text only. They have no dependencies, read no files, make no network calls, and never run a drawing as code of the program around it. A drawing that is broken, uses something unknown, or needs too much work is refused with an `ExprError`. [What a drawing may hold](docs/drawings.md) lists what works and what doesn't.

> **Warning: only open or publish drawings that you know came from ChatGPT.** An SVG can hold a script or a link to another website, and not just a picture. This library gives you what ChatGPT wrote, so it leaves those in. A script can run when the SVG is opened by itself in a browser or pasted into a web page.
>
> The library can't tell where a drawing came from. If you aren't sure, or if other people send you drawings, show the SVG in an `<img>` element, where scripts don't run, or sanitize it first. Each package's README says more.

## Layout

| Path | What it holds |
|------|---------------|
| [typescript/](typescript/), [python/](python/) | The two packages. |
| [cases/](cases/) | The shared cases: what both packages must do, as plain data that the tests of both run. |
| [docs/](docs/) | [What a drawing may hold](docs/drawings.md), and the style guides every one of the maintainer's repositories shares, in [docs/style/](docs/style/). |
| `tools/` | The repository's own development tools, used by CI. |

## Where it comes from

The TypeScript evaluator and renderer began as work contributed to [ai-chat-exporter](https://github.com/nikolaylosev/ai-chat-exporter), under the MIT License. Thanks to Nikolay Losev for that project and for improving the evaluator in [ai-chat-exporter#86](https://github.com/nikolaylosev/ai-chat-exporter/pull/86).

## Contributing

Bug reports, questions, ideas, and pull requests are welcome; [CONTRIBUTING.md](CONTRIBUTING.md) explains how. Please report security problems privately, as [SECURITY.md](SECURITY.md) describes.

## License

[MIT](LICENSE). Copyright (c) 2026 Joe Fowler. Material from other sources keeps its own terms, stated with it: the [Code of Conduct](CODE_OF_CONDUCT.md) is adapted from the Contributor Covenant, under its Creative Commons license, and [THIRD_PARTY_NOTICES](THIRD_PARTY_NOTICES) holds the notices of the code the packages build on. The SVG files under `cases/suites/` come from resvg, under the license beside them.
