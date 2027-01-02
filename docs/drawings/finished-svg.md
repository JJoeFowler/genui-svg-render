# The finished SVG

[<kbd>← Previous: How long a drawing may take</kbd>](how-long.md) [<kbd>All pages</kbd>](../drawings.md#the-pages) [<kbd>Next: Drawings from other sources →</kbd>](from-other-sources.md)

ChatGPT's page knows how to read its own way of writing. A separate SVG file has to follow the rules of XML, and can't rely on anything around it. So the last step tidies the drawing up, and you don't have to do anything for it:

- JSX's names become SVG's: `strokeWidth` is written `stroke-width`, `className` is written `class`, and `tabIndex` is written `tabindex`.
- HTML's named characters, such as `&deg;`, become the character itself, and what XML doesn't allow is escaped or left out.
- The root `<svg>` gets a namespace, a color, and a font if it has none, and loses a width or height in percent.

## What stays as it was

Apart from a few smaller repairs, listed below, everything else stays as ChatGPT wrote it. Nothing is removed because it could be harmful: **the result is not sanitized,** because the library gives what ChatGPT wrote. Tags that don't match each other aren't repaired, and an XML reader refuses such a file.

<details>
<summary><b>The smaller repairs, and what isn't repaired</b></summary>

- An event's name in quotes is written in lowercase, as SVG has it: `onClick="…"` becomes `onclick="…"`.
- A `<` that opens no tag, as in `a < b`, is text. The dashes in a comment are spaced out where XML forbids them.
- An attribute is left out when XML can't read its name, or when its prefix is declared nowhere in the file. `xlink`, `xml`, and a few more are known without a declaration. Names may use the letters of any script, as in `data-étiquette`. Some XML readers, such as Python's and .NET's, follow an older edition of XML and refuse a name with an emoji or a letter of some rare scripts.
- Space in a tag becomes an ordinary space where XML doesn't take it for space, such as a no-break space. In text and in values it stays.
- An attribute given twice is kept once, with the last value. One without a value gets `"true"`.
- A tag isn't repaired when its own name has an undeclared prefix, or one that is declared only in another part of the file. An XML reader refuses that file, too.

</details>

---

[<kbd>← Previous: How long a drawing may take</kbd>](how-long.md) [<kbd>All pages</kbd>](../drawings.md#the-pages) [<kbd>Next: Drawings from other sources →</kbd>](from-other-sources.md)
