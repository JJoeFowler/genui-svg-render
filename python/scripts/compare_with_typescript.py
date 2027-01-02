"""Runs random expressions and drawings in both packages and compares them.

    npm run build                                                 (in typescript/)
    uv run --locked python scripts/compare_with_typescript.py     (in python/)

The shared cases hold what someone thought of. This finds what nobody did. For every
input both packages must give the same result or refusal code, and have the same budget
left over. It prints each difference, the shortest input first, and exits with 1 when
there is one. The same seed gives the same inputs.

It is not part of the tests, because it needs Node.js and takes a while.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from genui_svg_render import Budget, ExprError, to_valid_svg
from genui_svg_render._answer import find_drawings
from genui_svg_render._containers import JSSet, ListIterator, Scope
from genui_svg_render._convert import scope_from_python
from genui_svg_render._definitions import Surroundings
from genui_svg_render._evaluator import evaluate
from genui_svg_render._renderer import read_template, run_template
from genui_svg_render._standalone import SvgOptions
from genui_svg_render._text import from_units, to_units
from genui_svg_render._values import (
    UNDEFINED,
    EmptyPlaces,
    JSArray,
    JSFunction,
    JSNamespace,
    JSObject,
    Value,
)

TYPESCRIPT_FOLDER = Path(__file__).resolve().parents[2] / "typescript"

# How many inputs one run of Node.js makes; each run has a seed of its own.
INPUTS_PER_RUN = 5_000
SHOWN_DIFFERENCES = 20


@dataclass(frozen=True)
class Difference:
    """One input the packages do not agree on.

    Attributes:
        source: The input.
        typescript: What TypeScript gave.
        python: What Python gave.

    """

    source: str
    typescript: str
    python: str


def encode(value: Value) -> object:
    """Write a value as ``random-drawings.js`` does, to compare the two.

    Args:
        value: The evaluator's value.

    Returns:
        What JSON would hold for it, with a tag for what it cannot hold.

    """
    if value is UNDEFINED:
        return {"$undefined": True}
    if isinstance(value, JSFunction):
        return {"$function": True}
    if isinstance(value, JSSet | ListIterator | EmptyPlaces):
        return {"$other": True}
    if isinstance(value, JSNamespace):
        return {"$math": True}
    if isinstance(value, float):
        if math.isnan(value):
            return {"$number": "NaN"}
        if math.isinf(value):
            return {"$number": "Infinity" if value > 0 else "-Infinity"}
        if value == 0 and math.copysign(1, value) < 0:
            return {"$number": "-0"}
        return value
    if isinstance(value, str):
        return from_units(value)
    if isinstance(value, JSArray):
        return [encode(item) for item in value]
    if isinstance(value, JSObject):
        pairs = value.listed_items()
        return {"$object": [[from_units(key), encode(item)] for key, item in pairs]}
    return value


def decode(value: Any) -> Any:
    """Read a value that ``encode`` or ``random-drawings.js`` wrote.

    Args:
        value: The JSON value; no function or ``Math`` in it.

    Returns:
        The value for ``eval_expr``.

    """
    match value:
        case list():
            return [decode(item) for item in value]
        case {"$undefined": True}:
            return UNDEFINED
        case {"$number": str(name)}:
            return float(name)
        case {"$object": list(pairs)}:
            return {key: decode(item) for key, item in pairs}
    return value


def as_text(outcome: object) -> str:
    """Write an outcome so that equal ones have equal text.

    Args:
        outcome: A JSON value.

    Returns:
        Its JSON, with every number as a float: Node.js writes 1 where Python has 1.0.
        ``true`` stays apart from 1.

    """

    def with_floats(value: object) -> object:
        """Turn every number in a value into a float.

        Args:
            value: A value of the kinds JSON has.

        Returns:
            The same value with floats, at every depth.

        """
        match value:
            case bool() | str() | None:
                return value
            case int():
                return float(value)
            case list():
                return [with_floats(item) for item in value]
            case dict():
                return {key: with_floats(item) for key, item in value.items()}
        return value

    return json.dumps(with_floats(outcome), ensure_ascii=True)


def run_in_python(kind: str, source: str, limit: int, scope: Scope) -> object:
    """Run one input as ``random-drawings.js`` ran it.

    Args:
        kind: ``expression``, ``template`` or ``answer``.
        source: The input.
        limit: How many steps and how much size it may spend.
        scope: The names an expression can see.

    Returns:
        Its result or refusal code, and the budget left. Less than 0 counts as 0: how
        far a budget is overdrawn depends on how the last charges are put together.

    """
    if kind == "answer":
        return {"result": run_answer(source, limit, scope)}
    budget = Budget(steps=limit, size=limit)
    units = to_units(source)
    outcome: dict[str, object]
    try:
        if kind == "expression":
            outcome = {"result": encode(evaluate(units, scope, budget))}
        else:
            markup = from_units(
                run_template(read_template(units), budget, Surroundings({}))
            )
            outcome = {"result": to_valid_svg(markup)}
    except ExprError as refusal:
        outcome = {"refuses": refusal.code.value}
    return {**outcome, "left": left_over(budget.steps, budget.size)}


def left_over(steps: int, size: int) -> list[int]:
    """Say what is left of a budget, for a comparison.

    Args:
        steps: The steps left, below 0 when more were asked for.
        size: The size left, likewise.

    Returns:
        Both, with 0 for less than 0. When the steps ran out, only that is compared:
        this package takes the steps of several parts of an expression at once, so it
        can end before a charge for size that the other one still makes.

    """
    return [0, 0] if steps < 0 else [steps, max(0, size)]


def run_answer(source: str, limit: int, scope: Scope) -> object:
    """Convert the drawings of one answer.

    Args:
        source: The answer.
        limit: How many steps each drawing may take.
        scope: The names its drawings can see.

    Returns:
        Each drawing's place, counted in UTF-16 units, with its SVG or refusal code.

    """
    return [
        [
            len(to_units(source[: drawing.start])),
            len(to_units(source[: drawing.end])),
            drawing.svg
            if drawing.error is None
            else {"refuses": drawing.error.code.value},
        ]
        for drawing in find_drawings(source, SvgOptions(), scope, limit)
    ]


def compare_run(seed: int, count: int) -> tuple[int, list[Difference]]:
    """Make one run's inputs in Node.js and compare them.

    Args:
        seed: The run's seed.
        count: How many expressions to make.

    Returns:
        How many inputs were compared, and the differences.

    Raises:
        RuntimeError: If Node.js is missing or its script fails.

    """
    node = shutil.which("node")
    if node is None:
        raise RuntimeError("Node.js is needed and was not found")
    script = TYPESCRIPT_FOLDER / "scripts" / "random-drawings.js"
    made = subprocess.run(  # noqa: S603 - this repository's own script
        [node, str(script), str(seed), str(count)],
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    if made.returncode != 0:
        raise RuntimeError(f"random-drawings.js failed:\n{made.stderr}")

    # Split at "\n" only; splitlines() would break a line at characters in a source.
    first, *lines = made.stdout.rstrip("\n").split("\n")
    names = decode(json.loads(first))
    scope = scope_from_python(names)
    differences: list[Difference] = []
    for line in lines:
        case = json.loads(line)
        expected = {
            key: case[key] for key in ("result", "refuses", "left") if key in case
        }
        if "left" in expected:
            expected["left"] = left_over(*expected["left"])
        actual = run_in_python(case["kind"], case["source"], case["limit"], scope)
        if as_text(actual) != as_text(expected):
            differences.append(
                Difference(case["source"], as_text(expected), as_text(actual))
            )
    return len(lines), differences


def main(arguments: Sequence[str] | None = None) -> int:
    """Compare as many inputs as asked.

    Args:
        arguments: The command line's, or None to read them from there.

    Returns:
        The exit code: 1 when there is a difference.

    """
    parser = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    parser.add_argument("--seed", type=int, default=1, help="which inputs to make")
    parser.add_argument(
        "--count", type=int, default=100_000, help="how many expressions to make"
    )
    options = parser.parse_args(arguments)

    runs = math.ceil(options.count / INPUTS_PER_RUN)
    seeds = [options.seed * 1_000_003 + run for run in range(runs)]
    # Half the processors: each run is a Node.js process and then a Python one.
    workers = max(1, (os.cpu_count() or 2) // 2)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(compare_run, seeds, [INPUTS_PER_RUN] * runs))

    compared = sum(count for count, _ in results)
    differences = [found for _, some in results for found in some]
    # A source can hold characters that a Windows console has no way to show.
    sys.stdout.reconfigure(errors="backslashreplace")  # type: ignore[union-attr]
    differences.sort(key=lambda difference: len(difference.source))
    for difference in differences[:SHOWN_DIFFERENCES]:
        print(f"{difference.source!r}")
        print(f"  TypeScript: {difference.typescript[:300]}")
        print(f"  Python:     {difference.python[:300]}")
    print(f"{compared:,} inputs compared, {len(differences):,} different")
    return 1 if differences else 0


if __name__ == "__main__":
    sys.exit(main())
