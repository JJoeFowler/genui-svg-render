# Changelog

All notable changes to genui-svg-render are recorded here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the version numbers follow the rules in [the release guide](docs/maintaining/releasing.md#choosing-the-version-number).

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
- An apostrophe in a value between apostrophes, such as `aria-label='{name}'`, is escaped. A space before an attribute's `=` no longer breaks its value.
- A custom property such as `--myScale` keeps its name and gets no `px`. Neither do `scale`, `zoom` and 18 more styles that take a plain number.
- `tabIndex`, `crossOrigin` and 23 more names are written as one lowercase word, and `panose1` becomes `panose-1`.
- The key of an `{#each}` may hold any text and take several lines. A pattern in place of the item's name is refused.
- Text that isn't JavaScript is refused in more cases: `++i`, `-2 ** 2`, `a ?? b || c` and `'abc'.[0]`. So is reading on after `(a?.b)` when it found nothing.
- A function's body in braces is refused; `x => {x}` used to give an object. So are a number with an extra zero in front, an octal escape, a text that runs on to the next line, a word such as `class` as a name, and `{'a'}` in place of an object.
- A function in a list no longer writes this library's own code into the drawing. It is refused as text, and so are its `length` and `name`.
- A value in a tag without a name, such as `<circle {cx}/>`, is refused. It used to write an attribute named after the value. Two attributes with a left-out one between them no longer run together.
- `<` and `]]>` in text, dashes in a comment, an empty line before `<?xml`, and attributes with a name or prefix XML can't read no longer make a file that XML readers refuse.
- `onClick` is written `onclick` instead of `on-click`, and an attribute whose value is a function is left out.
- A style without a value is left out. A list in a style, or of fonts, is joined with commas: `strokeDasharray: [4, 2]` used to become `42`. `msTransform` and `WebkitLineClamp` get the name and unit CSS expects.
- `Math` has the functions of ES2024 in every JavaScript engine, and no newer ones.
- A list of empty texts counts as work, and `toValidSvg` refuses more than 2,000,000 characters.
- `evalExpr` copies its scope, and throws a `TypeError` for a value that isn't a simple value, an array or a plain object, or for a getter.
- A line ending in a template literal is one line feed, as in JavaScript, also in a file saved on Windows.
- A no-break space or a form feed between attributes no longer makes a file that XML readers refuse. Attribute and tag names may use the letters of any script.
