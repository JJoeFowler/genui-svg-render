# What a drawing may hold

ChatGPT writes a drawing as a template: SVG markup with small pieces of JavaScript inside. This page says which parts of that both packages understand, which they refuse, and what they do with the result. The [shared cases](../cases/README.md) are the exact definition; where this page and a case disagree, the case is right.

A drawing is drawn right or refused. When it holds something the library doesn't know, the caller gets an `ExprError` with a code, and can keep the drawing as its source.

## Contents

- [The template](#the-template)
- [Names from outside the drawing](#names-from-outside-the-drawing)
- [Expressions](#expressions)
  - [Functions with statements](#functions-with-statements)
  - [What is refused](#what-is-refused)
- [Limits](#limits)
  - [How long a drawing may take](#how-long-a-drawing-may-take)
- [The finished SVG](#the-finished-svg)

## The template

| Written | What it does |
| --- | --- |
| `{x + 1}` | Shows the value as text. Null, undefined, and false show nothing; an array shows its items one after another; an object is refused. A function shows nothing. |
| `cx={x}` | Sets an attribute. An attribute whose value is null, undefined, false, or a function is left out. A list of fonts is joined with commas. |
| `class="a {b}"` | Puts a value inside a longer one. |
| `style={{strokeWidth: 2}}` | Becomes `style="stroke-width:2"`. A number gets `px` where React would add it, and a list is joined with commas. A style without a value is left out. A custom property such as `--myScale` stays as it is written. |
| `{#each list as item, i (key)} … {/each}` | Repeats what is inside for each item of an array or text, or for `{length: 5}`. The index and the key are optional, and the key is ignored. The item can be a pattern, such as `{x, y}` or `[name, value]`. An `{:else}` for an empty list is refused. |
| `{#if a} … {:else if b} … {:else} … {/if}` | Shows the first part whose condition holds. A part after `{:else}` is refused, and so is one that isn't written like these, such as `{:elseif b}`. |
| `{@body const name = value}` | Gives a value a name, for everything beside it and inside it. [More below](#names-from-outside-the-drawing). |
| `<> … </>` | Groups what is inside. The two tags are left out. |
| `onClick={…}`, `onclick={…}` | An event handler is left out, and what is in it is never run, because a picture has nobody who clicks. One written in quotes, as in `onclick="…"`, is markup and stays. |
| `{/* … */}` | A comment, which shows nothing. `<!-- … -->` stays in the SVG. |

Any other block, such as `{#key}` or `{#await}`, is refused. So is any name that nothing defines, such as a function of the page's own in `className={cn(1)}`. Tags aren't checked: a React component such as `<Arrow/>` is copied like any other tag, and shows nothing.

A value in a tag needs a name in front of it. `<circle {cx}/>` and `<circle {...props}/>` are refused, because the drawing would lose them without a word.

## Names from outside the drawing

ChatGPT often works out its numbers first and draws afterwards. The drawing then uses names that are defined elsewhere in the answer:

```text
{@body const heights = [40, 65, 30]}

<svg viewBox="0 0 90 70">
  {#each heights as height, i}
    <rect x={i * 30} y={70 - height} width="20" height={height}/>
  {/each}
</svg>
```

The `<svg>` alone can't be drawn, because `heights` is unknown. There are two ways to give it what it needs.

**Give the whole answer** to `drawingsInAnswer` in TypeScript or `drawings_in_answer` in Python. It returns every drawing in the text, in order, each with its place and either its SVG or the reason it was refused. One that fails doesn't stop the others. The function reads these things around a drawing, and passes over the rest of the page, such as cards and buttons:

- `{@body const …}` and `{@module const …}`, also with `function name(…) { … }` or without the word `body`. A definition can use others, before or after it. It sees the names where it's written, as in JavaScript: a drawing with a `scale` of its own changes nothing for a definition outside that uses the answer's `scale`. It's worked out when a drawing first needs it, so a mistake in one refuses only the drawings that use it.
- `const [value, setValue] = DIL.useState(first)`, which is how ChatGPT writes a slider or a choice. The picture shows the first value, and the setter does nothing. `DIL.useMemo(() => value, […])` gives its value.
- `{#each}` and `{#if}` around a drawing. A drawing inside a loop gives one SVG for every round, all with the same place in the text. One that no condition shows isn't in the list.

Some conditions around a drawing can't be followed. Showing its drawings all the same could give a wrong picture, such as two that exclude each other side by side. So they are refused with `bad-template`:

- the drawings of an `{#if}` with a branch that isn't known, such as `{:elseif b}` or `{else}`, or with one after `{:else}`, and the drawings of an `{#each}` with an `{:else}`;
- a drawing that stands directly in a condition as JSX writes it: `{a ? (<svg>…</svg>) : (<svg>…</svg>)}` or `{a && (<svg>…</svg>)}`. This counts only when the brace closes and the condition stands right beside the drawing, so a stray `{` in a sentence costs nobody a picture. A condition around a larger piece of the page that holds a drawing, such as `{a && (<div><svg>…</svg></div>)}`, and a loop such as `{list.map(x => (<svg>…</svg>))}` aren't recognized: the drawing is shown once.

A drawing in a code block, in inline code, or in an HTML comment is an example and not a drawing, so it's left out. One whose `</svg>` is missing, because the answer was cut off, is refused with `bad-template`.

**Give the values yourself,** in the option `scope`, when your program knows them. A drawing can read them but not change them. Where the answer or the drawing defines the same name itself, its own definition counts.

A name that stands for something only ChatGPT has, such as a search result's price, stays unknown, and the drawing is refused.

## Expressions

These parts of JavaScript work, with the results JavaScript gives. The one known exception is `Array` or `Object` itself used as a value, as in `String(Array)`, which has no use in a drawing. These are the parts:

- Numbers (`10`, `.5`, `1e3`, `0x1F`), texts in either quotes, template literals, `true`, `false`, `null`, `undefined`, `NaN`, and `Infinity`.
- `+ - * / % **`, `& | ^`, `== != === !== < > <= >=`, `&& || ??`, `!`, `typeof`, `a ? b : c`, and `?.`. As in JavaScript, `!a ** b` and `a ?? b || c` need parentheses. JavaScript refuses `-a ** b` too; here it means `-(a ** b)`, as in mathematics.
- Arrays and objects, with `...` in an array, an object, or a call, and short properties such as `{x, y}`.
- Functions: `(value, index) => value * index`, `x => { … }`, and `function (x) { … }`. A parameter can have a default value, be a pattern such as `{x, y}` or `[a, b]`, or take the rest with `...`.
- Comments, both `/* … */` and `// …`.

| On | What may be called |
| --- | --- |
| Arrays | `at` `concat` `entries` `every` `fill` `filter` `find` `findIndex` `flat` `flatMap` `forEach` `includes` `indexOf` `join` `keys` `lastIndexOf` `map` `pop` `push` `reduce` `reverse` `shift` `slice` `some` `sort` `toReversed` `toSorted` `toString` `values` |
| Texts | `at` `charAt` `charCodeAt` `endsWith` `includes` `indexOf` `lastIndexOf` `padEnd` `padStart` `repeat` `replace` `replaceAll` `slice` `split` `startsWith` `substring` `toLowerCase` `toString` `toUpperCase` `trim` `trimEnd` `trimStart` |
| Numbers | `toExponential` `toFixed` `toLocaleString` `toPrecision` `toString` |
| Sets, made with `new Set(…)` | `add` `has`, and `size` |
| Everywhere | `Math` with the functions and constants of ES2024, `Number`, `String`, `Boolean`, `parseInt`, `parseFloat`, `isNaN`, `isFinite`, `String.fromCharCode`, `String.fromCodePoint`, `Array(5)`, `Array.from`, `Array.isArray`, `Array.of`, `Object.keys`, `Object.values`, `Object.entries`, `Object.fromEntries`, `JSON.stringify` |

`replace` and `replaceAll` look for plain text. `toLocaleString()` writes a number as English does, such as `1,234.5`. `Array(5)` has five empty places, which can be filled, spread, joined, looped over, or asked for their `keys()`.

`Math.random()` works, so a drawing that uses it comes out differently each time.

### Functions with statements

A function can have a body in braces, as in this one, which adds up a list:

```text
{(() => { let sum = 0; for (const n of [1, 2, 3]) sum += n; return sum })()}
```

These statements work: `const`, `let`, and `function`; `if` and `else`; `for (…; …; …)`, `for (… of …)`, and `while`, with `break` and `continue`; and `return`. So do `=`, `+=`, `-=`, `*=`, `/=`, `%=`, `**=`, `++`, `--`, and `delete` for a property.

A function can change its own variables, and arrays and objects that were made while the same value was being worked out. It can't change a value that something else sees too, such as one from a `{@body}` line, from a loop's list, or from the caller. That would change another part of the picture, or the next picture, without a word, so it's refused.

### What is refused

These are JavaScript, and are refused all the same. The list isn't complete; anything not named above is refused too.

- **Methods:** `splice`, `unshift`, `reduceRight`, `findLast`, `match`, `localeCompare`, `concat` on a text, `JSON.parse`, and `toLocaleString` with options or for another language.
- **`new`,** except `new Set(…)`. That includes `new Array(5)`, `Date`, `Map`, and `Intl`. `Array(5).fill(0)` works.
- **Statements:** `var`, `switch`, `do`, `for (… in …)`, `try`, `throw`, labels, classes, and `async`.
- **Assigning to a pattern,** as in `[a, b] = [b, a]`. `const [a, b] = list` works.
- **Changing what isn't the function's own,** as described above, and the properties `__proto__`, `constructor`, and `prototype` anywhere.
- **A function as text,** such as `String(f)` or `[f].join()`, and its `length` and `name`. The text would be this library's own code.
- **Objects** with a computed key, a method written `name() { … }`, or `...` in a pattern.
- **Operators:** `~`, `<<`, `>>`, `in`, `instanceof`, `void`, `??=`, `||=`, `&&=`, a comma between two expressions, and an assignment outside a function with a body.
- **Newer parts of `Math`,** such as `Math.f16round`, even where the JavaScript engine has them.
- **Other literals:** regular expressions, `10n`, `1_000`, `0b11`, a number that starts with an extra zero, such as `010`, and an escape such as `\1` or `\01`. `\0` works.
- **Mistakes that JavaScript refuses too,** such as a text that runs on to the next line without its closing quote, or a word JavaScript keeps for itself, such as `class`, as a name.
- **Markup inside an expression,** such as `{ok && <circle/>}`. Use `{#if ok}`.

## Limits

A few characters can ask for an endless amount of work, such as a loop inside a loop inside a loop. So a drawing that goes over one of these limits is refused.

| Limit | Value |
| --- | --- |
| Characters of markup, before and after the template runs, and given to `toValidSvg` | 2,000,000 |
| Characters of an answer given to `drawingsInAnswer` | 2,000,000 |
| Steps of work, for a whole drawing | 85,000,000, or what you [set](#how-long-a-drawing-may-take) |
| Size of what is made, for a whole drawing | 8,000,000 |
| Steps for a whole answer | Twice those of one drawing |
| Size for a whole answer | Three times that of one drawing |
| Drawings and blocks of an answer, each round of a loop counted again | 50,000 |
| Characters of an answer that are searched for the ends of drawings that never end | 16,000,000 |
| Blocks inside each other | 63 |
| Calls of the drawing's own functions inside each other | 64 |
| Definitions that need each other | 64 |
| Brackets inside each other | 98 |
| Lists inside each other in `JSON.stringify` with a function that replaces values | 500 |

Every step a function takes, every round of a loop, and every call counts as a step. So does what stands around a drawing in an answer: the definitions it uses, the loops and conditions, and a function that such a loop made, whenever the drawing calls it. A few calculations take much longer than others, so they count for more steps: a power such as `x ** 0.7` for eight more, `Math.sin`, `Math.cos`, and `Math.tan` of an angle beyond 823,549 too, the functions of `Math` that add up a series, such as `Math.exp` and the sine of an ordinary angle, for one more, and reading a number from text and `JSON.stringify` for three more. Steps keep the time within bounds, and size keeps the memory. Every item, character, and object counts for some size, and so does every name that a drawing works out for a property, as in `o[i / 7] = 0`. A function counts for more, because it keeps the variables around it. Only the steps can be set for a drawing. For `expandTemplate` and `evalExpr` both can, in a `Budget`.

The finished SVG can be a few times longer than the markup, because an `&` alone becomes `&amp;`.

### How long a drawing may take

The library's aim is to show what ChatGPT showed. Its drawings can be elaborate: some work out thousands of points, one by one. So the limit on steps is high on purpose, at five times what the heaviest real drawing we know needs. That is [`celestial-engine`](../cases/gallery/celestial-engine.genui), one of the shared cases, with about 16,700,000 steps and a size of 4,500,000. Most drawings need less than a hundredth of the limit and are done in a moment. When you export a chat, a few more seconds for a beautiful picture are well spent.

A caller can change the limit with `maxSteps` in TypeScript and `max_steps` in Python. It is any whole number from 1 up:

```text
genuiSvgToSvg(template, { maxSteps: 8_000_000 })
genui_svg_to_svg(template, max_steps=8_000_000)
```

This is how long the slowest drawing we know took on a desktop computer. It was made to be slow. A real one takes about half as long for the same number of steps, or less. The time doesn't always grow with the limit, because some drawings reach the limit on size first.

| `maxSteps` | TypeScript | Python |
| --- | --- | --- |
| 8,000,000 | 1 second | 25 seconds |
| 30,000,000 | 4 seconds | 50 seconds |
| 85,000,000, when left out | 10 seconds | almost 2 minutes |
| 170,000,000 | 15 seconds | 3 and a half minutes |

A whole answer can take twice as long: about 20 seconds in TypeScript and about 4 and a half minutes in Python when the limit is left out. With 8,000,000, the slowest answers took 3 seconds in TypeScript and a little over a minute in Python. They repeat a very long expression, or make long lists, which depends less on the steps.

- **Lower it** when the drawings come from strangers, or when a web page or a server must answer quickly.
- **Raise it** when a drawing you want to see is refused with `too-much-work` and the message names this setting. There is no "no limit", since a drawing can go on without end, but the number may be as large as you like.

## The finished SVG

The last step turns the markup into an SVG file of its own:

- JSX's names become SVG's: `strokeWidth` is written `stroke-width`, `className` is written `class`, and `tabIndex` is written `tabindex`.
- HTML's named characters, such as `&deg;`, become the character itself, and what XML doesn't allow is escaped or left out.
- An event's name in quotes is written in lowercase, as SVG has it: `onClick="…"` becomes `onclick="…"`.
- A `<` that opens no tag, as in `a < b`, is text. The dashes in a comment are spaced out where XML forbids them.
- An attribute is left out when XML can't read its name, or when its prefix is declared nowhere in the file. `xlink`, `xml`, and a few more are known without a declaration. Names may use the letters of any script, as in `data-étiquette`. Some XML readers, such as Python's and .NET's, follow an older edition of XML and refuse a name with an emoji or a letter of some rare scripts.
- Space in a tag becomes an ordinary space where XML doesn't take it for space, such as a no-break space. In text and in values it stays.
- An attribute given twice is kept once, with the last value. One without a value gets `"true"`.
- The root `<svg>` gets a namespace, a color, and a font if it has none, and loses a width or height in percent.

Everything else stays as it was, and nothing is removed because it could be harmful: **the result is not sanitized,** because the library gives what ChatGPT wrote. Tags that don't match each other aren't repaired, and neither is a tag whose own name has an undeclared prefix, or a prefix that is declared only in another part of the file. An XML reader refuses such a file.
