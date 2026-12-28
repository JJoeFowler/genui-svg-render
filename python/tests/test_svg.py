"""What the shared cases cannot show about the renderer."""

import time
from collections.abc import Callable
from typing import Final

import pytest
from python_stack import run_with_room_for

from genui_svg_render import (
    ExprError,
    RefusalCode,
    expand_template,
    genui_svg_to_svg,
    to_valid_svg,
)

# A long word that must be read once, and far more time than that takes. Read once for
# each of its letters, it would take over a second.
LONG: Final = 50_000
QUICK_SECONDS: Final = 0.25


def test_drawing_becomes_svg() -> None:
    """The example of the README works, from the package's own front door.

    It's the first thing a new user tries, and it needs the template, the evaluator, and
    the SVG code to work together.
    """
    # Arrange: a small template that uses what a drawing needs: a loop, and a value from
    # it in an attribute, beside plain attributes that must stay as they are.
    markup = (
        '<svg viewBox="0 0 30 10">{#each [5, 15, 25] as x}'
        '<circle cx={x} cy="5" r="4"/>{/each}</svg>'
    )

    # Act: draw it with the function people import from the package, not with the parts
    # behind it.
    svg = genui_svg_to_svg(markup)

    # Assert: the whole text, written out. There is one circle for each item, and the
    # root gained what a picture needs outside a chat: its namespace, a color, and
    # fonts.
    assert svg == (
        '<svg viewBox="0 0 30 10" xmlns="http://www.w3.org/2000/svg" color="#1f2937"'
        ' font-family="system-ui, -apple-system, Segoe UI, Roboto, Helvetica, Arial,'
        ' sans-serif"><circle cx="5" cy="5" r="4"/><circle cx="15" cy="5" r="4"/>'
        '<circle cx="25" cy="5" r="4"/></svg>'
    )


def _expect_refusal(markup: str) -> None:
    """Run a template that must be refused, for a row whose time is what matters.

    Args:
        markup: A template whose mistake is found only after its long word is read.

    """
    with pytest.raises(ExprError):
        expand_template(markup)


# Each case puts one very long word where a different pattern reads names, and leaves it
# without its end where that makes the pattern try again.
@pytest.mark.parametrize(
    "run",
    [
        pytest.param(
            lambda: _expect_refusal(f"<a {'a' * LONG}{{1}}/>"), id="an attribute name"
        ),
        pytest.param(
            lambda: expand_template(f"{{#each [1] as x {'(' * LONG})}}{{/each}}"),
            id="an #each key full of brackets",
        ),
        pytest.param(
            lambda: to_valid_svg(f"<{'a' * LONG}"), id="a tag name that never closes"
        ),
        pytest.param(
            lambda: to_valid_svg(f"<a {'b' * LONG}"), id="an attribute without a value"
        ),
        pytest.param(lambda: to_valid_svg("&" + "a" * LONG), id="an entity"),
        pytest.param(
            lambda: to_valid_svg("<svg " + "x" * LONG), id="a root that never closes"
        ),
    ],
)
def test_long_name_is_read_once(run: Callable[[], object]) -> None:
    """A pattern tried from every letter takes the square of a name's length.

    A drawing may have 2,000,000 characters, which would then take minutes.
    """
    # Arrange: start the clock.
    started_at = time.perf_counter()

    # Act: make the whole public call from the table, since each pattern is private to
    # its module.
    run()
    elapsed_seconds = time.perf_counter() - started_at

    # Assert: quick enough that the length was not squared. Reading it once for each
    # letter takes over a second, about four times this limit.
    assert elapsed_seconds < QUICK_SECONDS


def test_blocks_past_python_s_stack_are_refused() -> None:
    """A caller deep in its own calls gets a refusal here too, not a RecursionError.

    Blocks inside each other are written by a function that calls itself, which is other
    code than what runs a drawing's own functions.
    """
    # Arrange: 60 blocks inside each other, which is within the limit.
    markup = "{#if 1}" * 60 + "{1}" + "{/if}" * 60

    # Act: draw it with room for too few calls, then with the usual room.
    with pytest.raises(ExprError) as refusal:
        run_with_room_for(50, lambda: expand_template(markup))
    usual = expand_template(markup)

    # Assert: refused as too deep the first time, and drawn the second, so only the room
    # was missing.
    assert refusal.value.code is RefusalCode.TOO_DEEP
    assert usual == "1"


def test_deeply_nested_array_is_shown() -> None:
    """Showing an array inside an array does not use up Python's call stack.

    A drawing can build such an array with a short expression, and the caller would get
    a Python error instead of a drawing or a refusal.
    """
    # Arrange: an expression that puts its own result into a new list 1,500 times, more
    # than Python's usual limit of 1,000 calls.
    source = "Array.from({length: 1500}).reduce((inner) => [inner], 7)"

    # Act: show it as text in a template. This is different code from turning a value
    # into text inside an expression, which another test covers.
    shown = expand_template(f"<text>{{{source}}}</text>")

    # Assert: just the 7, since lists of one item show as that item. A RecursionError
    # would have ended the test before this.
    assert shown == "<text>7</text>"
