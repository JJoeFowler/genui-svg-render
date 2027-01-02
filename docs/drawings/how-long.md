# How long a drawing may take

[<kbd>← Previous: Limits</kbd>](limits.md) [<kbd>All pages</kbd>](../drawings.md#the-pages) [<kbd>Next: The finished SVG →</kbd>](finished-svg.md)

We do our best to reproduce what ChatGPT showed. Its drawings can be wonderfully elaborate, and some work out thousands of points, one by one. So the limit on their work is high on purpose. An export can take a moment longer, and you get the picture you saw.

The limit is five times what the heaviest real drawing we know needs. That is [`celestial-engine`](../../cases/gallery/celestial-engine.genui), one of the shared cases, with about 16,700,000 steps and a size of 4,500,000. Most drawings need less than a hundredth of the limit and are done in a moment.

## Changing the limit

A caller can change the limit with `maxSteps` in TypeScript and `max_steps` in Python. It is any whole number from 1 to 9,007,199,254,740,991 (2^53 - 1), the largest up to which JavaScript can count one by one:

```text
genuiSvgToSvg(template, { maxSteps: 8_000_000 })
genui_svg_to_svg(template, max_steps=8_000_000)
```

## Times we measured

This is how long the slowest drawing we know took on one desktop computer. These are measured times and no promise: another computer, or one that is busy, takes longer. The drawing was made to be slow. A real one takes about half as long for the same number of steps, or less. The time doesn't always grow with the limit, because some drawings reach the limit on size first.

| `maxSteps` | TypeScript | Python |
| --- | --- | --- |
| 8,000,000 | 1 second | 25 seconds |
| 30,000,000 | 4 seconds | 50 seconds |
| 85,000,000, when left out | 10 seconds | almost 2 minutes |
| 170,000,000 | 15 seconds | 3 and a half minutes |

A whole answer can take two to three times as long: about 20 seconds in TypeScript and about 4 and a half minutes in Python when the limit is left out. With 8,000,000, the slowest answers took 3 seconds in TypeScript and a little over a minute in Python. They repeat a very long expression, or make long lists, which depends less on the steps.

## Which number to choose

- **Lower it** when the drawings come from strangers, or when a web page or a server must answer quickly, for example to 8,000,000.
- **Raise it** when a drawing you want to see is refused with `too-much-work` and the message names this setting, for example to 200,000,000. There is no "no limit", since a drawing can go on without end.

---

[<kbd>← Previous: Limits</kbd>](limits.md) [<kbd>All pages</kbd>](../drawings.md#the-pages) [<kbd>Next: The finished SVG →</kbd>](finished-svg.md)
