"""Inputs made to be slow, near the largest size a drawing may have.

Each repeats something that a careless pattern or loop would read again and again. The
work limit does not count reading, so only careful code keeps these quick.
"""

import time
import tracemalloc
from typing import Final

import pytest

from genui_svg_render import ExprError, eval_expr, expand_template, genui_svg_to_svg

# Each takes under 4 seconds on a desktop computer. Reading any of them in the square of
# its length would take many minutes.
SECONDS: Final = 20

# A name of the drawing's own, and an expression, each most of a drawing long.
LONG_NAME: Final = "a" * 900_000
LONG_EXPRESSION: Final = f"'{LONG_NAME}' && null"

MARKUP: Final = {
    "tags that never close": "<" * 1_999_999,
    "tag names that never close": "<a" * 999_999,
    "quotes in a tag": '<a "' + '"' * 1_900_000,
    "quotes inside quotes": "<a " + "\"'" * 990_000,
    "entities that never end": "&a" * 900_000,
    "roots that never close": "<svg " * 390_000,
    "attributes without values": "<a " + "b " * 900_000 + ">",
    "spaces after a name": "<a b" + " " * 1_900_000 + ">",
    "spaces before an empty attribute": "<svg" + " " * 1_000_000 + "a={null}/>",
    "a size with endless digits": '<svg width="' + "1" * 1_900_000 + '">',
    "many as in an each": "{#each " + " as " * 400_000 + "x}{/each}",
    "brackets in an each key": "{#each [1] as x" + "(" * 900_000 + ")}{/each}",
    "lines in an each key": "{#each [1] as x" + "\n" * 900_000 + ")}{/each}",
    "braces that never close": "{" * 1_000_000,
    "different expressions": "".join(f"{{{number}}}" for number in range(100_000)),
    "spaces before a stray mark": "<svg" + " " * 1_900_000 + "=>",
    "spaces inside a value": '<svg a="' + " " * 1_900_000 + 'b">',
    "stray marks in a tag": "<svg " + " =" * 900_000 + ">",
    "HTML comments that never close": "<!--" * 490_000,
    "document types that never close": "<!DOCTYPE [" * 180_000,
    "comments that never close in a document type": "<!DOCTYPE [" + "<!--" * 490_000,
    "comments after a long name": "<a " + "a" * 900_000 + "{/**/}" * 180_000 + "/>",
    "spaces around an equals sign": "<a b"
    + " " * 900_000
    + "="
    + " " * 900_000
    + "{1}",
    "spaces after the comma of an each": (
        "{#each [1] as x," + " " * 1_900_000 + "!}{/each}"
    ),
    "comments that never close": "{1" + " /*" * 600_000 + "}",
    "comments between numbers": "{[" + "/**/1," * 100_000 + "].length}",
    "digits of a numbered character": "&#" + "1" * 1_900_000 + ";",
    "a long item name read often": (
        f"{{#each [1] as {LONG_NAME}}}"
        f"{{Array.from({{length: 200000}}, () => {LONG_NAME} && null).length}}{{/each}}"
    ),
    "a long index name read often": (
        f"{{#each [1] as x, {LONG_NAME}}}"
        f"{{Array.from({{length: 200000}}, () => {LONG_NAME} && null).length}}{{/each}}"
    ),
    "a long expression run often": (
        f"{{#each {{length: 150000}} as _}}{{{LONG_EXPRESSION}}}{{{LONG_EXPRESSION}}}"
        "{/each}"
    ),
}

EXPRESSIONS: Final = {
    "a chain of additions": "1" + "+1" * 100_000,
    "a chain of properties": "null" + "?.a" * 100_000,
    "a number of many digits": "9" * 200_000,
    "a text of many escapes": "'" + r"\x41" * 200_000 + "'.length",
    "digits read as a number": "Number(Array.from({length: 100000}, () => 9).join(''))",
    "a long key read often": (
        f"(key => Array.from({{length: 100000}}, () => [0][key]).length)"
        f"('{'1' * 900_000}')"
    ),
    # Two texts that are equal and not the same one are compared to their end.
    "a long key equal to the property's name": (
        f"((o, key) => Array.from({{length: 100000}}, () => o[key]).length)"
        f"({{'{'k' * 400_000}': 1}}, '{'k' * 400_000}')"
    ),
    "a long key given twice": (
        f"Array.from({{length: 100000}}, () => ({{'{'k' * 400_000}': 1, "
        f"'{'k' * 400_000}': 2}}) && 1).length"
    ),
    "a declaration of very many names": (
        f"(() => {{ const [{','.join(f'n{number}' for number in range(200_000))}] = "
        "[4, 5]; return n1 })()"
    ),
    "spaces to trim": "Array.from({length: 100000}, () => ' ').join('').trim()",
}


@pytest.mark.parametrize("markup", MARKUP.values(), ids=MARKUP.keys())
def test_slow_markup_ends_soon(markup: str) -> None:
    """A drawing is drawn or refused in time that grows with its length only.

    Anyone can send a drawing, so one that keeps a program busy for minutes would be a
    way to stop it.
    """
    # Arrange: start the clock. The table above has already built the input, so only the
    # library's own work is timed.
    started_at = time.perf_counter()

    # Act: draw it. Being refused is as good as being drawn here; what is refused is
    # checked by the shared cases.
    try:
        genui_svg_to_svg(markup)
    except ExprError:
        pass
    elapsed_seconds = time.perf_counter() - started_at

    # Assert: it ended within the limit. That is far above what careful code takes, even
    # on a busy computer, and far below the minutes that reading it all again for each
    # character takes.
    assert elapsed_seconds < SECONDS


@pytest.mark.parametrize("source", EXPRESSIONS.values(), ids=EXPRESSIONS.keys())
def test_slow_expression_ends_soon(source: str) -> None:
    """An expression is evaluated or refused in time that grows with its length only.

    Expressions are read by different code from the markup around them, so they need
    inputs of their own.
    """
    # Arrange: start the clock, with the input already built by the table above.
    started_at = time.perf_counter()

    # Act: evaluate it. As above, a refusal is fine as long as it comes soon.
    try:
        eval_expr(source)
    except ExprError:
        pass
    elapsed_seconds = time.perf_counter() - started_at

    # Assert: it ended within the limit, which leaves room for a slow computer but not
    # for work that grows with the square of the length.
    assert elapsed_seconds < SECONDS


def test_empty_texts_are_not_kept() -> None:
    """A drawing that shows very many empty texts keeps none of them.

    Empty text makes no markup, so it costs no size. A drawing can show a long list of
    it any number of times, and keeping each one would fill gigabytes that nobody
    counts.
    """
    # Arrange: a list of 100,000 empty texts, shown 40 times.
    markup = "<svg>{#each Array(40) as _}{empty}{/each}</svg>"
    scope = {"empty": [""] * 100_000}

    # Act: run the drawing, and note the most memory in use at any time.
    tracemalloc.start()
    try:
        svg = expand_template(markup, scope=scope)
        _, most = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    # Assert: nothing was written, and little was in use. Four million places in a list
    # alone take over 30 million bytes.
    assert svg == "<svg></svg>"
    assert most < 10_000_000
