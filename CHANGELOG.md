# Changelog

All notable changes to genui-svg-render are recorded here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the version numbers follow the rules in [the release guide](docs/maintaining/releasing.md#choosing-the-version-number).

An entry is written for someone deciding whether to upgrade. When a release changes what the project outputs, its entry says what now comes out differently, and how.

## [Unreleased]

### Added

- A TypeScript package, in `typescript/`. Not published yet.
- A Python package, in `python/`. Not published yet.
- Shared cases, in `cases/`: the behavior every implementation of the library must have, as plain data.
- The part that works out the expressions in ChatGPT's drawings, in TypeScript and Python.
- The part that turns those drawings into SVG, in TypeScript and Python.
- A set of pages that say [what a drawing may hold](docs/drawings.md), one for each part.
- A [picture gallery](docs/gallery.md) with the 165 drawings of the shared cases that ChatGPT made, sorted by subject and with the ones that move first, and [a page](docs/gallery/library-tests.md) with the library's own test pictures.
- A [page](docs/how-the-drawings-differ.md) that explains how ChatGPT's drawings differ from SVG and why it writes them that way, one that compares [how much longer the finished SVGs are](docs/how-much-longer.md), and one about [how the library is tested](docs/how-its-tested.md). The front page answers [common questions](README.md#additional-questions-and-answers).
- Shared cases for `Math` and for numbers as text, down to the last digit.
- 119 SVG files from the tests of [resvg](https://github.com/linebender/resvg), used as shared cases. They aren't in the published packages.
- 287 pictures from 150 requests to ChatGPT, used as shared cases, beside the 15 drawings from before. They aren't in the published packages either.
- A `code` on every refusal, so a program can tell why a drawing was refused without reading the message.
- `drawingsInAnswer` in TypeScript and `drawings_in_answer` in Python find every drawing in a whole ChatGPT answer and convert each, with the definitions, loops and conditions around it. Many drawings use names that are defined elsewhere in the answer, and could not be converted before. A drawing in a condition that can't be followed, such as `{a ? (<svg>…</svg>) : (<svg>…</svg>)}` or an `{#each}` with an `{:else}`, is refused, so that no picture is shown that the page would hide. Source that is only an example or a text is left out: in a code block, also in a list or a quotation, in inline code, in a comment, in the quotes of an attribute, and in a text inside braces.
- A `scope` option gives a drawing values by name.
- A minus right before a power, as in `Math.exp(-x ** 2)`, means `-(x ** 2)`, as in mathematics. JavaScript refuses it.
- A setting for how much work a drawing may take before it is refused: `maxSteps` in TypeScript, `max_steps` in Python. The usual limit is 85,000,000 steps, five times what the heaviest real drawing we know needs. The message of the refusal names the setting.
- `{@body const …}` and `{@module const …}` lines, `DIL.useState`, which shows its first value, and `DIL.useMemo`.
- Functions with a body in braces: variables, assignments, conditions, loops and functions inside. The word `function`, default values, `...rest`, and patterns in parameters and in `{#each}` work too.
- `...` and short properties in objects, `new Set(…)`, `Array(5)`, `Object.fromEntries`, the operators `&`, `|` and `^`, and the methods `sort`, `toSorted`, `reverse`, `toReversed`, `fill`, `push`, `pop`, `shift`, `forEach`, `keys`, `values`, `entries`, `replace`, `replaceAll`, `repeat`, `padStart`, `padEnd`, `toExponential` and `toLocaleString`.

### Fixed

Compared with ai-chat-exporter 0.11.2, whose code the library started from:

- An apostrophe, a quote or a brace in a comment no longer deletes part of a drawing or refuses it, and an expression beside a comment is drawn.
- A name that is defined twice beside each other means the last definition before the place where it's used, in a drawing and in its blocks. The last one counted everywhere before, so a part of the picture above it was drawn with the wrong value.
- `fill` on `Array(n)` fills that array and gives it back. It gave a new one, so `const a = Array(3); a.fill(0)` left `a` empty.
- A power of a small fraction that is close to the smallest number JavaScript has, such as `(1.41 * 2 ** -19) ** 58`, is no longer 0, and such small results are rounded correctly.
- Numbers JavaScript can't hold, such as the length in `'x'.padEnd(Infinity)`, use up the same amount of work in both packages, so the drawings after one in an answer come out the same.
- All drawings of an answer see the same value of a definition with `Math.random()`. Each had another one.
- An SVG that an answer has no size left for is refused with `too-much-work` and no longer kept.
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
- The key of an `{#each}` may hold any text and take several lines.
- Text that isn't JavaScript is refused in more cases: `a ?? b || c` and `'abc'.[0]`. So is reading on after `(a?.b)` when it found nothing.
- `x => {x}` is a function that returns nothing, as in JavaScript; it used to give an object. A number with an extra zero in front, an octal escape, a text that runs on to the next line, a word such as `class` as a name, and `{'a'}` in place of an object are refused.
- A function in a list no longer writes this library's own code into the drawing. It is refused as text, and so are its `length` and `name`.
- A value in a tag without a name, such as `<circle {cx}/>`, is refused. It used to write an attribute named after the value. Two attributes with a left-out one between them no longer run together.
- `<` and `]]>` in text, dashes in a comment, an empty line before `<?xml`, and attributes with a name or prefix XML can't read no longer make a file that XML readers refuse.
- `onClick` is written `onclick` instead of `on-click`, and an attribute whose value is a function is left out. What an event attribute holds in braces is never run, so it can't refuse the drawing.
- `<>` and `</>`, which group in JSX, are left out. They used to end up in the SVG, which no XML reader accepts.
- A drawing may take 85,000,000 steps and make 8,000,000 of size, up from 2,000,000 each. Some real drawings needed more.
- Slow calculations count for more steps than quick ones: powers such as `x ** 0.7`, `Math.sin` of a very large angle, other functions of `Math`, `parseInt`, `parseFloat`, and `JSON.stringify`. The names a drawing works out for the properties of an object count as size, and a function counts for more of it.
- Turning the markup into the finished SVG counts as work, also for text and attributes that are left out of it.
- A list thousands of levels deep, shown as text, is drawn; it used to end in a `RangeError`. An error that a caller keeps no longer keeps the drawing's values in memory, and its message is at most 200 characters long.
- A power has the same last digit on every computer and in both packages. It can differ from the engine's own in that digit, in about one value in seven hundred.
- A style without a value is left out. A list in a style, or of fonts, is joined with commas: `strokeDasharray: [4, 2]` used to become `42`. `msTransform` and `WebkitLineClamp` get the name and unit CSS expects.
- `Math` has the functions of ES2024 in every JavaScript engine, and no newer ones.
- A list of empty texts counts as work, and `toValidSvg` refuses more than 2,000,000 characters.
- `evalExpr` copies its scope, and throws a `TypeError` for a value that isn't a simple value, an array or a plain object, or for a getter.
- A line ending in a template literal is one line feed, as in JavaScript, also in a file saved on Windows.
- A no-break space or a form feed between attributes no longer makes a file that XML readers refuse. Attribute and tag names may use the letters of any script.
