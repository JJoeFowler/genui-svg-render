# Names from outside the drawing

[<kbd>← Previous: The template</kbd>](template.md) [<kbd>All pages</kbd>](../drawings.md#the-pages) [<kbd>Next: Which drawings are found →</kbd>](which-drawings.md)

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

## Give the whole answer

**This is the easy way.** Hand the answer's whole text to `drawingsInAnswer` in TypeScript or `drawings_in_answer` in Python. You get back every drawing in it, in order. Each comes with its place in the text, and with its SVG or the reason it was refused. One that fails doesn't stop the others.

Around a drawing, the library reads three things:

- **Definitions,** such as the `heights` above. A mistake in one of them refuses only the drawings that use it.
- **Sliders and choices.** ChatGPT writes them as `{@body const [value, setValue] = DIL.useState(first)}`. The picture shows the first value, as the page does before anybody touches it.
- **Loops and conditions around the drawing,** written as `{#each}` and `{#if}`. A drawing inside such a loop gives one SVG for every round. One that its `{#if}` doesn't show isn't in the list.

It passes over the rest of the page, such as cards and buttons. [Which drawings are found](which-drawings.md) says when a drawing is refused or left out.

## Give the values yourself

Use the option `scope` when your program knows the values. For the drawing above, that is `genuiSvgToSvg(drawing, { scope: { heights: [40, 65, 30] } })` in TypeScript, or `genui_svg_to_svg(drawing, scope={"heights": [40, 65, 30]})` in Python. A drawing can read them but not change them. Where the answer or the drawing defines the same name itself, its own definition counts.

A name that stands for something only ChatGPT has, such as a search result's price, stays unknown, and the drawing is refused.

<details>
<summary><b>The exact rules for definitions</b></summary>

- `{@body const …}` and `{@module const …}`, also with `function name(…) { … }` or without the word `body`. A definition can use others, before or after it. It sees the names where it's written, as in JavaScript: a drawing with a `scale` of its own changes nothing for a definition outside that uses the answer's `scale`. It's worked out when a drawing first needs it, so a mistake in one refuses only the drawings that use it.
- A name that is defined again. ChatGPT does that for its next drawing, although JavaScript refuses it. The definitions count from the top to the bottom: a name means the last definition before the place where it's used, or the first one after it when there is none before. A definition is such a place too, and a function in it keeps what it saw there. The same holds for definitions inside a drawing and inside an `{#each}` or an `{#if}`. What a block defines counts only in that block.
- For a slider or a choice, the setter does nothing. `DIL.useMemo(() => value, […])` gives its value.
- All drawings that come from one loop have the same place in the text.

</details>

---

[<kbd>← Previous: The template</kbd>](template.md) [<kbd>All pages</kbd>](../drawings.md#the-pages) [<kbd>Next: Which drawings are found →</kbd>](which-drawings.md)
