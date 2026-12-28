# Changelog

All notable changes to genui-svg-render are recorded here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the version numbers follow the rules in [the commit guide](COMMIT_MESSAGE_GUIDE.md#choosing-the-version-number).

An entry is written for someone deciding whether to upgrade. When a release changes what the project outputs, its entry says what now comes out differently, and how.

## [Unreleased]

### Added

- The repository's starting files, generated from the maintainer's repository template.
- A TypeScript package, in `typescript/`. Not published yet.
- A Python package, in `python/`. Not published yet.
- Shared cases, in `cases/`: the behavior every implementation of the library must have, as plain data.
- The expression evaluator for generative-UI drawings, in TypeScript and Python.
- The SVG renderer for generative-UI drawings, in TypeScript and Python.
- A page that says [what a drawing may hold](docs/drawings.md).
- Shared cases for `Math` and for numbers as text, down to the last digit.
- 119 SVG files from the tests of [resvg](https://github.com/linebender/resvg), used as shared cases. They aren't in the published package.
- A `code` on every refusal, so a program can tell why a drawing was refused without reading the message.

### Fixed

Compared with ai-chat-exporter 0.11.2, whose code the library started from:

- An apostrophe, a quote or a brace in a comment no longer deletes part of a drawing or refuses it, and an expression beside a comment is drawn.
- `{:else if(…)}` without a space is an else-if. A block the library doesn't know, such as `{#key}` or a mistyped `{:elseif}`, is refused; its source used to be drawn as text.
- `Array.from({length: 100 / 7})` rounds the length down, as in JavaScript; it used to refuse the drawing. Picking one item from a list no longer counts as work on the whole list.
- `\b`, `\f`, `\v` and a backslash at the end of a line mean what they do in JavaScript. A function used as text is refused.
- A budget that isn't a number refuses the drawing. It used to turn the limits off.
- The finished SVG is accepted by XML readers in more cases: HTML names such as `&deg;` and `&nbsp;` become their character, an attribute given twice is kept once, one without a value means `true`, and characters XML forbids are left out.
- Twelve older SVG attributes keep their capitals, such as `preserveAlpha`, and JSX names such as `xmlSpace` and `xlinkShow` get their right SVG name. Attributes with a prefix, such as an editor's own, are left alone.
- The root is completed correctly when it closes itself, uses single quotes, or follows an `<svg>` in a comment.
- The `ink` and `font` options are escaped.
