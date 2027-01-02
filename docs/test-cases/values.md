# Values JSON can't hold

[<kbd>← Previous: The format of a case</kbd>](format.md) [<kbd>All pages</kbd>](../../cases/README.md#the-pages) [<kbd>Next: Files and runners →</kbd>](files.md)

The cases are written in JSON, and JSON can't say everything that JavaScript can. It has no `undefined`, no `NaN`, and no short way to write a text of a million characters. So an object with one key starting with `$` stands for such a value:

| Written | Stands for |
| --- | --- |
| `{"$undefined": true}` | `undefined` |
| `{"$number": "NaN"}` | `NaN`; also `"Infinity"`, `"-Infinity"`, and `"-0"` |
| `{"$repeat": [["(", 3], ["1", 1]]}` | The text `(((1`: each piece repeated its number of times. It can stand wherever a string does, `expr`, `markup`, and `svg` included |
| `{"$fill": [0, 3]}` | The array `[0, 0, 0]` |

Numbers are compared as numbers, so `3` and `3.0` are equal, but `0` and `-0` are not, and `true` is not `1`. A lone surrogate is written as its JSON escape, such as `\ud83d`. Strings are counted in UTF-16 code units, as JavaScript counts them: an emoji outside the basic plane has a length of 2.

---

[<kbd>← Previous: The format of a case</kbd>](format.md) [<kbd>All pages</kbd>](../../cases/README.md#the-pages) [<kbd>Next: Files and runners →</kbd>](files.md)
