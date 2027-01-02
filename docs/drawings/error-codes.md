# Error codes

[<kbd>← Previous: What is refused</kbd>](what-is-refused.md) [<kbd>All pages</kbd>](../drawings.md#the-pages) [<kbd>Next: Limits →</kbd>](limits.md)

When a drawing is refused, the `ExprError` you get has a `code`, which is one of these. A program should go by the code and not by the message, which is written for people and can change. The [test cases](../../cases/README.md) name a refusal by its code, too.

**For two of them, you can often get the picture after all:**

- `unknown-name`: give the library [the whole answer](names-from-outside.md) instead of the drawing alone.
- `too-much-work`: [raise the limit](how-long.md), if the message names that setting.

For the others, [please report the drawing](../../SUPPORT.md) if ChatGPT showed it and the library doesn't.

## All codes

| Code | The drawing was refused because |
| --- | --- |
| `too-much-work` | it spent the budget's steps or size |
| `too-large` | the markup or the answer passed its length cap |
| `too-deep` | brackets, calls, blocks, definitions, or lists given to `JSON.stringify` are nested too deeply |
| `unknown-name` | it uses a name that nothing defines |
| `blocked` | it reaches for a property or function that is never allowed, or changes a value that is not its own |
| `unsupported-property` | it uses a method or property that the library doesn't know, such as `splice` |
| `syntax` | the expression is not in the supported language |
| `bad-escape` | a text holds an escape that isn't right, such as `\u12`, `\x4` or `\1` |
| `bad-type` | a value is the wrong kind for what is done with it |
| `bad-template` | a loop or condition is unclosed, misplaced, or written in a way the library can't follow, a value in a tag has no name, or a drawing never ends |
| `native-error` | JavaScript itself would stop with an error there, such as for a change to a constant |

---

[<kbd>← Previous: What is refused</kbd>](what-is-refused.md) [<kbd>All pages</kbd>](../drawings.md#the-pages) [<kbd>Next: Limits →</kbd>](limits.md)
