# Functions with statements

[<kbd>← Previous: Expressions</kbd>](expressions.md) [<kbd>All pages</kbd>](../drawings.md#the-pages) [<kbd>Next: What is refused →</kbd>](what-is-refused.md)

Some pictures need more than a formula. To add up a list or to follow a curve point by point, ChatGPT writes a small function with several steps. This one goes through three numbers, adds them up, and shows 6:

```text
{(() => { let sum = 0; for (const n of [1, 2, 3]) sum += n; return sum })()}
```

## What works

These statements work: `const`, `let`, and `function`; `if` and `else`; `for (…; …; …)`, `for (… of …)`, and `while`, with `break` and `continue`; and `return`. So do `=`, `+=`, `-=`, `*=`, `/=`, `%=`, `**=`, `++`, `--`, and `delete` for a property.

## What a function may change

A function can change its own variables, and arrays and objects that were made while the same value was being worked out. It can't change a value that something else sees too, such as one from a `{@body}` line, from a loop's list, or from the caller. That would change another part of the picture, or the next picture, without any warning, so it's refused.

---

[<kbd>← Previous: Expressions</kbd>](expressions.md) [<kbd>All pages</kbd>](../drawings.md#the-pages) [<kbd>Next: What is refused →</kbd>](what-is-refused.md)
