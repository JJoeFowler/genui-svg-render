"""The setting ``max_steps``: how much work a drawing may take before it is refused.

The shared cases check that both packages count the same steps. This checks what a
caller can set, and what the refusal says.
"""

from typing import Final

import pytest

from genui_svg_render import (
    ExprError,
    RefusalCode,
    drawing_budget,
    drawings_in_answer,
    genui_svg_to_svg,
)

# A drawing that draws a thousand circles, which takes a few thousand steps.
CIRCLES: Final = "<svg>{#each Array(1000) as _, i}<circle r={i}/>{/each}</svg>"


def test_low_limit_refuses_what_the_default_draws() -> None:
    """The setting is used, and the refusal says which one it was.

    Without this the setting could be ignored and nobody would notice.
    """
    # Arrange: a limit far below what the drawing takes.
    limit = 100

    # Act: convert it with the default, then with that limit. The first shows that
    # nothing else about the drawing is refused.
    drawn = genui_svg_to_svg(CIRCLES)
    with pytest.raises(ExprError) as refusal:
        genui_svg_to_svg(CIRCLES, max_steps=limit)

    # Assert: drawn, then refused with a message that names the setting, so a reader
    # knows what to change.
    assert 'r="999"' in drawn
    assert refusal.value.code is RefusalCode.TOO_MUCH_WORK
    assert "max_steps" in str(refusal.value)


def test_higher_limit_draws_what_a_low_one_refuses() -> None:
    """A caller who has the time can draw what was refused."""
    # Arrange: a limit that is too low, and one that is high enough.
    low, high = 100, 1_000_000

    # Act: convert the same drawing with each, so that only the setting differs.
    with pytest.raises(ExprError):
        genui_svg_to_svg(CIRCLES, max_steps=low)
    drawn = genui_svg_to_svg(CIRCLES, max_steps=high)

    # Assert: the higher one draws it.
    assert 'r="999"' in drawn


def test_low_limit_refuses_only_the_heavy_drawing_of_an_answer() -> None:
    """Each drawing of an answer has the limit, and one refusal stops no other."""
    # Arrange: a heavy drawing and a light one, and a limit between them.
    answer = f"{CIRCLES}\n<svg/>"

    # Act: convert the answer in one call, so that both drawings get the limit from the
    # same argument.
    heavy, light = drawings_in_answer(answer, max_steps=500)

    # Assert: the first is refused, naming the setting, and the second is drawn.
    assert heavy.error is not None
    assert heavy.error.code is RefusalCode.TOO_MUCH_WORK
    assert "max_steps" in str(heavy.error)
    assert light.svg is not None


def test_many_drawings_below_the_limit_stop_at_twice_it() -> None:
    """All drawings of an answer together are limited too.

    Many drawings just below the limit would otherwise take without end.
    """
    # Arrange: the same drawing six times, and a limit with room for one but not for two
    # of them.
    answer = CIRCLES * 6

    # Act: convert the answer in one call, since only that adds the drawings up.
    drawings = drawings_in_answer(answer, max_steps=4_000)

    # Assert: the first is drawn, and the last is refused because of the others, which
    # its message says.
    assert drawings[0].svg is not None
    assert "The answer needs" in str(drawings[-1].error)


@pytest.mark.parametrize(
    ("limit", "expected"),
    [
        pytest.param(0, ValueError, id="zero"),
        pytest.param(-1, ValueError, id="negative"),
        pytest.param(2**53, ValueError, id="too-large-to-count-to"),
        pytest.param(1.5, TypeError, id="fraction"),
        pytest.param(float("inf"), TypeError, id="infinity"),
        pytest.param("1000", TypeError, id="text"),
        pytest.param(True, TypeError, id="boolean"),
    ],
)
def test_bad_limit_is_a_caller_s_mistake(limit: int, expected: type[Exception]) -> None:
    """A limit that is no whole number from 1 up raises an error that names it.

    As a refusal it would look like a bad drawing, and as "no limit" it would let one go
    on for ever.
    """
    # Arrange: every function that takes the limit. The answer has no drawing, so the
    # mistake must be found even then.
    calls = (
        lambda: genui_svg_to_svg("<svg/>", max_steps=limit),
        lambda: drawings_in_answer("No drawing here.", max_steps=limit),
        lambda: drawing_budget(limit),
    )

    # Act and Assert: each raises it as a mistake of the caller, not as an ExprError,
    # and names the setting.
    for call in calls:
        with pytest.raises(expected, match="max_steps"):
            call()
