# How ChatGPT's drawings differ from SVG

SVG describes a finished picture. Every circle, line and word is written out, with its exact place and color. A clock face needs sixty lines of markup for its sixty minute marks.

ChatGPT writes instructions for making the picture. For the same clock it writes one mark, and says to repeat it sixty times, a little further round each time. SVG has no way to say that in its markup.

This page shows the differences with examples, and says why ChatGPT draws this way and how we found out. For the exact list of what the library understands, see [What a drawing may hold](drawings.md).

## Contents

- [Four examples](#four-examples)
    - [Repeating](#repeating)
    - [Choosing](#choosing)
    - [Calculating](#calculating)
    - [Names](#names)
    - [What else there is](#what-else-there-is)
- [Why ChatGPT writes them this way](#why-chatgpt-writes-them-this-way)
- [How we know the format](#how-we-know-the-format)
- [What there is to read](#what-there-is-to-read)

## Four examples

These are only four of many. In each table, the left column is what ChatGPT writes, and the middle one is what this library makes of it, without the extra blank lines.

### Repeating

ChatGPT writes one circle and a list of places. SVG needs every circle written out.

<table>
<tr><th width="36%">ChatGPT writes</th><th width="36%">The same in SVG</th><th width="28%">What happens</th></tr>
<tr>
<td valign="top">

```text
{#each [10, 30, 50] as x}
  <circle cx={x} cy="20" r="6" />
{/each}
```

</td>
<td valign="top">

```xml
<circle cx="10" cy="20" r="6" />
<circle cx="30" cy="20" r="6" />
<circle cx="50" cy="20" r="6" />
```

</td>
<td valign="top">

The list has three numbers, so the circle is drawn three times. Each time, `x` is the next number.

</td>
</tr>
</table>

### Choosing

ChatGPT writes two possibilities and a rule for picking **one** of them. SVG holds only the one that was picked. This example does it for two temperatures, so it picks twice:

<table>
<tr><th width="36%">ChatGPT writes</th><th width="36%">The same in SVG</th><th width="28%">What happens</th></tr>
<tr>
<td valign="top">

```text
{#each [12, 35] as temp}
  {#if temp > 30}
    <text x="10" y={temp}>warm</text>
  {:else}
    <text x="10" y={temp}>cold</text>
  {/if}
{/each}
```

</td>
<td valign="top">

```xml
<text x="10" y="12">cold</text>
<text x="10" y="35">warm</text>
```

</td>
<td valign="top">

**First, `temp` is 12.** That isn't more than 30, so only the line after `{:else}` is used: *cold*.

**Then `temp` is 35.** That is more than 30, so only the line after `{#if}` is used: *warm*.

</td>
</tr>
</table>

### Calculating

ChatGPT writes the formula, here for the two bars of a chart. SVG needs the answer.

<table>
<tr><th width="36%">ChatGPT writes</th><th width="36%">The same in SVG</th><th width="28%">What happens</th></tr>
<tr>
<td valign="top">

```text
{#each [30, 80] as value, i}
  <rect x={i * 30} width="20"
    y={200 - value * 2}
    height={value * 2} />
{/each}
```

</td>
<td valign="top">

```xml
<rect x="0" width="20"
  y="140"
  height="60" />
<rect x="30" width="20"
  y="40"
  height="160" />
```

</td>
<td valign="top">

`value` is 30 and then 80, and `i` counts the rounds: 0 and then 1.

In the first round, the height is 30 * 2 = 60, and the bar begins at 200 - 60 = 140.

</td>
</tr>
</table>

### Names

Some names are nearly the same, but SVG doesn't know ChatGPT's way of writing them, and ignores them.

<table>
<tr><th width="36%">ChatGPT writes</th><th width="36%">The same in SVG</th><th width="28%">What happens</th></tr>
<tr>
<td valign="top">

```text
<path d="M10 10 H90" stroke="black"
  strokeWidth="4"
  strokeLinecap="round" />
```

</td>
<td valign="top">

```xml
<path d="M10 10 H90" stroke="black"
  stroke-width="4"
  stroke-linecap="round" />
```

</td>
<td valign="top">

`strokeWidth` is how a program writes the name, and `stroke-width` is how SVG does.

</td>
</tr>
</table>

### What else there is

ChatGPT also writes styles as JavaScript objects, calls functions such as `Math.sin`, builds text out of pieces, and uses HTML's names for characters, such as `&deg;`. For harder pictures it writes small functions of its own, with variables and loops.

Often it works out its numbers first and draws afterwards. Then the drawing uses names that are defined elsewhere in the answer, outside the `<svg>`. [Names from outside the drawing](drawings/names-from-outside.md) has an example.

If you write web pages, you may recognize the parts. The calculations are JavaScript, the names come from JSX, the notation React uses, and the `{#each}` and `{#if}` blocks look like Svelte's.

A program that reads SVG knows none of this, and stops at the first brace it can't make sense of. [Our gallery](gallery.md) holds 165 real ChatGPT drawings, from a clock face and a flow chart to a periodic table and a peacock in stained glass. An ordinary XML reader, which is what opens an SVG file, refuses almost all of them as ChatGPT wrote them. The library turns every one into a picture.

## Why ChatGPT writes them this way

In October 2026 ChatGPT began to put diagrams, charts and controls into its answers, which OpenAI calls Intelligent UI. In [How we built Intelligent UI in ChatGPT](https://openai.com/index/how-we-built-intelligent-ui/), OpenAI explains why the answers use a format of its own, a mix of Markdown, JSX and JavaScript, and not plain HTML:

- **It takes fewer tokens.** A model writes its answer one token at a time, so more text takes longer. HTML needs a lot of text to describe even something small.
- **It can be shown while it's being written,** so you see the first part before the last one is there.
- **The model already knows the languages it's made of,** from its training.

OpenAI's article is about the format as a whole, and doesn't say how the drawings in it are written. But the drawings show the first reason best. All 165 in the gallery together are about 514,000 characters as ChatGPT wrote them, and about 7.9 million as finished SVG. [How much longer the finished SVGs are](how-much-longer.md) has the numbers for each.

## How we know the format

**The library is reverse engineered, because there is no official documentation that we could find.** OpenAI has written about Intelligent UI, but as of December 2026 we haven't found a page of theirs that says how the drawings are written. The only detailed description we've come across is from another company, and we can't tell how well it matches what ChatGPT does. So we worked the format out from the drawings themselves:

1. **The code is in the chat.** A chat's own data holds the drawing just as ChatGPT wrote it, so anyone can read theirs.
2. **Most of it is borrowed from languages that are documented.** Once you see that the calculations are JavaScript and the blocks work like Svelte's, their documentation says what each part should do. We check the calculations against real JavaScript.
3. **We don't guess the rest.** When a calculation or a block holds something we haven't seen, the library refuses the drawing, instead of giving you a picture that may be wrong.

We've also checked the library against that other company's description. It showed us something we had missed: a drawing can use a name that ChatGPT defines elsewhere in its answer, outside the drawing itself. The library now finds these names when you [give it the whole answer](drawings/names-from-outside.md). That turned out to matter a lot. Of the 302 pictures in the gallery, 254 can't be drawn from their `<svg>` alone.

**So the library should handle most drawings, but maybe not all.** What gives us confidence is the number of tests, which [How it's tested](how-its-tested.md) describes. But no number of tests can show that we've seen everything ChatGPT can write. There can be rare cases that we don't know about, and OpenAI can change the format without telling anyone. If a drawing is refused or comes out wrong, [please report it](../SUPPORT.md): it can become the next test case.

## What there is to read

| From | What you'll find |
| --- | --- |
| OpenAI | [Intelligent UI in ChatGPT](https://help.openai.com/en/articles/20001598-intelligent-ui-in-chatgpt): the help page. What it does, who has it, and how to get fewer visuals. |
| OpenAI | [GPT-6 and Intelligent UI for everyone](https://openai.com/index/gpt-6-for-everyone/): the announcement, with examples. |
| OpenAI | [How we built Intelligent UI in ChatGPT](https://openai.com/index/how-we-built-intelligent-ui/): why the format is a mix of Markdown, JSX and JavaScript, and how ChatGPT runs it. |
| This library | [What a drawing may hold](drawings.md): every part of a drawing that we've seen and support. |

The languages the format borrows from have good documentation of their own: [SVG](https://developer.mozilla.org/en-US/docs/Web/SVG) at MDN, [JSX](https://react.dev/learn/writing-markup-with-jsx) at React, and [`{#each}`](https://svelte.dev/docs/svelte/each) at Svelte. ChatGPT's drawings aren't exactly any of them.
