# Files and runners

[<kbd>← Previous: Values JSON can't hold</kbd>](values.md) [<kbd>All pages</kbd>](../../cases/README.md#the-pages) [<kbd>Next: Where the drawings come from →</kbd>](drawings.md)

This is for you if you write a runner, the program that reads the cases and tries each one.

## The files

Each `*.jsonl` file in [cases/](../../cases/README.md) holds one case per line, as a JSON object, with no blank lines. A case's markup or expected SVG can instead be in a `*.genui` or `*.svg` file beside it. Those two kinds of file are stored byte for byte.

A runner reads every file in that folder except its `README.md` and the `LICENSE-*` files under `suites/`. It must fail, and not skip, on an unknown field, a repeated name, a `*.jsonl` file with no cases, a `*.genui` or `*.svg` file no case names, and any other kind of file.

## Limits for every case

- A refusal must come within 20 seconds in TypeScript and 30 in Python. On a desktop computer the slowest takes under two seconds in TypeScript, but the computers that run the checks on GitHub are slower. With the usual limit on steps a drawing may take longer than that, so a case that would use it all up sets a lower one.
- The cases must leave the language's built-in objects unchanged.

---

[<kbd>← Previous: Values JSON can't hold</kbd>](values.md) [<kbd>All pages</kbd>](../../cases/README.md#the-pages) [<kbd>Next: Where the drawings come from →</kbd>](drawings.md)
