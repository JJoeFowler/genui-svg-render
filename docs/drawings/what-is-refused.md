# What is refused

[<kbd>← Previous: Functions with statements</kbd>](functions.md) [<kbd>All pages</kbd>](../drawings.md#the-pages) [<kbd>Next: Error codes →</kbd>](error-codes.md)

Was your drawing refused, and the message names something you don't understand? Look for it here. Nearly all of these are JavaScript, and are refused all the same: we add what ChatGPT's drawings use, and not the whole language. The list isn't complete. If [Expressions](expressions.md) and [Functions with statements](functions.md) don't name something, expect it to be refused.

- **Methods:** `splice`, `unshift`, `reduceRight`, `findLast`, `match`, `localeCompare`, `concat` on a text, `JSON.parse`, and `toLocaleString` with options or for another language.
- **`new`,** except `new Set(…)`. That includes `new Array(5)`, `Date`, `Map`, and `Intl`. `Array(5).fill(0)` works.
- **Statements:** `var`, `switch`, `do`, `for (… in …)`, `try`, `throw`, labels, classes, and `async`.
- **Assigning to a pattern,** as in `[a, b] = [b, a]`. `const [a, b] = list` works.
- **Changing what isn't the function's own,** as [Functions with statements](functions.md) describes, and the properties `__proto__`, `constructor`, and `prototype` anywhere.
- **A function as text,** such as `String(f)` or `[f].join()`, and its `length` and `name`. The text would be this library's own code.
- **Objects** with a computed key, a method written `name() { … }`, or a pattern such as `{a, ...rest}`. `[a, ...rest]` works.
- **Operators:** `~`, `<<`, `>>`, `in`, `instanceof`, `void`, `??=`, `||=`, `&&=`, a comma between two expressions, and an assignment outside a function with a body.
- **Newer parts of `Math`,** such as `Math.f16round`, even where the JavaScript engine has them.
- **Other literals:** regular expressions, `10n`, `1_000`, `0b11`, a number that starts with an extra zero, such as `010`, and an escape such as `\1` or `\01`. `\0` works.
- **Mistakes that JavaScript refuses too,** such as a text that runs on to the next line without its closing quote, or a word JavaScript keeps for itself, such as `class`, as a name.
- **Markup inside an expression,** such as `{ok && <circle/>}`. Use `{#if ok}`.

---

[<kbd>← Previous: Functions with statements</kbd>](functions.md) [<kbd>All pages</kbd>](../drawings.md#the-pages) [<kbd>Next: Error codes →</kbd>](error-codes.md)
