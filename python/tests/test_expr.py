"""What the shared cases cannot show about ``eval_expr``.

They see a refusal but not whether it came before the work or after it, and they know
nothing of Python's own values or its call stack. Every input is small, so a test whose
limit is lost fails in seconds instead of filling memory.
"""

import copy
import math
import pickle
import random
import tracemalloc
from collections import UserDict
from collections.abc import Callable, Iterator, Mapping, ValuesView
from enum import StrEnum
from pathlib import Path
from typing import Final

import pytest
from python_stack import run_with_room_for

from genui_svg_render import (
    UNDEFINED,
    Budget,
    ExprError,
    RefusalCode,
    drawings_in_answer,
    eval_expr,
    expand_template,
    genui_svg_to_svg,
)
from genui_svg_render._containers import share
from genui_svg_render._values import JSFunction

# More steps than any input here takes, so only the size can run out.
ENOUGH_STEPS: Final = 1_000_000

THOUSAND_ZEROS: Final = [0] * 1000
LONG_TEXT: Final = "x" * 1000


def nested_list(levels: int) -> list[object]:
    """Make a list inside a list, and so on, with a 1 in the middle.

    Args:
        levels: How many lists there are around the 1.

    Returns:
        The outermost list.

    """
    value: list[object] = [1]
    for _ in range(levels - 1):
        value = [value]
    return value


# Four ways for a short expression to make a long text or list, each through different
# code. The number is the largest piece that way can make at once.
@pytest.mark.parametrize(
    ("source", "largest_piece"),
    [
        pytest.param(
            "items.flatMap(() => zeros).length", 1000, id="flatMap returning an array"
        ),
        pytest.param(
            "JSON.stringify(items, (key, v) => key === '' ? v : long)",
            1000,
            id="a replacer returning a long text",
        ),
        pytest.param(
            "JSON.stringify(items.map(() => keyed))",
            1001,
            id="a long key on an object shown many times",
        ),
        pytest.param(
            "JSON.stringify(items.map(() => nested), null, 10)",
            2 * 10 * 51,
            id="indentation of nested arrays",
        ),
    ],
)
def test_text_and_items_are_charged_as_they_are_made(
    source: str, largest_piece: int
) -> None:
    """A short expression could fill gigabytes before its result was charged.

    Charged piece by piece, it goes past its limit by one piece at most. Charged at the
    end, it would go past by all of them.
    """
    # Arrange: 100 items with about 1,000 characters or items each, and room for a
    # quarter of them.
    scope = {
        "items": [0] * 100,
        "zeros": THOUSAND_ZEROS,
        "long": LONG_TEXT,
        "keyed": {LONG_TEXT: 1},
        "nested": nested_list(50),
    }
    budget = Budget(steps=ENOUGH_STEPS, size=25_000)

    # Act: run it until it's refused. A refusal alone proves little here, since charging
    # at the end refuses as well, only too late.
    with pytest.raises(ExprError) as refusal:
        eval_expr(source, scope, budget)

    # Assert: refused for the work, and past the limit by one piece at most. The budget
    # goes below zero by exactly what was made too much, so it shows when the charge
    # came.
    assert refusal.value.code is RefusalCode.TOO_MUCH_WORK
    assert 0 < -budget.size <= largest_piece


def test_template_literal_is_charged_before_it_is_built() -> None:
    """One long text can stand in a short template literal hundreds of times.

    A refusal that comes after the text is built looks the same from outside, but by
    then a drawing has already taken all of that memory.
    """
    # Arrange: a text of a million characters, used 200 times, so 200 MB if it's built.
    scope = {"long": "x" * 1_000_000}
    source = "`" + "${long}" * 200 + "`"

    # Act: evaluate it while Python counts the memory it takes, until it's refused.
    tracemalloc.start()
    try:
        with pytest.raises(ExprError) as refusal:
            eval_expr(source, scope)
        _, most_bytes = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    # Assert: refused for the work, having taken a small part of that memory.
    assert refusal.value.code is RefusalCode.TOO_MUCH_WORK
    assert most_bytes < 20_000_000


# One case for each piece of code that goes through a whole value: measuring it, turning
# it into text, flattening it, and writing it as JSON, where each level adds two
# brackets.
@pytest.mark.parametrize(
    ("source", "expected"),
    [
        pytest.param("deep.length", 1.0, id="its size counted"),
        pytest.param("`${deep}`", "1", id="as text"),
        pytest.param("deep.flat(Infinity)", [1.0], id="flat"),
        pytest.param(
            "JSON.stringify(deep).length", 2 * 20_000 + 1.0, id="JSON.stringify"
        ),
    ],
)
def test_deeply_nested_value_needs_no_python_stack(
    source: str, expected: object
) -> None:
    """Python stops at about 1,000 calls inside each other, far sooner than JavaScript.

    So nothing that goes through a value may do it by calling itself.
    """
    # Arrange: 20,000 lists inside each other, about 20 times what Python allows, so a
    # function that calls itself for each level can't get through.
    scope = {"deep": nested_list(20_000)}

    # Act: use the whole value in this case's way, each of which has to visit every
    # level.
    value = eval_expr(source, scope)

    # Assert: the right result. A RecursionError would have ended the test before this
    # line, and stopping early to avoid one would give a wrong result.
    assert value == expected


def test_nested_value_comes_back_whole() -> None:
    """A result is turned into Python's lists without recursion too.

    The evaluator may handle a deep value well and still fail at the last step, when the
    caller gets the result.
    """
    # Arrange: 20,000 lists inside each other, about 20 times what Python allows.
    scope = {"deep": nested_list(20_000)}

    # Act: pass them straight through, so the only work is turning them into the
    # library's values and back.
    value = eval_expr("deep", scope)

    # Assert: every level is there, with the 1 in the middle. They're counted in a loop
    # because comparing with == would itself use up Python's stack.
    levels = 0
    while isinstance(value, list):
        (value,) = value
        levels += 1
    assert (levels, value) == (20_000, 1.0)


def test_calls_past_python_s_stack_are_refused() -> None:
    """A caller deep in its own calls gets a refusal, not a RecursionError.

    A program that keeps a drawing's source when it is refused would otherwise fail on
    one it cannot run.
    """
    # Arrange: a function that calls itself 60 times, which a drawing may do.
    source = "((f) => f(f, 60))((f, n) => n ? f(f, n - 1) : 1)"

    # Act: run it with room for too few calls, then with the usual room.
    with pytest.raises(ExprError) as refusal:
        run_with_room_for(50, lambda: eval_expr(source))
    usual = eval_expr(source)

    # Assert: refused as too deep the first time, and the right answer the second. The
    # second run shows that the drawing itself is fine and only the room was missing.
    assert refusal.value.code is RefusalCode.TOO_DEEP
    assert usual == 1.0


class CountedNames(UserDict[str, object]):
    """Names that count how often someone goes through them.

    Attributes:
        looks: How often that was.

    """

    looks = 0

    def values(self) -> ValuesView[object]:
        """Count one look.

        Returns:
            What the names stand for.

        """
        self.looks += 1
        return super().values()


def test_share_goes_through_the_names_of_a_function_once() -> None:
    """A loop around a drawing can give the same function on thousands of rounds.

    A function can see thousands of names, and no budget counts what marking them takes,
    so it may happen once only.
    """
    # Arrange: a function, and the names it can see, which count the looks.
    names = CountedNames({"a": 1.0, "b": 2.0})
    function = JSFunction(lambda _this, _arguments: 1.0, scope=names)

    # Act: share it as three rounds of a loop do.
    for _ in range(3):
        share(function)

    # Assert: the first round went through the names, and the others did not.
    assert names.looks == 1


def refusal_of(run: Callable[[], object]) -> ExprError:
    """Give the refusal that something ends with.

    Args:
        run: What to call. It must be refused.

    Returns:
        The error, as a caller gets it.

    """
    with pytest.raises(ExprError) as refusal:
        run()
    return refusal.value


def files_kept_by(error: BaseException | None) -> set[str]:
    """List the files whose functions an error keeps alive, with all their values.

    Args:
        error: The error, whose cause and context count too.

    Returns:
        The names of the files.

    """
    if error is None:
        return set()
    frame = error.__traceback__
    files = files_kept_by(error.__cause__) | files_kept_by(error.__context__)
    while frame:
        files.add(Path(frame.tb_frame.f_code.co_filename).name)
        frame = frame.tb_next
    return files


@pytest.mark.parametrize(
    "refuse",
    [
        pytest.param(lambda: refusal_of(lambda: eval_expr("nowhere")), id="eval_expr"),
        pytest.param(
            lambda: refusal_of(lambda: expand_template("{nowhere}")),
            id="expand_template",
        ),
        pytest.param(
            lambda: refusal_of(lambda: genui_svg_to_svg("<svg>{nowhere}</svg>")),
            id="genui_svg_to_svg",
        ),
        pytest.param(
            lambda: drawings_in_answer("<svg>{nowhere}</svg>")[0].error,
            id="drawings_in_answer",
        ),
    ],
)
def test_refusal_keeps_none_of_the_functions_that_ran(
    refuse: Callable[[], ExprError | None],
) -> None:
    """A caller keeps errors for a report, and must not keep the drawings with them.

    Python keeps the functions an error went through, and with them all that the drawing
    had made.
    """
    # Arrange: the drawing above, refused deep inside the evaluator.

    # Act: get the refusal as a caller does, and list what it keeps.
    error = refuse()
    files = files_kept_by(error)

    # Assert: at most this test, and the function that gave the refusal its last form.
    # An error from inside went through the evaluator's own files.
    assert error is not None
    assert error.code is RefusalCode.UNKNOWN_NAME
    assert files <= {Path(__file__).name, "_errors.py"}


def test_refusal_with_a_long_name_keeps_only_its_start() -> None:
    """A name can be as long as the drawing, and an answer can give many refusals.

    Tens of thousands of messages that each quote a long name would fill the memory.
    """
    # Arrange: a name of 100,000 letters.
    name = "n" * 100_000

    # Act: get the refusal, whose message says that there is no such name.
    message = str(refusal_of(lambda: eval_expr(name)))

    # Assert: 200 characters, and the sign that something was left out.
    assert len(message) == 201
    assert message.endswith("n…")


@pytest.mark.parametrize(
    "remake",
    [
        pytest.param(lambda error: pickle.loads(pickle.dumps(error)), id="pickled"),  # noqa: S301
        pytest.param(copy.copy, id="copied"),
    ],
)
def test_refusal_can_leave_its_process(remake: Callable[[ExprError], object]) -> None:
    """Python pickles an error to send it back from a worker process.

    A program that draws in workers, so that it can stop a slow drawing, would lose the
    whole pool at the first refusal if that failed.
    """
    # Arrange: a real refusal, with the message and code the library gives it.
    with pytest.raises(ExprError) as refusal:
        eval_expr("nope")

    # Act: make it again in this row's way.
    remade = remake(refusal.value)

    # Assert: the same kind of error with the same message and code, so a caller can't
    # tell that it came from another process.
    assert isinstance(remade, ExprError)
    assert str(remade) == str(refusal.value)
    assert remade.code is refusal.value.code


def test_values_of_a_scope_become_javascript_s() -> None:
    """A caller passes ordinary Python values and gets ordinary ones back.

    Nobody should have to learn this library's own kinds of value to use it.
    """
    # Arrange: one value of each kind a caller can give, including two that Python and
    # JavaScript see differently: a tuple, and an emoji, which JavaScript counts as two
    # characters.
    scope = {
        "whole": 2,
        "part": 0.5,
        "text": "a😀",
        "pair": (1, None),
        "record": {"b": True, "a": UNDEFINED},
    }

    # Act: return them all, along with a sum, a length, and a type, to show what they
    # were while the expression ran.
    value = eval_expr(
        "[whole + part, text.length, text, pair, record, typeof whole]", scope
    )

    # Assert: what a Python caller expects back. The length of 3 shows that the emoji
    # was two units inside, though it comes out whole.
    assert value == [
        2.5,
        3.0,
        "a😀",
        [1.0, None],
        {"b": True, "a": UNDEFINED},
        "number",
    ]


class _Name(StrEnum):
    """A text of a caller's own type."""

    A = "a"


class _Size(float):
    """A number of a caller's own type, as numpy's ``float64`` is."""


def test_values_of_a_caller_s_own_types_are_ordinary() -> None:
    """A number or text of a subclass equals the same one in the drawing.

    JavaScript compares types first with ``===``. A value that kept its Python type
    would look right in the picture and still take the wrong branch of a condition.
    """
    # Arrange: a number, a text and an integer too large for a float, none of them of
    # the exact types the evaluator works with.
    scope = {"size": _Size(1), "name": _Name.A, "huge": -(10**400)}

    # Act: compare each with an ordinary value, also through a method of an array.
    value = eval_expr(
        "[size === 1, name === 'a', ['a'].includes(name), huge === -Infinity]", scope
    )

    # Assert: all equal. The last is infinity because JavaScript reads such a number so.
    assert value == [True, True, True, True]


class _Row(Mapping[str, object]):
    """A mapping that makes its value anew each time it is read, as some do."""

    def __init__(self, number: int) -> None:
        """Remember the number that the row's list will hold.

        Args:
            number: The number.

        """
        self._number = number

    def __getitem__(self, key: str) -> object:
        """Make the row's list.

        Args:
            key: The key, which is not looked at: there is only one.

        Returns:
            A new list each time, so that no two reads give the same object.

        """
        return [self._number]

    def __iter__(self) -> Iterator[str]:
        """Give the one key.

        Returns:
            An iterator over it.

        """
        return iter(["v"])

    def __len__(self) -> int:
        """Count the one key.

        Returns:
            1, always.

        """
        return 1


def test_rows_that_make_their_values_when_read_keep_them() -> None:
    """Each row's own data reaches the drawing, not another row's.

    Lists already seen are remembered by their address in memory, which Python gives to
    a new list as soon as the old one is gone. The drawing would then show wrong numbers
    with nothing to warn of it.
    """
    # Arrange: rows whose lists are gone as soon as they have been read, unless the
    # library holds on to them. Twenty are enough for Python to use an address again.
    rows = [_Row(number) for number in range(20)]

    # Act: read the one number of each row.
    value = eval_expr("rows.map((row) => row.v[0])", {"rows": rows})

    # Assert: every row has its own number, in order.
    assert value == [float(number) for number in range(20)]


def test_value_shared_in_a_scope_stays_one_value() -> None:
    """``a === b`` holds for one list under two names, and not for two equal lists.

    Turning the caller's values into the library's own is where this could be lost, if a
    list were copied once for each name.
    """
    # Arrange: the same list under two names, and a third that only looks the same.
    shared = [1]

    # Act: compare both pairs in one expression, so they come from one conversion of the
    # scope.
    value = eval_expr("[a === b, a === c]", {"a": shared, "b": shared, "c": [1]})

    # Assert: only the shared one is the same. Copying each value separately would give
    # False twice, and comparing contents would give True twice.
    assert value == [True, False]


# A kind of object that JavaScript has nothing like, a key that isn't text inside a
# list, so not on the surface, and a function, which would let a drawing call the
# caller's code.
@pytest.mark.parametrize(
    "scope",
    [
        pytest.param({"x": object()}, id="an unknown type"),
        pytest.param({"x": [{1: "a"}]}, id="a key that is not text"),
        pytest.param({"x": len}, id="a function"),
    ],
)
def test_scope_with_an_unusable_value_is_a_caller_s_mistake(
    scope: dict[str, object],
) -> None:
    """That is not the drawing's fault, so it is not reported as a refusal.

    Someone who handles refusals by showing the drawing's source would otherwise never
    learn that their own program is wrong.
    """
    # Arrange: an expression that uses no value at all, so the mistake has to be found
    # every time and not only when a drawing happens to touch it.
    source = "1"

    # Act and Assert: a TypeError, which code that handles refusals doesn't catch.
    with pytest.raises(TypeError):
        eval_expr(source, scope)


def test_budget_that_is_not_a_number_refuses() -> None:
    """A mistake in working out a budget must not turn the limit off.

    Every comparison with NaN is false, so a check for less than zero would let a
    runaway drawing go on for ever.
    """
    # Arrange: a budget as a caller's sum could leave it, such as infinity minus
    # infinity. It isn't an int, which a caller without a type checker won't notice.
    budget = Budget(steps=math.nan, size=1000)  # type: ignore[arg-type]

    # Act: evaluate the smallest expression, which any real budget allows.
    with pytest.raises(ExprError) as refusal:
        eval_expr("1", {}, budget)

    # Assert: refused for the work, the same as with nothing left.
    assert refusal.value.code is RefusalCode.TOO_MUCH_WORK


def test_value_that_holds_itself_is_refused() -> None:
    """Counting its size would never end.

    A caller's data can contain such a loop by accident, and the program would hang
    instead of getting an answer.
    """
    # Arrange: a list that contains itself. Only a caller can make one, since no
    # expression can.
    loop: list[object] = []
    loop.append(loop)

    # Act: use it in a way that needs its size, and keep the refusal. Without a limit on
    # depth, this would never return.
    with pytest.raises(ExprError) as refusal:
        eval_expr("[loop].length", {"loop": loop})

    # Assert: refused as too deep, like any other value that goes on too far, so the
    # caller needs no special case for it.
    assert refusal.value.code is RefusalCode.TOO_DEEP


def test_undefined_is_one_false_value() -> None:
    """A caller can test a result with ``is`` and with ``if``.

    It has to differ from None, which stands for JavaScript's null, and there must be
    only one of it.
    """
    # Arrange: a property that doesn't exist, the usual way for undefined to appear in a
    # drawing.
    source = "({}).missing"

    # Act: read it with the public function, whose result is what a caller tests.
    value = eval_expr(source)

    # Assert: it's the very object the package exports, it counts as false, and it has a
    # readable name in messages. An object that was equal but not the same would break a
    # caller's "is".
    assert value is UNDEFINED
    assert not value
    assert repr(value) == "UNDEFINED"


def test_random_numbers_leave_the_caller_s_alone() -> None:
    """A drawing doesn't change what Python's own ``random`` gives next.

    A program sets a seed to get the same numbers each time. A drawing that took some of
    them would change every result after it.
    """
    # Arrange: the number that comes first after a seed, when nothing happens between.
    random.seed(1)
    first = random.random()  # noqa: S311

    # Act: set the same seed, let a drawing take a random number, then take one here.
    random.seed(1)
    eval_expr("Math.random()")
    after_a_drawing = random.random()  # noqa: S311

    # Assert: still the first one, so the drawing took its number from somewhere else.
    assert after_a_drawing == first


def test_random_numbers_are_between_zero_and_one() -> None:
    """``Math.random`` has no fixed result, so no shared case can hold it.

    A drawing that uses it counts on that range, for example to pick an item from a
    list, where 1 itself would be past the end.
    """
    # Arrange: an expression that takes 20 numbers, because a single one can't show that
    # they change.
    source = "Array.from({length: 20}, () => Math.random())"

    # Act: take them all in one call, the way a drawing with many items does.
    values = eval_expr(source)

    # Assert: each is in range, 1 itself excluded, and they aren't all the same. Twenty
    # equal ones by chance are practically impossible. This doesn't check how evenly
    # they are spread.
    assert isinstance(values, list)
    assert all(0 <= value < 1 for value in values)
    assert len(set(values)) > 1
    assert math.isfinite(sum(values))
