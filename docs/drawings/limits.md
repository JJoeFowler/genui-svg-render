# Limits

[<kbd>← Previous: Error codes</kbd>](error-codes.md) [<kbd>All pages</kbd>](../drawings.md#the-pages) [<kbd>Next: How long a drawing may take →</kbd>](how-long.md)

A few characters can ask for an endless amount of work, such as a loop inside a loop inside a loop. So the library counts as it goes, and refuses a drawing that goes too far.

**You'll hardly ever meet these limits.** All of ChatGPT's drawings among our tests fit with room to spare.

## The main limits

| Limit | Value |
| --- | --- |
| Characters of markup, before and after the template runs, and given to `toValidSvg` | 2,000,000 |
| Characters of an answer given to `drawingsInAnswer` | 2,000,000 |
| Steps of work, for a whole drawing | 85,000,000, or what you [set](how-long.md) |
| Size of what is made, for a whole drawing | 8,000,000 |

**Steps stand for time.** Every round of a loop and every call is at least one step. **Size stands for memory.** Every item, character and object counts for some.

For a drawing, you can set only the steps. [How long a drawing may take](how-long.md) shows how. For `expandTemplate` and `evalExpr` you can set both, in a `Budget`.

## When an answer has several drawings

They share an allowance: twice the steps of one drawing, and three times the size. So one drawing that goes too far leaves enough for the others. After two that use up their steps, or three that use up their size, nothing is left.

Every drawing after that is still in the list, refused with `too-much-work`. The rounds of a loop count as one there. So your program can tell from where on the answer was given up, and what was finished before is there.

## The same on every computer

The library counts amounts, and not seconds or bytes. So the same drawing is refused at the same point everywhere, in TypeScript and in Python, with a few exceptions below.

How much time and memory a counted amount takes is another matter: the library measures neither, and the times [on the next page](how-long.md) were measured on one computer. Only the program that calls the library can set a hard limit on them, such as a timeout for a worker or a limit on the memory of a process.

## The exact rules

These are for looking things up.

<details>
<summary><b>The other limits</b></summary>

| Limit | Value |
| --- | --- |
| Steps for a whole answer | Twice those of one drawing, but at most 2^53 - 1 |
| Size for a whole answer | Three times that of one drawing |
| Drawings and blocks of an answer, each round of a loop counted again | 50,000 |
| Characters of an answer looked at ahead, to find where its tags, drawings, and comments end | 16,000,000 |
| Blocks inside each other | 63 |
| Calls of the drawing's own functions inside each other | 64 |
| Definitions that need each other | 64 |
| Brackets inside each other | 98 |
| Lists inside each other in `JSON.stringify` with a function that replaces values | 500 |

</details>

<details>
<summary><b>What counts as a step</b></summary>

Every step a function takes, every round of a loop, and every call counts as one. So does what stands around a drawing in an answer: the definitions it uses, the loops and conditions, and a function that such a loop made, whenever the drawing calls it. Some calculations take longer, so they count for more:

- eight more steps: a power such as `x ** 0.7`, and `Math.sin`, `Math.cos`, and `Math.tan` of an angle beyond 823,549;
- three more: reading a number from text, and `JSON.stringify`;
- one more: the functions of `Math` that add up a series, such as `Math.exp` and the sine of an ordinary angle.

</details>

<details>
<summary><b>What counts as size</b></summary>

Every item, character, and object counts for some size, and so does every name that a drawing works out for a property, as in `o[i / 7] = 0`. A function counts for more, because it keeps the variables around it.

The finished SVG can be a few times longer than the markup, because an `&` alone becomes `&amp;`.

</details>

<details>
<summary><b>When an answer reaches a limit</b></summary>

Asking for more than is left uses up what is left, whether it's a little too much or an endless amount, as in `'x'.padEnd(Infinity)`. So such a drawing uses up its own share of the answer's limit, which is what one drawing may use. The finished SVGs count for the size of the answer too, and one that no longer fits is refused.

When a whole answer reaches its limit on steps, on size, or on drawings and blocks, each drawing after that is still in the list, refused with `too-much-work`. That holds for one with a mistake of its own, too, so the code tells from where on the answer was given up. Of the rounds a loop has left then, only one is listed.

To know where something ends, the library looks ahead in the answer, and sometimes reads the same characters again. An ordinary answer needs each of its characters about twice, so it doesn't come near the limit, 16,000,000 characters looked at. One made to be slow reaches that, and so can a very long one that names `<svg>` outside code far more than a hundred times. The library then gives the answer up at that place. What was finished before is shown. Every later drawing is in the list, refused with `too-much-work`, and the drawings of a block or a condition that is still open are refused, too. Definitions after that place aren't read. So if one of them has the name of a value you gave in `scope`, the finished drawings before it show your value.

</details>

<details>
<summary><b>When the amounts can differ</b></summary>

These limits are amounts that the library counts, exactly. The same drawing with the same values comes to the same amounts on every computer and in both packages, with these exceptions:

- a drawing that uses `Math.random()`, since its numbers decide how much there is to do;
- a drawing where the last digit of a function such as `sin` or `log` decides that. A browser may round it differently from Node.js and Python;
- a drawing that changes the case of a letter which is newer than the Unicode version of the JavaScript engine or of Python;
- a drawing with so many operators, arguments, or calls inside each other that JavaScript's call stack is full. [Where the two can differ](../how-its-tested.md#where-the-two-can-differ) says how many that takes.

</details>

---

[<kbd>← Previous: Error codes</kbd>](error-codes.md) [<kbd>All pages</kbd>](../drawings.md#the-pages) [<kbd>Next: How long a drawing may take →</kbd>](how-long.md)
