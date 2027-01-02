# Drawings from other sources

[<kbd>← Previous: The finished SVG</kbd>](finished-svg.md) [<kbd>All pages</kbd>](../drawings.md#the-pages)

This library is made for the drawings that ChatGPT makes in your own chats, and a drawing is as trustworthy as the source it comes from. The library can't tell who wrote one. If your program also takes drawings from people or places you don't know, this is good to know:

- **The output is not sanitized, on purpose.** The library gives back what is in the drawing, so a `<script>`, an `onload` attribute or a link to another host is still in the SVG. Show the result in an `<img>` element or as a drawn picture, where none of that runs or loads. That's a good habit for any SVG. Sanitize it first if you have to put it into a page's HTML.
- **The limit counts work, not seconds or memory.** It's high, so that elaborate drawings are drawn, and a drawing made to be slow can use all of it. Set [`maxSteps` in TypeScript or `max_steps` in Python](how-long.md) lower for drawings from strangers, and run them where they can be stopped after a while, such as in a worker or in a process of their own.
- **A small SVG can stand for billions of shapes.** Nested `<use>` copies, patterns, masks, clips, and markers multiply when they are drawn, and the library does not count them. Count them, or draw with a timeout, before giving the result to a browser.
- **Catch `ExprError`,** and keep ChatGPT's code when a drawing can't be converted.
- **Don't let strangers choose `ink` and `font`,** the two options for the picture's color and font. They're escaped, so they can't break out of their attribute, but a `url(…)` in one can still load something from another host.

[The security policy](../../SECURITY.md#what-this-project-promises) says what the library itself promises, whatever a drawing holds.

---

[<kbd>← Previous: The finished SVG</kbd>](finished-svg.md) [<kbd>All pages</kbd>](../drawings.md#the-pages)
