"""The limit on how much work one drawing may do.

Every charge here is the same as in the TypeScript package, to the unit, so both refuse
the same drawings and the shared cases about limits hold for both.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from genui_svg_render._errors import ExprError, RefusalCode

_DRAWING_STEPS = 2_000_000
_DRAWING_SIZE = 2_000_000

# How many characters a built-in may compare, search or read as a number for one unit of
# size. It does that far faster than an expression makes characters, so an ordinary
# label costs nothing extra; only long text looked at over and over adds up.
CHARACTERS_PER_UNIT = 64

# How many names may be copied into a new scope for one unit of size; real drawings have
# a few.
_NAMES_PER_UNIT = 8


@dataclass(eq=False)
class Budget:
    """How much work a drawing may still do. Running the drawing uses it up.

    One budget is shared by every expression and loop of a drawing, so a template cannot
    get round it by splitting the work into many small expressions. A budget belongs to
    one drawing and one thread.

    Attributes:
        steps: Syntax-tree nodes and loop rounds still allowed.
        size: Array items and characters still allowed to be made.
        depth: How deeply arrow functions are calling each other right now.

    """

    steps: int
    size: int
    depth: int = 0
    # What the evaluator keeps for this drawing, such as its expressions already parsed.
    _cache: dict[str, object] = field(default_factory=dict, init=False, repr=False)


def drawing_budget() -> Budget:
    """Make a fresh budget for one drawing.

    Returns:
        Two million of each: far above what real drawings need, the busiest one seen
        used most of its size and a tenth of its steps, and low enough to stop a runaway
        one within seconds.

    """
    return Budget(steps=_DRAWING_STEPS, size=_DRAWING_SIZE)


def spend(budget: Budget, size: int = 0) -> None:
    """Take one step and some size from a budget.

    Args:
        budget: The drawing's budget.
        size: How many items or characters are about to be made.

    Raises:
        ExprError: If either has run out.

    """
    budget.steps -= 1
    budget.size -= size
    # Written this way round, a budget that is not a number is refused as well.
    if not (budget.steps >= 0 and budget.size >= 0):
        raise out_of_budget()


def out_of_budget() -> ExprError:
    """Make the error for a budget that has run out.

    Returns:
        The error, to be raised.

    """
    return ExprError("The drawing needs too much work", RefusalCode.TOO_MUCH_WORK)


def charge_scan(budget: Budget, characters: int) -> None:
    """Charge for looking at text without making any, before it happens.

    Args:
        budget: The drawing's budget.
        characters: How many characters; too few to matter are free, step included.

    Raises:
        ExprError: If the budget runs out.

    """
    if characters >= CHARACTERS_PER_UNIT:
        spend(budget, characters // CHARACTERS_PER_UNIT)


def charge_names(budget: Budget, names: int) -> None:
    """Charge for copying names into the scope of a call or a loop round.

    A function may have hundreds of thousands of parameters, and every call copies them.

    Args:
        budget: The drawing's budget.
        names: How many names; too few to matter are free, step included.

    Raises:
        ExprError: If the budget runs out.

    """
    if names >= _NAMES_PER_UNIT:
        spend(budget, names // _NAMES_PER_UNIT)
