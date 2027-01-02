"""What the shared cases cannot show about a whole answer."""

import time
from collections import UserList
from datetime import date
from typing import Any, Final

import pytest
from python_stack import run_with_room_for

from genui_svg_render import ExprError, RefusalCode, drawings_in_answer
from genui_svg_render._answer import steps_of_answer
from genui_svg_render._definitions import last_before

# Far above what careful code takes for any answer here, even on a busy computer.
# Reading one of them in the square of its length would take far longer.
SECONDS: Final = 60


def test_places_are_python_s_own() -> None:
    """A drawing can be cut out of the answer with the places it is given.

    JavaScript counts an emoji as two characters and Python as one. The shared cases
    hold JavaScript's count, so only this test sees what a Python caller gets.
    """
    # Arrange: emoji before the first drawing, in it, and before the second.
    first = "<svg><text>\N{ROCKET}</text></svg>"
    second = "<svg/>"
    answer = f"\N{ROCKET}\N{ROCKET} {first} \N{ROCKET} {second}."

    # Act: find the drawings, and cut them out as a caller would.
    drawings = drawings_in_answer(answer)
    cut = [answer[drawing.start : drawing.end] for drawing in drawings]

    # Assert: exactly the two drawings, without a letter too many or too few.
    assert cut == [first, second]


def test_scope_is_left_alone() -> None:
    """A drawing that changes the caller's values is refused, and they stay the same.

    The same data usually goes to several answers. A drawing that sorts it in place
    would change what comes after.
    """
    # Arrange: a list of the caller's, a drawing that sorts it, and one that reads it.
    scope = {"points": [3, 1, 2]}
    answer = "<svg>{points.sort()}</svg><svg>{points.join()}</svg>"

    # Act: convert both in one call, so that they share the scope.
    changing, reading = drawings_in_answer(answer, scope=scope)

    # Assert: the change is refused, the second drawing sees the first order, and so
    # does the caller.
    assert changing.error is not None
    assert changing.error.code is RefusalCode.BLOCKED
    assert reading.svg is not None
    assert reading.svg.endswith(">3,1,2</svg>")
    assert scope == {"points": [3, 1, 2]}


def random_numbers(answer: str) -> list[list[str]]:
    """Give the numbers that the drawings of an answer show, with commas between them.

    Args:
        answer: The answer.

    Returns:
        For each drawing its numbers, as they are written.

    """
    found = []
    for drawing in drawings_in_answer(answer):
        assert drawing.svg is not None
        found.append(drawing.svg.partition(">")[2].partition("<")[0].split(","))
    return found


def test_drawings_share_the_value_of_a_random_definition() -> None:
    """All drawings of an answer see the same value of a random definition.

    JavaScript works a definition out once, so all drawings that use a random one show
    the same picture, such as the same stars. Here each drawing works it out again. No
    shared case can hold a random number.
    """
    # Arrange: two random definitions, one that needs both of them and more numbers, and
    # a function that gives another number each time. The drawings ask for them in
    # another order, with numbers of their own in between.
    answer = (
        "{@body const a = Math.random()}{@body const b = Math.random()}"
        "{@body const c = [b, a, ...[1, 2].map(Math.random)]}"
        "{@body const next = () => Math.random()}"
        "<svg>{[a, b, c, next(), next(), Math.random()].flat().join()}</svg>"
        "<svg>{[[Math.random(), c], [b, a]].flat(2).join()}</svg>"
    )

    # Act: convert the answer twice, as a page does that is opened again.
    first, second = random_numbers(answer)
    again, _ = random_numbers(answer)

    # Assert: both drawings show the same values, all other numbers differ, and so does
    # everything in the second conversion.
    a, b, *others = first
    assert others[:2] == [b, a]
    assert second[1:] == [*others[:4], b, a]
    assert len({a, b, *others[2:], second[0], *again}) == 7 + 1 + 7


def test_each_round_has_its_own_random_definition() -> None:
    """Each round of a loop is a picture, and its drawings belong together."""
    # Arrange: a loop in a loop around two drawings, a random definition in each loop,
    # and one in an ``{#if}`` inside both.
    answer = (
        "{#each [1, 2] as i}{@body const a = Math.random()}"
        "{#each [1, 2] as j}{@body const b = Math.random()}"
        "{#if true}{@body const c = Math.random()}"
        "<svg>{[a, b, c].join()}</svg><svg>{[c, b, a].reverse().join()}</svg>"
        "{/if}{/each}{/each}"
    )

    # Act: convert it.
    drawings = random_numbers(answer)

    # Assert: eight drawings, of which each two that stand together are alike. The outer
    # definition has a value for each of its two rounds, and the inner ones have one for
    # each of the four.
    assert len(drawings) == 8
    rounds = drawings[::2]
    assert drawings[1::2] == rounds
    assert [len(set(values)) for values in zip(*rounds, strict=True)] == [2, 4, 4]


def test_unusable_scope_is_a_caller_s_mistake() -> None:
    """A value that no drawing can use raises TypeError, not a refusal.

    A refusal is handled by showing the drawing's source, which would hide the mistake.
    """
    # Arrange: an answer without a drawing, so the mistake is found every time and not
    # only when some drawing uses the name.
    scope = {"today": date(2000, 1, 1)}

    # Act: read the answer with that scope.
    with pytest.raises(TypeError) as mistake:
        drawings_in_answer("No drawing here.", scope=scope)

    # Assert: the message names the type, so the caller can find the value.
    assert "date" in str(mistake.value)


def test_drawing_past_python_s_stack_leaves_the_others() -> None:
    """A drawing that a busy caller has no room for is refused by itself.

    A RecursionError would lose every other drawing of the answer.
    """
    # Arrange: a drawing of 60 blocks inside each other, and a plain one after it.
    nested = "{#if 1}" * 60 + "{1}" + "{/if}" * 60
    answer = f"<svg>{nested}</svg><svg/>"

    # Act: convert them with room for too few calls.
    found = run_with_room_for(50, lambda: drawings_in_answer(answer))

    # Assert: the first is refused as too deep, and the second is there.
    assert isinstance(found, list)
    deep, plain = found
    assert deep.error.code is RefusalCode.TOO_DEEP
    assert plain.svg is not None


SLOW_ANSWERS: Final = {
    "comments that never close": "<!--" * 500_000,
    "code marks inside lines": "a ``` ``` " * 200_000,
    "code marks before empty lines": "`\n\n" * 600_000,
    "spaces before a code block": " " * 1_000_000 + "```",
    "braces that never close": "{" * 1_000_000,
    "drawings that never end": "<svg " * 300_000,
    "quotes that never close": '<svg a="' * 200_000,
    "loops that never close": "{#each [1] as x}" * 100_000,
    "a drawing repeated very often": "{#each Array(1000000) as _}<svg/>{/each}",
    "refused drawings repeated very often": (
        "{#each Array(40000) as _}{#if missing}" + "<svg/>" * 1000 + "{/if}{/each}"
    ),
    "a name defined again and again": (
        "<svg>{a}</svg>" * 25_000 + "{@body const a=1}" * 60_000
    ),
    "a loop around a condition with very many branches": (
        "{#each Array(60000) as _}{#if missing}<svg/>"
        + "{:else if 0}" * 150_000
        + "{/if}{/each}"
    ),
    "a loop around a condition with very many last branches": (
        "{#each Array(24000) as _}{#if missing}<svg/>"
        + "{:else}" * 280_000
        + "{/if}{/each}"
    ),
    "a loop around a broken drawing before very many definitions": (
        "{#each Array(24000) as _}{#if 1}<svg>{bad</svg>"
        + "{@const a=1}" * 150_000
        + "{/if}{/each}"
    ),
    "drawings that never end before very many braces": ("<svg>" * 64 + "{}" * 990_000),
    "brackets that never close": "{[" * 1_000_000,
    "tags in braces that never close": "{(<a x=" * 280_000,
    "drawings in brackets that never close": "{(<svg>" * 280_000,
    "texts in braces that start in each other": '{"+' * 660_000,
    "template literals that never close": "{`${" * 500_000,
    "comments in braces that never close": "{/*" * 660_000,
    "comments before a drawing in a condition": "{a && " + "/**/(" * 300_000 + "<svg/>",
    "empty lines after very many lists": "- " * 500_000 + "\n" * 900_000 + "```",
    "a line of dashes that is no rule": "- " * 900_000 + "x\n```",
    "code marks in the lines of one paragraph": "a ` b\n" * 330_000,
    "backslashes before a code mark": "\\" * 1_900_000 + "`",
    "closing tags that never end": "{<a>" + "</" * 999_998,
    "a long name after brackets that never close": (
        "{(" * 2000 + "<" + "a" * 1_990_000 + '"'
    ),
    "a long space after the end of a block in tags that never close": (
        "{<a {" * 1500 + "/a\n" + " " * 1_990_000
    ),
    "branches that never close in a block": "{#if 1}" + "{:else it's " * 160_000,
    "branches with a mistake in a block": "{#if 1}" + "{else a b}" * 190_000,
    "branches around each other in a block": (
        "{#if 1}" + "{:a b " * 280_000 + "}" * 280_000
    ),
    "a row of empty texts behind very many braces": (
        "${" * 480_000 + "`" * 960_000 + "}"
    ),
    "numbers after a colon around each other": (
        "{#if 1}" + "{:1 b " * 280_000 + "}" * 280_000
    ),
    "branches without their colon around each other": (
        "{#if 1}" + "{else b c " * 180_000 + "}" * 180_000
    ),
    "branches that are read at once around each other": (
        "{#if 1}" + "{:a," * 390_000 + "}" * 390_000
    ),
    "braces that share a comment and the space after it": (
        "{/ /*)" * 2000 + "*/" + " " * 1_950_000 + "x"
    ),
}


@pytest.mark.parametrize("answer", SLOW_ANSWERS.values(), ids=SLOW_ANSWERS.keys())
def test_slow_answer_ends_soon(answer: str) -> None:
    """A long answer is read within a minute, whatever it repeats.

    The steps of a budget don't count the reading. Each of these repeats something whose
    end a careless reader would look for again and again, which would take hours.
    """
    # Arrange: start the clock. The table above has already built the answer.
    started_at = time.perf_counter()

    # Act: read it. Which drawings are refused is checked by the shared cases; here any
    # result will do.
    drawings_in_answer(answer)
    elapsed_seconds = time.perf_counter() - started_at

    # Assert: it ended within the limit.
    assert elapsed_seconds < SECONDS


def test_answer_that_looks_ahead_too_often_is_given_up() -> None:
    """Nothing behind the place where an answer is given up is shown.

    Nobody knows what the unread rest would have said about a drawing. So none in it is
    shown, and none in a block that it may end.
    """
    # Arrange: 6,000 drawings without an end, each of which looks through the rest of
    # the answer for it. One drawing stands before them and one behind, and two more
    # before them, after the mention of a block and after a brace with a condition.
    endless = "<svg " * 6000 + ">"

    def codes_of(answer: str) -> list[RefusalCode | None]:
        errors = [drawing.error for drawing in drawings_in_answer(answer)]
        return [None if error is None else error.code for error in errors]

    # Act: read the answers, and the last two with one endless drawing as well.
    around = codes_of("<svg/>" + endless + "<svg/>")
    in_block = codes_of("{#if it's <svg/>" + endless)
    in_short_block = codes_of("{#if it's <svg/><svg >")
    in_brace = codes_of("{a && <svg/>; " + endless)
    in_short_brace = codes_of("{a && <svg/>; <svg >")

    # Assert: the drawing behind them says that the answer was given up, and the one
    # before them stays. In the others nobody knows whether the end of the block or the
    # brace would have come. In the short ones it is known not to.
    assert (around[0], around[-1]) == (None, RefusalCode.TOO_MUCH_WORK)
    assert None not in in_block
    assert None not in in_brace
    assert (in_short_block[0], in_short_brace[0]) == (None, None)


def test_many_endless_drawings_stop_after_two() -> None:
    """Fifty drawings that never stop don't take fifty times as long as one.

    One may take a while, so that elaborate drawings are drawn. Counted in steps and not
    in seconds, this doesn't depend on the computer.
    """
    # Arrange: fifty drawings that never stop, and a limit that ends one soon.
    answer = "<svg>{(() => { while (true) {} })()}</svg>" * 50

    # Act: convert the whole answer, since only that has a budget for all of its
    # drawings together.
    drawings = drawings_in_answer(answer, max_steps=100_000)
    messages = [str(drawing.error) for drawing in drawings]

    # Assert: two used up their own limit, and the others were not started.
    assert len(messages) == 50
    assert sum("The drawing" in message for message in messages) == 2


def test_drawing_in_many_loops_is_refused_only_a_few_times() -> None:
    """A block inside loops can come up any number of times once the work ran out.

    Refusing its drawing each time would fill memory that nobody counts.
    """
    # Arrange: a drawing that never stops, 1,000 times over, and room for two.
    drawing = "<svg>{(() => { while (true) {} })()}</svg>"
    answer = "{#each Array(10) as _}" * 3 + drawing + "{/each}" * 3

    # Act: convert it with a limit that is soon used up.
    drawings = drawings_in_answer(answer, max_steps=2000)

    # Assert: the two that ran, and one that stands for all the others.
    assert len(drawings) == 3


def test_long_drawings_in_a_loop_count_for_what_is_kept() -> None:
    """The SVGs are kept until the whole answer is done, and take memory together.

    A loop can make thousands of long ones with hardly any steps.
    """
    # Arrange: a drawing of 1,900,000 characters, 100 times over.
    drawing = "<svg>" + "x" * 1_900_000 + "</svg>"

    # Act: convert them, and count the characters of all SVGs together.
    drawings = drawings_in_answer("{#each Array(100) as _}" + drawing + "{/each}")
    kept = sum(len(drawing.svg or "") for drawing in drawings)

    # Assert: some are drawn, and together they hold no more than half of the 24,000,000
    # an answer may make. Each is counted when it is finished and again when it is kept.
    assert 1_900_000 < kept < 12_000_000


class CountedPlaces(UserList[tuple[int, str]]):
    """Places that count how often one of them is looked at.

    Attributes:
        looks: How often that was.

    """

    looks = 0

    def __getitem__(self, index: Any) -> Any:
        """Count one look.

        Args:
            index: Which place.

        Returns:
            The place.

        """
        self.looks += 1
        return super().__getitem__(index)


def test_last_before_looks_at_few_of_a_million_places() -> None:
    """The last definition before a drawing is found without looking at each.

    With 60,000 definitions of a name and 25,000 drawings that read it, that would be a
    billion looks that no budget counts. Counted in looks and not in seconds, this
    doesn't depend on the computer.
    """
    # Arrange: a million places, 10 apart, that count how often one is looked at.
    places = CountedPlaces((number * 10, str(number)) for number in range(1_000_000))

    # Act: find the last one before a place between two of them.
    found = last_before(places, 7_654_325)

    # Assert: the right one, after one look for each halving and one for the result. A
    # million can be halved 20 times.
    assert found == (7_654_320, "765432")
    assert places.looks <= 21


@pytest.mark.parametrize(
    ("max_steps", "expected"),
    [(85_000_000, 170_000_000), (2**53 - 1, 2**53 - 1)],
    ids=["an ordinary limit", "the largest limit"],
)
def test_steps_of_an_answer_can_be_counted(max_steps: int, expected: int) -> None:
    """An answer's limit is the same number in both packages, also the largest.

    The TypeScript package can't count one by one past 2^53 - 1. No test can wait for
    that many steps, so this looks at the number itself.
    """
    # Act: work out what an answer may use.
    steps = steps_of_answer(max_steps)

    # Assert: twice as many where that can be counted, and otherwise the most that can.
    assert steps == expected


def test_answer_past_the_longest_is_refused() -> None:
    """Reading is not counted by any budget, so its length is limited instead."""
    # Arrange: the longest answer that is read, and one character more.
    longest = "a" * 2_000_000

    # Act: read both. There is no drawing in them, so nothing but the length can be
    # refused.
    drawings = drawings_in_answer(longest)
    with pytest.raises(ExprError) as refusal:
        drawings_in_answer(longest + "a")

    # Assert: only the longer one is refused, as an answer and not a drawing.
    assert drawings == []
    assert refusal.value.code is RefusalCode.TOO_LARGE
