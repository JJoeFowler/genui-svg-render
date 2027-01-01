"""Evaluates the JavaScript expressions ChatGPT writes inside its drawing templates.

Such as ``{x}``, ``{i===0 ? 5 : 3}``, ``{`M${x-20} 65`}``, ``{["a","b"][i]}`` and
``{arr.map((v,i) => v*i)}``. It never turns text into Python code. An expression reaches
only the names it is given, a few harmless global ones, and a list of methods. It can
change what it made itself and nothing else. A budget limits the work, so a runaway
drawing is refused instead of stalling the program.
"""

from collections.abc import Mapping

from genui_svg_render._budget import Budget, drawing_budget
from genui_svg_render._convert import scope_from_python, to_python
from genui_svg_render._errors import refusing
from genui_svg_render._evaluator import evaluate
from genui_svg_render._text import to_units


@refusing
def eval_expr(
    source: str,
    scope: Mapping[str, object] | None = None,
    budget: Budget | None = None,
) -> object:
    """Give the value of one JavaScript expression.

    Args:
        source: The expression.
        scope: The names it can see, such as ``{"x": 64, "i": 0}``. The values may be
            None, ``UNDEFINED``, booleans, numbers, text, and lists, tuples or
            dictionaries of them. A whole number too large for a ``float`` counts as
            infinity, as it does in JavaScript.
        budget: How much work it may do, which running it uses up; a fresh
            ``drawing_budget()`` when left out.

    Returns:
        The value. A number is always a ``float``, an array a ``list``, an object a
        ``dict``, ``null`` is None and ``undefined`` is ``UNDEFINED``. A function, or a
        global object such as ``Math``, comes back as an object of this package that a
        caller can do nothing with.

    Raises:
        ExprError: If the expression is not supported, may not do what it does, or
            costs too much.
        TypeError: If the scope holds a value of another kind.

    Example:
        >>> eval_expr("[10, 20][i] + x", {"i": 1, "x": 0.5})
        20.5

    """
    value = evaluate(
        to_units(source),
        scope_from_python(scope or {}),
        drawing_budget() if budget is None else budget,
    )
    return to_python(value)
