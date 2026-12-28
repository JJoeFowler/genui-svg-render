"""Runs the shared cases in ``cases/`` against this library.

They hold the behavior every implementation must have, so a test belongs there, and not
here, whenever it can be written as an input and what it must give; ``cases/README.md``
describes the format.
"""

import time
from collections.abc import Callable
from pathlib import Path
from typing import Final

import pytest
from case_format import (
    Implementation,
    LoadedCase,
    Refusal,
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
    eval_expr,
    expand_template,
    genui_svg_to_svg,
    to_valid_svg,
)
from genui_svg_render._builtins import make_globals
from genui_svg_render._methods import ARRAY_METHODS, NUMBER_METHODS, STRING_METHODS
from genui_svg_render._values import JSFunction, JSNamespace, JSObject, Value

CASES_FOLDER: Final = Path(__file__).resolve().parents[2] / "cases"

# A refusal must come this soon. The slowest runs two million small functions first,
# which takes Python 2 seconds, or 3 on a busy computer. A real hang takes minutes.
MAXIMUM_REFUSAL_SECONDS: Final = 10.0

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


LIBRARY: Final = Implementation(
    undefined=UNDEFINED,
    evaluate=lambda source, scope, limits: code_if_refused(
        lambda: eval_expr(source, scope, Budget(**limits))
    ),
    expand=lambda markup, limits: code_if_refused(
        lambda: expand_template(markup, Budget(**limits))
    ),
    make_valid=lambda markup, options: code_if_refused(
        lambda: to_valid_svg(markup, SvgOptions(**options))
    ),
    draw=lambda markup, options: code_if_refused(
        lambda: genui_svg_to_svg(markup, SvgOptions(**options))
    ),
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
    if isinstance(actual, Refusal):
        assert elapsed_seconds < MAXIMUM_REFUSAL_SECONDS


def built_ins() -> dict[str, Value]:
    """List every function and constant drawings share, by its full name.

    Returns:
        Them, by names such as ``Math.PI``.

    """
    found: dict[str, Value] = {}
    for name, value in make_globals(Budget(steps=0, size=0)).items():
        # A drawing's own Array.from and JSON.stringify are made for it alone.
        if name not in ("Array", "JSON"):
            found[name] = value
        if isinstance(value, JSObject):
            properties: dict[str, Value] = value
        elif isinstance(value, JSFunction | JSNamespace):
            properties = value.properties
        else:
            continue
        for key, inner in properties.items():
            if key not in ("from", "stringify"):
                found[f"{name}.{key}"] = inner
    for methods in (ARRAY_METHODS, STRING_METHODS, NUMBER_METHODS):
        for name, method in methods.items():
            found[f"{len(methods)} methods: {name}"] = method
    return found


def test_shared_cases_leave_the_built_ins_unchanged() -> None:
    """No drawing can change what the next one gets.

    Some cases try to, such as borrowing an array method to write to ``Math``. A refusal
    alone would not show that nothing was written first.
    """
    # Arrange: a list of every built-in as it is now. Array.from and JSON.stringify are
    # left out, because each drawing gets its own.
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
