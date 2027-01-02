# The template

[<kbd>All pages</kbd>](../drawings.md#the-pages) [<kbd>Next: Names from outside the drawing →</kbd>](names-from-outside.md)

A template is SVG with four additions: names for values, loops, conditions, and values in braces. This small bar chart uses all four:

```text
<svg viewBox="0 0 90 70">
  {@body const heights = [40, 65, 30]}
  {#each heights as height, i}
    {#if height > 35}
      <rect x={i * 30} y={70 - height} width="20" height={height}/>
    {/if}
  {/each}
</svg>
```

Read it from the top. The first line inside gives a list of three numbers the name `heights`. The loop goes through the list, one number at a time. The condition lets only numbers above 35 pass, so the third one draws nothing. And each pair of braces works out a place or a size. What's left in the finished SVG is two bars:

```xml
<rect x="0" y="30" width="20" height="40"/>
<rect x="30" y="5" width="20" height="65"/>
```

## Everything a template can have

| Written | What it does |
| --- | --- |
| `{x + 1}` | Shows the value as text. Null, undefined, and false show nothing; an array shows its items one after another; an object is refused. A function shows nothing. |
| `cx={x}` | Sets an attribute. An attribute whose value is null, undefined, false, or a function is left out. A list of fonts is joined with commas. |
| `class="a {b}"` | Puts a value inside a longer one. |
| `style={{strokeWidth: 2}}` | Becomes `style="stroke-width:2"`. A number gets `px` where React would add it, and a list is joined with commas. A style without a value is left out. A custom property such as `--myScale` stays as it is written. |
| `{#each list as item, i (key)} … {/each}` | Repeats what is inside for each item of an array or text, or for `{length: 5}`. The index and the key are optional, and the key is ignored. The item can be a pattern, such as `{x, y}` or `[name, value]`. An `{:else}` for an empty list is refused. |
| `{#if a} … {:else if b} … {:else} … {/if}` | Shows the first part whose condition holds. A part after `{:else}` is refused, and so is one that isn't written like these, such as `{:elseif b}`. |
| `{@body const name = value}` | Gives a value a name, for everything beside it and inside it. [More about such names](names-from-outside.md). |
| `<> … </>` | Groups what is inside. The two tags are left out. |
| `onClick={…}`, `onclick={…}` | An event handler is left out, and what is in it is never run, because a picture has nobody who clicks. One written in quotes, as in `onclick="…"`, is markup and stays. |
| `{/* … */}` | A comment, which shows nothing. `<!-- … -->` stays in the SVG. |

## What isn't part of it

Inside a drawing, any other block, such as `{#key}` or `{#await}`, is refused. So is any name that nothing defines, such as a function of the page's own in `className={cn(1)}`. Tags aren't checked: a React component such as `<Arrow/>` is copied like any other tag, and shows nothing.

A value in a tag needs a name in front of it. `<circle {cx}/>` and `<circle {...props}/>` are refused, because the drawing would lose them without any warning.

---

[<kbd>All pages</kbd>](../drawings.md#the-pages) [<kbd>Next: Names from outside the drawing →</kbd>](names-from-outside.md)
