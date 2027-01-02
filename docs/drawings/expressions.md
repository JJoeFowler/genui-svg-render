# Expressions

[<kbd>← Previous: Which drawings are found</kbd>](which-drawings.md) [<kbd>All pages</kbd>](../drawings.md#the-pages) [<kbd>Next: Functions with statements →</kbd>](functions.md)

Whatever stands in braces is a small piece of JavaScript. `{x * 10}` multiplies, `{Math.round(y)}` rounds, and `{days[2]}` picks the third item of a list. If you know JavaScript, you'll feel at home: the parts below work, and give the results JavaScript gives.

## The language

- Numbers (`10`, `.5`, `1e3`, `0x1F`), texts in either quotes, template literals, `true`, `false`, `null`, `undefined`, `NaN`, and `Infinity`.
- `+ - * / % **`, `& | ^`, `== != === !== < > <= >=`, `&& || ??`, `!`, `typeof`, `a ? b : c`, and `?.`. As in JavaScript, `!a ** b` and `a ?? b || c` need parentheses. JavaScript refuses `-a ** b` too; here it means `-(a ** b)`, as in mathematics.
- Arrays and objects, with `...` in an array, an object, or a call, and short properties such as `{x, y}`.
- Functions: `(value, index) => value * index`, `x => { … }`, and `function (x) { … }`. A parameter can have a default value, be a pattern such as `{x, y}` or `[a, b]`, or take the rest with `...`.
- Reading an item, a property or a length, as in `list[0]`, `point.x` and `list.length`.
- Comments, both `/* … */` and `// …`.

We know of two places where the result isn't JavaScript's: `-a ** b`, described above, and `Array` or `Object` itself used as a value, as in `String(Array)`, which has no use in a drawing.

## What may be called

| On | What may be called |
| --- | --- |
| Arrays | `at` `concat` `entries` `every` `fill` `filter` `find` `findIndex` `flat` `flatMap` `forEach` `includes` `indexOf` `join` `keys` `lastIndexOf` `map` `pop` `push` `reduce` `reverse` `shift` `slice` `some` `sort` `toReversed` `toSorted` `toString` `values` |
| Texts | `at` `charAt` `charCodeAt` `endsWith` `includes` `indexOf` `lastIndexOf` `padEnd` `padStart` `repeat` `replace` `replaceAll` `slice` `split` `startsWith` `substring` `toLowerCase` `toString` `toUpperCase` `trim` `trimEnd` `trimStart` |
| Numbers | `toExponential` `toFixed` `toLocaleString` `toPrecision` `toString` |
| Sets, made with `new Set(…)` | `add` `has`, and `size` |
| Everywhere | `Math` with the functions and constants of ES2024, `Number`, `String`, `Boolean`, `parseInt`, `parseFloat`, `isNaN`, `isFinite`, `Number.isInteger` and the other checks and constants of `Number`, `String.fromCharCode`, `String.fromCodePoint`, `Array(5)`, `Array.from`, `Array.isArray`, `Array.of`, `Object.keys`, `Object.values`, `Object.entries`, `Object.fromEntries`, `JSON.stringify` |

`replace` and `replaceAll` look for plain text. `toLocaleString()` writes a number as English does, such as `1,234.5`.

## Random numbers

`Math.random()` works, so a drawing that uses it comes out differently each time. In a whole answer, a definition around the drawings has one value for all of them, as on the page: two drawings that use `{@body const stars = …}` show the same stars. In a loop around drawings, each round has its own. A `Math.random()` in a drawing itself, or in a function that the drawing calls, gives another number each time.

## Rare cases

<details>
<summary><b>Lists with empty places</b></summary>

`Array(5)` has five empty places, which can be filled, spread, joined, looped over, or asked for their `keys()`. `fill` fills that same array, so every name for it sees the values, and from then on it's an array like any other. When `fill` gets only a part of the places, the others stay empty: the array can still be filled, spread, and looped over, and anything else is refused, such as setting a single place, `join()`, or `map()`, which passes over empty places in JavaScript.

</details>

<details>
<summary><b>Capital letters of new scripts</b></summary>

`toUpperCase()` and `toLowerCase()` know the letters that the Unicode version of the JavaScript engine or of Python has. For a letter that is newer than that, such as one of a script added in the last few years, the two packages can differ, and so can two versions of Node.js or of Python: an older one leaves the letter as it is. Nothing in the library evens that out, because it would need a list of all letters of its own.

</details>

---

[<kbd>← Previous: Which drawings are found</kbd>](which-drawings.md) [<kbd>All pages</kbd>](../drawings.md#the-pages) [<kbd>Next: Functions with statements →</kbd>](functions.md)
