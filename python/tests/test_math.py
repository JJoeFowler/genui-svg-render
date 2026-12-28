"""``Math`` and numbers as text, checked directly against the shared cases' values.

The cases run through the evaluator too. Here a wrong digit points at the function that
made it.
"""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Final

import pytest
from case_format import decode, is_same

from genui_svg_render import _math, _numbers

CASES_FOLDER: Final = Path(__file__).resolve().parents[2] / "cases" / "expressions"


def shared_case(file_name: str, case_name: str) -> list[tuple[list[object], object]]:
    """Read a case that applies one function to a list of inputs.

    Args:
        file_name: The case file.
        case_name: The case's name.

    Returns:
        Each input, as a list of arguments, with its expected result.

    """
    for line in (CASES_FOLDER / file_name).read_text(encoding="utf-8").split("\n"):
        if f'"{case_name}"' in line:
            case = json.loads(line)
            inputs = decode(case["scope"]["xs"], undefined=None)
            results = decode(case["value"], undefined=None)
            assert isinstance(inputs, list)
            assert isinstance(results, list)
            return [
                (item if isinstance(item, list) else [item], result)
                for item, result in zip(inputs, results, strict=True)
            ]
    raise AssertionError(f"No case named {case_name}")


@pytest.mark.parametrize(
    ("case_name", "function"),
    [
        pytest.param(f"math-{name}-gives-the-exact-last-digit", function, id=name)
        for name, function in (
            ("sin", _math.sin),
            ("cos", _math.cos),
            ("tan", _math.tan),
            ("asin", _math.asin),
            ("acos", _math.acos),
            ("atan", _math.atan),
            ("atan2", _math.atan2),
            ("exp", _math.exp),
            ("expm1", _math.expm1),
            ("log", _math.log),
            ("log1p", _math.log1p),
            ("log2", _math.log2),
            ("log10", _math.log10),
            ("sinh", _math.sinh),
            ("cosh", _math.cosh),
            ("tanh", _math.tanh),
            ("asinh", _math.asinh),
            ("acosh", _math.acosh),
            ("atanh", _math.atanh),
            ("cbrt", _math.cbrt),
            ("hypot", _math.hypot),
        )
    ]
    + [
        pytest.param(f"math-{name}-keeps-signs-and-infinities", function, id=name)
        for name, function in (
            ("round", _math.round_half_up),
            ("floor", _math.floor),
            ("ceil", _math.ceil),
            ("trunc", _math.trunc),
            ("sign", _math.sign),
        )
    ]
    + [
        pytest.param("math-fround-rounds-to-a-single", _math.to_single, id="to_single"),
        pytest.param("math-sqrt-of-a-negative-is-nan", _math.sqrt, id="sqrt"),
    ],
)
def test_math_function_gives_the_last_digit_of_node(
    case_name: str, function: Callable[..., float]
) -> None:
    """Python's own ``math`` rounds many of these differently from JavaScript.

    A drawing writes the digits into its SVG, so one that differs changes the output.
    The inputs reach every branch of each function.
    """
    # Arrange: the inputs of one shared case, with what Node.js gave for each. They come
    # from there and not from this library, so a mistake here can't also be in the
    # expected values.
    rows = shared_case("math.jsonl", case_name)

    # Act: call the function directly, without the evaluator, so that a wrong digit can
    # only come from it.
    results = [function(*(float(str(x)) for x in arguments)) for arguments, _ in rows]

    # Assert: the same double each time. They're compared as text because == can't tell
    # zero from negative zero and never finds two NaNs equal.
    expected = [result for _, result in rows]
    assert [repr(x) for x in results] == [repr(float(str(x))) for x in expected]


@pytest.mark.parametrize(
    ("case_name", "function"),
    [
        pytest.param(
            "writes-every-size-of-number-as-text",
            _numbers.number_to_text,
            id="number_to_text",
        ),
        pytest.param(
            "rounds-to-fixed-from-the-exact-value", _numbers.to_fixed, id="to_fixed"
        ),
        pytest.param(
            "rounds-to-precision-from-the-exact-value",
            _numbers.to_precision,
            id="to_precision",
        ),
        pytest.param(
            "reads-text-as-a-number",
            lambda text: [
                _numbers.text_to_number(text),
                _numbers.parse_float(text),
                _numbers.text_to_number(text),
            ],
            id="text_to_number",
        ),
    ],
)
def test_number_function_agrees_with_node(
    case_name: str, function: Callable[..., object]
) -> None:
    """Python lays out, rounds and reads numbers by other rules than JavaScript.

    Python writes the number one as 1.0, for example, where JavaScript writes 1. Each
    such difference would show up in a label or a coordinate.
    """
    # Arrange: the inputs of one shared case, with what Node.js gave for each, so the
    # expected values don't come from this library.
    rows = shared_case("numbers.jsonl", case_name)

    # Act: call the function directly on every input. Whole numbers are made floats
    # first, since JavaScript has only that kind of number.
    results = [
        function(*(float(x) if isinstance(x, int) else x for x in arguments))
        for arguments, _ in rows
    ]

    # Assert: the same text or number each time, by the comparison the shared cases use,
    # which tells zero from negative zero.
    assert all(
        is_same(result, expected)
        for result, (_, expected) in zip(results, rows, strict=True)
    )
