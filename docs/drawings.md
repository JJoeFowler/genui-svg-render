# What a drawing may hold

ChatGPT writes a drawing as a template: SVG markup with small pieces of JavaScript inside. This page says which parts of that both packages understand, which they refuse, and what they do with the result. The [shared cases](../cases/README.md) are the exact definition; where this page and a case disagree, the case is right.

A drawing is drawn right or refused. When it holds something the library doesn't know, the caller gets an `ExprError` with a code, and can keep the drawing as its source.

## The template

| Written | What it does |
| --- | --- |
| `{x + 1}` | Shows the value as text. Null, undefined, and false show nothing; an array shows its items one after another; an object is refused. |
| `cx={x}` | Sets an attribute. An attribute whose value is null, undefined, or false is left out. |
| `class="a {b}"` | Puts a value inside a longer one. |
| `style={{strokeWidth: 2}}` | Becomes `style="stroke-width:2"`. A number gets `px` where React would add it. |
| `{#each list as item, i (key)} … {/each}` | Repeats what is inside for each item of an array or text, or for `{length: 5}`. The index and the key are optional, and the key is ignored. |
| `{#if a} … {:else if b} … {:else} … {/if}` | Shows the first part whose condition holds. |
| `{/* … */}` | A comment, which shows nothing. `<!-- … -->` stays in the SVG as it is. |

Any other block, such as `{#key}` or `{#await}`, is refused. So is any name the drawing doesn't define, such as a function of the page's own in `className={cn(1)}`. Tags aren't checked: a React component such as `<Arrow/>` is copied like any other tag, and shows nothing.

## Expressions

These parts of JavaScript work, with the results JavaScript gives:

- Numbers (`10`, `.5`, `1e3`, `0x1F`), texts in either quotes, template literals, `true`, `false`, `null`, `undefined`, `NaN`, and `Infinity`.
- `+ - * / % **`, `== != === !== < > <= >=`, `&& || ??`, `!`, `typeof`, `a ? b : c`, and `?.`.
- Arrays and objects, with `...` in an array or a call.
- Arrow functions that are one expression, such as `(value, index) => value * index`.
- Comments, both `/* … */` and `// …`.

| On | What may be called |
| --- | --- |
| Arrays | `at` `concat` `every` `filter` `find` `findIndex` `flat` `flatMap` `includes` `indexOf` `join` `lastIndexOf` `map` `reduce` `slice` `some` `toString` |
| Texts | `at` `charAt` `charCodeAt` `endsWith` `includes` `indexOf` `lastIndexOf` `slice` `split` `startsWith` `substring` `toLowerCase` `toString` `toUpperCase` `trim` `trimEnd` `trimStart` |
| Numbers | `toFixed` `toPrecision` `toString` |
| Everywhere | `Math` with all its functions and constants, `Number`, `String`, `Boolean`, `parseInt`, `parseFloat`, `isNaN`, `isFinite`, `Array.from`, `Array.isArray`, `Array.of`, `Object.keys`, `Object.values`, `Object.entries`, `JSON.stringify` |

`Math.random()` works, so a drawing that uses it comes out differently each time.

### What is refused

These are JavaScript, and are refused all the same. The list isn't complete; anything not named above is refused too.

- **Methods that change an array:** `sort`, `reverse`, `fill`, `push`, and `splice`.
- **Other methods:** `repeat`, `padStart`, `padEnd`, `replace`, `replaceAll`, `match`, `concat` on a text, `forEach`, `keys`, `entries`, `toLocaleString`, and `JSON.parse`.
- **Ways to write a list of a length:** `Array(5)`, `new Array(5)`, and `[...Array(5)]`. `Array.from({length: 5})` works.
- **Functions** with a body in braces, a default value, `...rest`, or destructuring, such as `({x, y}) => x`.
- **Objects** with a computed key or `...` in them.
- **Operators:** `&`, `|`, `^`, `~`, `<<`, `>>`, `in`, `instanceof`, `new`, `++`, and every kind of assignment.
- **Other literals:** regular expressions, `10n`, `1_000`, and `0b11`.
- **Markup inside an expression,** such as `{ok && <circle/>}`. Use `{#if ok}`.

## Limits

| Limit | Value |
| --- | --- |
| Characters of markup, before and after the template runs | 2,000,000 |
| Steps of work, and the size of what is made, for a whole drawing | 2,000,000 each |
| Blocks inside each other | 63 |
| Calls of the drawing's own functions inside each other | 64 |
| Brackets inside each other | 98 |

The work limits are a `Budget`, which a caller of `expandTemplate` or `evalExpr` can set. They stop runaway drawings, but aren't a hard limit on time or memory.

## The finished SVG

The last step turns the markup into an SVG file of its own:

- JSX's names become SVG's: `strokeWidth` is written `stroke-width`, and `className` is written `class`.
- HTML's named characters, such as `&deg;`, become the character itself, and what XML doesn't allow is escaped or left out.
- An attribute given twice is kept once, with the last value. One without a value gets `"true"`.
- The root `<svg>` gets a namespace, a color, and a font if it has none, and loses a width or height in percent.

Everything else stays as it was, and nothing is removed because it could be harmful: **the result is not sanitized,** because the library gives what ChatGPT wrote. Tags that don't match each other aren't repaired.
