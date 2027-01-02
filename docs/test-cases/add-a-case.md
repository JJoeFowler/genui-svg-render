# Add a case

[<kbd>All pages</kbd>](../../cases/README.md#the-pages) [<kbd>Next: The format of a case →</kbd>](format.md)

Did a drawing come out wrong? Then a test case is the best way to have it fixed for good: once the case passes in both languages, a test fails if the mistake ever comes back. Here is how to add one, in five steps.

**Before you begin,** you need Node.js for the TypeScript package and [uv](https://docs.astral.sh/uv/) for the Python package. Run `npm ci` once in `typescript/`; uv installs what Python needs by itself. This example adds a small piece of a drawing that must give a certain result.

**1. Choose the file.** Something the library does wrong, or doesn't do yet, goes in `expressions/fixes.jsonl` or `templates/fixes.jsonl`. A whole drawing that comes out wrong goes in `templates/fixes.jsonl` too, with its files beside it. Something the library already does right, but no case checks yet, goes in whichever other file of that folder fits best. If the mistake has to do with what stands around a drawing in its answer, use `answers/answers.jsonl`.

**2. Write the case on a line of its own.** For a fix, say what the result must be. Work it out from what JavaScript or SVG says, and not from what the library gives today:

```json
{"name":"doubles-a-width","guards":"a calculated width is off","op":"expand","markup":"<rect width={2 * 21}/>","svg":"<rect width=\"42\"/>"}
```

Is it a whole drawing? Cut it down to the one part that goes wrong, and write the case for that. Step 5 is for when you want to keep the whole drawing, too.

**3. Run only your case,** by its name, in both packages:

```bash
npx vitest run -t doubles-a-width                # in typescript/
uv run --locked pytest -k doubles-a-width        # in python/
```

A case for a fix must fail now, and the test shows the result it got beside the one in your case. The example above passes at once, because the library can already do it.

**4. Change both packages** until your case passes in each of them. Then run all their tests, as their guides describe for [TypeScript](../../typescript/README.md#develop) and [Python](../../python/README.md#develop).

**5. For a large result, use what the library gives.** Nobody should type a whole drawing by hand. Once the fix works, convert the drawing with `genuiSvgToSvg` or `genui_svg_to_svg`, or the whole answer with `drawingsInAnswer` or `drawings_in_answer`, and save exactly what it returns as the `*.svg` file, with no line break added at the end. Then look at the picture in a browser, and put `"reviewed": true` in the case if it's right. [The format of a case](format.md) says how [a drawing](format.md#template-cases) and [an answer](format.md#answer-cases) name their files.

Most of the other files hold behavior the library had when it was copied. Their results come from the source it was copied from, and are checked against it with a command that [the TypeScript README](../../typescript/README.md#shared-cases) has. [Where the expected results come from](expected-results.md) lists the files that are different. If you don't have that source at hand, write the result you expect and say so in the pull request. The maintainer then checks it against the source.

---

[<kbd>All pages</kbd>](../../cases/README.md#the-pages) [<kbd>Next: The format of a case →</kbd>](format.md)
