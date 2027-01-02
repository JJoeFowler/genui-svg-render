# How it's tested

Two things matter most in this library: that a drawing comes out right, and that it comes out the same in TypeScript and in Python. This page explains the set of tests that both packages share, and then everything else that is checked.

- [One conformance suite, two languages](#one-conformance-suite-two-languages)
- [Where the two can differ](#where-the-two-can-differ)
- [Everything that is checked](#everything-that-is-checked)

## One conformance suite, two languages

The TypeScript and the Python package are two separate programs. Neither calls the other. ChatGPT's drawings contain JavaScript, so the Python package has to do what JavaScript does, down to how it rounds a number, joins a list into text, or counts the characters of an emoji.

What keeps the two the same is a **conformance suite:** one set of tests that says exactly what the library must do, and that isn't written in any programming language. It's in the [cases/](../cases/README.md) folder, whose first page shows one of its more than 1,400 test cases. Each is plain data: something to convert, and the exact result it must give, or the reason it must be refused.

Each language then has a **test runner** of its own. That's a small program that reads every test case in the folder, gives the input to its own package, and compares what comes out with the result in the file:

<p align="center"><img src="images/two-packages.svg" alt="The conformance suite is read by a TypeScript test runner and a Python test runner. Each runs its own package, and both must give exactly the result the suite asks for." width="640"></p>

This has three advantages:

- **A behavior is written down once, and checked in both languages.** Nobody has to write the same test twice, or remember to.
- **The packages can't drift apart without anyone noticing.** If one behaves differently from the suite, its tests fail.
- **Another language can join.** A version in Go or Rust would need the library itself and a runner. The tests are already there.

## Where the two can differ

Both give the same output for the same drawing. There are a few exceptions, and an ordinary drawing looks the same with all of them:

- `sin`, `cos`, `tan`, `exp`, `log` and the other functions of `Math` have the digits Node.js gives. A browser may round the last one differently. Powers are the same everywhere, because both packages work them out themselves.
- A place in an answer is counted in Python's characters, and in TypeScript in JavaScript's, which counts an emoji as two.
- An expression with about ten thousand operators in a row or more, a call with more than a hundred thousand arguments, `JSON.stringify` of more than about a thousand lists inside each other, or dozens of calls inside each other that each hold dozens of nested blocks, can fill JavaScript's call stack. TypeScript then refuses it with the code `native-error`, and Python evaluates it.
- `toUpperCase()` and `toLowerCase()` know the letters of the Unicode version that Python has, and in TypeScript those of the JavaScript engine. For a letter that is newer than one of them, the two can differ.
- Python is about ten to twenty-five times slower, and one expression of nearly 2,000,000 characters can use almost 1 GB of memory while it is read.

## Everything that is checked

More than 4,000 tests, counting the shared cases once for each language, check that drawings come out right, that they come out the same in both languages, and that a harmful one can't do damage while it is converted. The [picture gallery](gallery.md) shows the drawings the tests use, sorted by subject.

| What is checked | How |
| --- | --- |
| Both packages follow the same rules | The conformance suite: more than 1,400 test cases, which both must pass |
| Real drawings keep coming out the same | 165 drawings that ChatGPT made, from a clock face to a periodic table. The 302 pictures in them are compared character by character. 12 more drawings cover common kinds, such as charts, tables and timelines |
| SVG features survive | 119 SVG files from the tests of [resvg](https://github.com/linebender/resvg), an SVG renderer. 115 are used as they are and again rewritten as a drawing. The other four hold CSS that a drawing can't have, and must be refused |
| The results match real JavaScript | Node.js runs the same expressions and templates itself, and the results are compared |
| A drawing finds what it needs | Whole answers, with the values, loops and conditions that ChatGPT writes around a drawing |
| Elaborate drawings are drawn | The heaviest of ChatGPT's drawings we know uses about a fifth of the steps that are allowed |
| Harmful drawings are stopped | Drawings that loop without end, fill the memory, or try to reach the program around them. Each must be stopped within a time limit |
| The cases nobody thought of | A script makes random expressions, drawings and answers and runs them through both packages. In the last run, all 96,000 of them gave the same result in both |

Every pull request that changes a package runs its tests on Linux and Windows, on the oldest supported version of the language and on a current one. The random comparison takes longer and needs both languages, so it's run by hand.

Passing tests don't prove that there are no mistakes left. If a drawing comes out wrong, [please report it](../SUPPORT.md): it can become the next test case.
