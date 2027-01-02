# Which drawings are found

[<kbd>← Previous: Names from outside the drawing</kbd>](names-from-outside.md) [<kbd>All pages</kbd>](../drawings.md#the-pages) [<kbd>Next: Expressions →</kbd>](expressions.md)

When you give the library [a whole answer](names-from-outside.md#give-the-whole-answer), it has to find the drawings in it. Most answers are simple, and every drawing is found. This page is for the rest: a drawing is missing from the list, or it was refused although the drawing itself looks fine.

## Examples are left out

An answer can explain how to write SVG, and show a drawing's code for you to read. That's an example and not a picture, so the library leaves it out. It takes a drawing for an example when it stands in:

- a code block, or `inline code`;
- an HTML comment, between `<!--` and `-->`;
- a text that the page uses for something else, such as the title in `<Card title="<svg>…</svg>">`.

Ordinary sentences are almost always safe. An apostrophe, a quote, a `<` or a `{` in one means nothing by itself. Neither does a `<!--` without its `-->`, so one stray mark doesn't cost you every drawing after it.

## Conditions that can't be followed

Sometimes ChatGPT writes two drawings and a condition that picks one of them. An ordinary `{#if}` with its `{:else}` is no problem: you get the drawing it picks. But if the library can't follow a condition, it can't know which drawing you saw. Showing them all could be a wrong picture, so it refuses them, with the code `bad-template`.

That happens when:

- **the condition has a part that we don't know,** such as `{:elseif b}`, which should be `{:else if b}`;
- **one of its tags has a mistake,** such as the space in `{# if a}`, or never closes;
- **it's written the way JSX does it,** right beside the drawing: `{a ? (<svg>…</svg>) : (<svg>…</svg>)}`.

The same goes for a loop with an `{:else}`, and for `{#await}`.

## Answers that were cut off

If an answer stops in the middle of a drawing, its `</svg>` is missing. That drawing is refused with `bad-template`, too.

## The exact rules

You only need these if a drawing of yours isn't treated as you expect, or if you work on the library.

<details>
<summary><b>Code blocks and inline code</b></summary>

A drawing in a code block, in inline code, or in an HTML comment is an example and not a drawing, so it's left out. Code blocks and inline code are found as [CommonMark](https://spec.commonmark.org/0.31.2/) describes them, also in lists and quotations: a block ends with the list item or quotation it stands in, and inline code with its paragraph. Where CommonMark's words can be read in two ways, what GitHub and the usual Markdown programs show counts: a line `2. <svg>…</svg>` right after the quotation `> text` starts a list there, so the drawing isn't part of inline code that the quotation left open. Two things differ. Text that is code only because it's indented by four columns or more is not left out, because parts of the page are often indented that far. And a code block right after a tag of the page counts, though CommonMark sees none there. Nothing else of Markdown is read, so an `<svg>` after a backslash, as in `\<svg>`, or in the title of a link is taken for a drawing.

</details>

<details>
<summary><b>Texts, tags and braces</b></summary>

A drawing in a text of the page is left out, too, because the page shows its source or uses it for something else: in the quotes of an attribute, as in `<Card title="<svg>…</svg>">`, and in a text, template literal, regular expression, or comment inside braces, as in `{"<svg>…</svg>"}`. A drawing that is itself a value, as in `<Card icon={<svg>…</svg>}>`, counts, and so does one in the text of `{@html "…"}`. In an ordinary sentence, apostrophes, quotes, `<`, and `{` mean nothing: a tag or brace counts only when all of it, up to its end, can be read as one. Where that isn't clear, the drawing is shown. So a mistake in a tag counts for the whole tag: when an attribute of it can't be read, a drawing in the text of an earlier one is drawn. And a sentence that happens to be right code can hide a drawing: in `Type '{' <svg>…</svg> and '}' after it.` on one line, the brace holds a text.

</details>

<details>
<summary><b>Conditions and loops around a drawing</b></summary>

Some conditions around a drawing can't be followed. Showing its drawings all the same could give a wrong picture, such as two that exclude each other side by side. So they are refused with `bad-template`:

- the drawings of an `{#if}` with a branch that isn't known, or with one after `{:else}`, the drawings of an `{#each}` with an `{:else}`, and those of an `{#await}`. In an open block, whatever can only be meant as a branch counts as one: a colon with a word, a number or nothing after it, such as `{:elseif b}`, `{:otherwise}` or `{:}`, and `else`, `elseif`, `elsif` or `elif` as a whole word, such as `{else}`, `{elsif b}`, `{@else}` or `{/else}`. An expression such as `{elsewhere}` and a sign such as `{:)}` don't. Outside any block such a word is only text, and a drawing in its braces is drawn;
- the drawings of a block with a tag that never closes. For a branch, as in `{#if a}…{:else it's}…{/if}`, where the apostrophe starts a text without an end, these are all drawings of the block. An opening tag such as `{#if it's false}` refuses what stands between it and its `{/if}`. When no such end comes, and it isn't in another block, it's a word in a sentence and costs nothing, as in "Svelte has {#if for this";
- the drawings of a block with a tag that is nearly right, and so is refused inside a drawing, too:
  - space after the `#` or `/`, as in `{# if a}…{/if}` or `{#if a}…{/ if}`;
  - a comment before its word, as in `{: /* note */ else}`;
  - anything after the word of its end, as in `{/if note}`.

  Without an end, `{# if a}` is a word in a sentence like the one above. When it isn't certain where the brace of such an end closes, as in `{/if it's}`, the block stays open until an end that is right, and the drawings up to there are refused, too. If that end never comes, an opening tag with a mistake is a word in a sentence here as well. An end that closes nothing is text. A definition around the drawings is read even with space after its `@` or a comment before its word;
- a drawing that stands directly in a condition as JSX writes it: `{a ? (<svg>…</svg>) : (<svg>…</svg>)}` or `{a && (<svg>…</svg>)}`. This counts only when the brace closes and the condition stands right beside the drawing, with nothing but comments and parentheses between, so a stray `{` in a sentence costs nobody a picture. A condition around a larger piece of the page that holds a drawing, such as `{a && (<div><svg>…</svg></div>)}`, one that decides what a function returns, such as `if (a) return <svg>…</svg>`, and a loop such as `{list.map(x => (<svg>…</svg>))}` aren't recognized: each drawing is shown once. Neither is a condition with something else beside the drawing, such as a type in `{a && <svg>…</svg> as any}` or a comma in `{a && (b, <svg>…</svg>)}`, and one can be missed when a tag that never closes stands before the drawing in the same braces.

</details>

---

[<kbd>← Previous: Names from outside the drawing</kbd>](names-from-outside.md) [<kbd>All pages</kbd>](../drawings.md#the-pages) [<kbd>Next: Expressions →</kbd>](expressions.md)
