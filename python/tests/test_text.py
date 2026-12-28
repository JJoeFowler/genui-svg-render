"""Text as UTF-16 units, which JavaScript counts and cuts."""

import pytest

from genui_svg_render._text import from_units, split_code_points, to_units

EMOJI = "\U0001f600"


# Plain letters, letters that aren't ASCII but still count as one, an emoji, which
# counts as two, and half of a pair, which JavaScript allows by itself.
@pytest.mark.parametrize(
    ("text", "length"),
    [
        pytest.param("plain", 5, id="ascii"),
        pytest.param("πé", 2, id="basic plane"),
        pytest.param(f"a{EMOJI}b", 4, id="past the basic plane"),
        pytest.param("a\ud83d", 2, id="half a pair"),
    ],
)
def test_text_in_units_has_its_javascript_length(text: str, length: int) -> None:
    """A character past U+FFFF counts as two, and turning it back loses nothing.

    Drawings use lengths to place labels, so counting an emoji as one, as Python does,
    would move them.
    """
    # Arrange: turn the table's text into units, the form the library works on.
    units = to_units(text)

    # Act: turn it back, because a mistake in one direction could otherwise be made up
    # for by the other.
    restored = from_units(units)

    # Assert: the length JavaScript gives, which is written in the table and not worked
    # out here, and the same text at the end. The length alone wouldn't show a lost
    # character.
    assert len(units) == length
    assert restored == text


def test_split_code_points_keeps_pairs_whole() -> None:
    """``[..."😀x"]`` is two items in JavaScript, although the text has three units.

    Splitting by units instead would cut the emoji in half and draw two broken
    characters.
    """
    # Arrange: an emoji, a letter, and half of a pair by itself, so that whole pairs,
    # single units, and a pair that is never completed all appear.
    units = to_units(f"{EMOJI}x") + "\ud83d"

    # Act: split it as spreading a text into a list does in JavaScript.
    pieces = split_code_points(units)

    # Assert: three items. Splitting at every unit would give four, and dropping the
    # lone half would give two.
    assert pieces == [to_units(EMOJI), "x", "\ud83d"]
