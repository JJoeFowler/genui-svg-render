# Where the drawings come from

[<kbd>← Previous: Files and runners</kbd>](files.md) [<kbd>All pages</kbd>](../../cases/README.md#the-pages) [<kbd>Next: Where the expected results come from →</kbd>](expected-results.md)

Most of the cases that hold a whole drawing weren't made up for the tests. They come from two places: ChatGPT itself, and the tests of another SVG project.

## Drawings ChatGPT made

In the folder [cases/](../../cases/README.md), `drawings/corpus.jsonl` holds 15 drawings ChatGPT made, beside a few that were written to do harm. `gallery/` holds 150 more requests, from a bridge rectifier to a comic, which ChatGPT answered with 287 pictures. They were drawn for this repository, and each `*.genui` file is what ChatGPT wrote, with the definitions and loops its drawings use. All are unchanged but two: `world-time-zones` and `daylight-through-the-year` show another place than ChatGPT's own, and the gallery says so. A file that is a single drawing and needs nothing from outside it is a `drawing` case. The other 128 are `answer` cases.

They show that the library handles what ChatGPT really writes, and some of them are the most work of any real drawing we know. The heaviest is `celestial-engine`, with about 16,700,000 steps and a size of 4,500,000. The usual limit on steps is five times that. None of this is in the published packages.

The [picture gallery](../gallery.md) shows them all, sorted by subject. Its pages are written by `tools/gallery/make_gallery.py` from the list `docs/gallery/drawings.json`. After adding one of ChatGPT's drawings to `gallery/`, add a line for it to that list and run the script; its first lines say how. A test fails when one is missing.

## SVG files from other projects

`suites/resvg/` holds 119 SVG files from the tests of [resvg](https://github.com/linebender/resvg), unchanged, at commit `d08bae066591076d8a77abf5b834ad19b91ea9c2`. Each shows one feature of SVG, and its path is the one it has under `crates/resvg/tests/tests/` there. They are used under the MIT License. Its two notices are beside them, because resvg took many of the files from [resvg-test-suite](https://github.com/linebender/resvg-test-suite). None of this is in the published packages.

115 of the files are used twice: as they are, and rewritten as a drawing with JSX names, expressions, and blocks, in `suites/resvg-drawings/`. Both must give the same result, in `suites/resvg-expected/`. The other four have CSS rules in braces, which a drawing cannot have outside CDATA, so they are used once, and must be refused.

`typescript/scripts/suite-cases.js` writes these cases from the original files. A separate test, `tools/cases/tests/test_expected_svg.py`, reads every expected SVG with another XML parser and checks that it means the same as the original.

---

[<kbd>← Previous: Files and runners</kbd>](files.md) [<kbd>All pages</kbd>](../../cases/README.md#the-pages) [<kbd>Next: Where the expected results come from →</kbd>](expected-results.md)
