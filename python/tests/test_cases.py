"""Runs the shared cases in ``cases/`` against this library.

They hold the behavior every implementation must have, so a test belongs there, and not
here, whenever it can be written as an input and what it must give; ``cases/README.md``
describes the format.
"""

import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Final

import pytest
from case_format import (
    Implementation,
    LoadedCase,
    Refusal,
    WithBudgetLeft,
    expected_outcome,
    is_same,
    load_cases,
    run_case,
)

from genui_svg_render import (
    UNDEFINED,
    Budget,
    ExprError,
    SvgOptions,
    drawings_in_answer,
    eval_expr,
    expand_template,
    genui_svg_to_svg,
    to_valid_svg,
)
from genui_svg_render._builtins import make_globals
from genui_svg_render._methods import ARRAY_METHODS, NUMBER_METHODS, STRING_METHODS
from genui_svg_render._own_methods import PLACES_METHODS, SET_METHODS
from genui_svg_render._text import to_units
from genui_svg_render._values import JSFunction, JSNamespace, JSObject, Value

CASES_FOLDER: Final = Path(__file__).resolve().parents[2] / "cases"

# A refusal must come this soon. The slowest runs over a million small functions first,
# which takes Python 7 seconds, or more on a busy computer. A real hang takes minutes.
MAXIMUM_REFUSAL_SECONDS: Final = 30.0

CASES: Final = load_cases(CASES_FOLDER)


def code_if_refused(run: Callable[[], object]) -> object:
    """Call the library, giving a refusal as its code.

    Args:
        run: The call.

    Returns:
        What it returned, or the refusal's code. Any other error goes through, since a
        refusal must be an ``ExprError``.

    """
    try:
        return run()
    except ExprError as refusal:
        return Refusal(refusal.code.value)


def settings_from(options: dict[str, Any]) -> dict[str, Any]:
    """Turn a case's options into what the library's functions take.

    Args:
        options: The options, named as in TypeScript.

    Returns:
        ``options``, for the color and font, and ``max_steps`` when the case has it.

    """
    looks = {key: value for key, value in options.items() if key != "maxSteps"}
    settings: dict[str, Any] = {"options": SvgOptions(**looks)}
    if "maxSteps" in options:
        settings["max_steps"] = options["maxSteps"]
    return settings


def find_drawings(
    answer: str, scope: dict[str, object], options: dict[str, Any]
) -> object:
    """Convert the drawings of an answer.

    Args:
        answer: The answer.
        scope: Names its drawings can see.
        options: The color, the font and the limit on steps.

    Returns:
        A list as a case writes it. Its places count UTF-16 units, as every case does,
        where the library counts the characters of a Python string.

    """
    found: list[dict[str, object]] = []
    drawings = drawings_in_answer(answer, scope=scope, **settings_from(options))
    for drawing in drawings:
        place: dict[str, object] = {
            "start": len(to_units(answer[: drawing.start])),
            "end": len(to_units(answer[: drawing.end])),
        }
        if drawing.error is None:
            found.append({**place, "svg": drawing.svg})
        else:
            found.append({**place, "refuses": drawing.error.code.value})
    return found


def with_budget(limits: dict[str, int], run: Callable[[Budget], object]) -> object:
    """Call the library with a budget, and note what is left of it.

    Args:
        limits: The steps and the size. What is left of each is put there afterwards.
        run: The call.

    Returns:
        What it returned, or the refusal's code.

    """
    budget = Budget(**limits)
    outcome = code_if_refused(lambda: run(budget))
    limits.update(steps=budget.steps, size=budget.size)
    return outcome


LIBRARY: Final = Implementation(
    undefined=UNDEFINED,
    evaluate=lambda source, scope, limits: with_budget(
        limits, lambda budget: eval_expr(source, scope, budget)
    ),
    expand=lambda markup, scope, limits: with_budget(
        limits, lambda budget: expand_template(markup, budget, scope=scope)
    ),
    make_valid=lambda markup, options: code_if_refused(
        lambda: to_valid_svg(markup, SvgOptions(**options))
    ),
    draw=lambda markup, scope, options: code_if_refused(
        lambda: genui_svg_to_svg(markup, scope=scope, **settings_from(options))
    ),
    find_drawings=find_drawings,
)


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
def test_shared_case_gives_its_expected_result(case: LoadedCase) -> None:
    """Each case is one thing an implementation must do; its guards line says why.

    These are the cases the TypeScript package runs too, which is what makes the two
    packages draw the same thing.
    """
    # Arrange: what the case file says must happen. It's read before the library runs,
    # so nothing the library does can affect it.
    expected = expected_outcome(CASES_FOLDER, case, UNDEFINED)

    # Act: run the case and time it. The time matters only for refusals, whose purpose
    # is to stop a drawing before it takes too long.
    started_at = time.perf_counter()
    actual = run_case(CASES_FOLDER, case, LIBRARY)
    elapsed_seconds = time.perf_counter() - started_at

    # Assert: the same value, output, or reason, with the case's own explanation shown
    # if it isn't. A refusal must also come in time, since one that takes minutes
    # protects nobody.
    assert is_same(actual, expected), case.guards
    outcome = actual.outcome if isinstance(actual, WithBudgetLeft) else actual
    if isinstance(outcome, Refusal):
        assert elapsed_seconds < MAXIMUM_REFUSAL_SECONDS


def built_ins() -> dict[str, Value]:
    """List every function and constant drawings share, by its full name.

    Returns:
        Them, by names such as ``Math.PI``.

    """
    found: dict[str, Value] = {}
    for name, value in make_globals(Budget(steps=0, size=0)).items():
        # A drawing's own Array.from, Object.fromEntries and JSON.stringify are made for
        # it alone.
        if name not in ("Array", "Object", "JSON"):
            found[name] = value
        if isinstance(value, JSObject):
            properties: dict[str, Value] = value
        elif isinstance(value, JSFunction | JSNamespace):
            properties = value.properties
        else:
            continue
        for key, inner in properties.items():
            if key not in ("from", "fromEntries", "stringify"):
                found[f"{name}.{key}"] = inner
    lists = (
        ARRAY_METHODS,
        STRING_METHODS,
        NUMBER_METHODS,
        SET_METHODS,
        PLACES_METHODS,
    )
    for place, methods in enumerate(lists):
        for name, method in methods.items():
            found[f"list {place}: {name}"] = method
    return found


def test_shared_cases_leave_the_built_ins_unchanged() -> None:
    """No drawing can change what the next one gets.

    Some cases try to, such as borrowing an array method to write to ``Math``. A refusal
    alone would not show that nothing was written first.
    """
    # Arrange: a list of every built-in as it is now. The functions that
    # each drawing gets its own of are left out.
    before = built_ins()

    # Act: run every case in one go, those that try to change a built-in among them.
    # Their results are checked by the test above.
    for case in CASES:
        run_case(CASES_FOLDER, case, LIBRARY)

    # Assert: the same names with the same values. Checking only the values would miss a
    # function that was added.
    after = built_ins()
    assert after.keys() == before.keys()
    assert all(is_same(after[name], value) for name, value in before.items())
