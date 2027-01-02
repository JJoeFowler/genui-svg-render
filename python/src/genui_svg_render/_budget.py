"""The limit on how much work one drawing may do.

Every charge here is the same as in the TypeScript package, to the unit, so both refuse
the same drawings and the shared cases about limits hold for both.

These are counted allowances: exact, and the same on every computer and in the
TypeScript package. What they take in seconds and bytes depends on the computer and is
measured nowhere here. The prices below are chosen so that both stay in proportion, and
the documentation says what was measured. A hard limit on time or memory is for the
calling program to set, around the whole conversion.

The rule for every change: whatever loops, copies, sets up, keeps, looks up or writes
something whose amount the drawing decides is charged here first, steps for the time and
size for the memory. These are the places, and what pays for each:

- Expressions and statements: a step for each node, statement, loop round and place in a
  pattern, a hole included; ``charge_function`` for a function made.
- Calls: what the function walks before it runs, and what it gives back (``_calls``, and
  the methods in ``_own_methods``).
- Slow calculations: more steps than one for a power and for each built-in function that
  takes much longer than the others (``_prices``).
- Values: every array, object, text, set and ``Array(n)`` when it is made, a spread for
  what it copies, ``NEW_KEY_COST`` for a property name worked out as the drawing runs,
  and ``logical_size`` for walking one again.
- Scopes: the names copied for a call, a block or a round, and the definitions set up in
  it (``charge_names``).
- The template: the nodes of a body each time it is run (``charge_places``), the list of
  an ``{#each}`` when it is copied, and the names in a ``style``.
- The markup: its own limit while it is written, each long text before it is escaped
  (``charge_scan``), an array or a ``style`` from outside the drawing before it is
  walked, and its length before it is finished as an SVG. What shows nothing is not
  kept.
- A whole answer: ``_ROUND_COST`` for each round kept, a part for each drawing and
  block, and the length of each SVG kept.

What is done only once for a text, such as reading it, is bounded by the longest text
allowed and needs no charge. A whole answer has a single ``Budget``. A drawing gets a
part of what is in it, and never a second object: a function can outlive the loop that
made it, and would go on with the budget of that loop, which nobody counts any more.
"""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field

from genui_svg_render._errors import ExprError, RefusalCode

# How many steps a drawing may take when the caller doesn't say. The library is there to
# show what ChatGPT showed, and its drawings can be elaborate, so this is high on
# purpose: five times what the heaviest real drawing known needs. That is
# cases/gallery/celestial-engine.genui, with 16.7 million. Most need less than a
# hundredth of the limit.
DEFAULT_MAX_STEPS = 85_000_000

# The most the TypeScript package can count exactly.
LARGEST_COUNT = 2**53 - 1

# A size no budget can pay, one more than the TypeScript package can count exactly.
# Whatever is larger or endless is taken for this much.
PAST_ANY_BUDGET = LARGEST_COUNT + 1

# The size of what one drawing may make. It stands for the memory, so unlike the steps
# it is no choice of the caller's.
_MAX_SIZE = 8_000_000

# How many characters a built-in may compare, search or read as a number for one unit of
# size. It does that far faster than an expression makes characters, so an ordinary
# label costs nothing extra; only long text looked at over and over adds up.
CHARACTERS_PER_UNIT = 64

# For ``while_walking`` when a built-in walks everything inside its value.
EVERYTHING = object()

# How many places of a container a built-in may look at, or names it may copy into a new
# scope, for one unit of size.
_PLACES_PER_UNIT = 8

# How many names of a scope are copied at that low price; real drawings have fewer. An
# object with more takes the TypeScript package far longer to copy per name, so each one
# past them costs a whole unit.
_CHEAP_NAMES = 64

# What a function of the drawing costs in size when it is made, besides one for each
# name around it. It keeps all of them as long as it exists, with the scopes they stand
# in, and a loop makes new scopes in every round. That takes up to about 1,400 bytes,
# far more than a small object, so a lower price would let a drawing fill the memory
# with functions that each keep the one before.
_FUNCTION_COST = 24

# What an empty set, or an ``Array(n)`` before it is filled, counts for besides what is
# in it. Each takes a few hundred bytes, and a drawing could keep millions of them in
# one array.
CONTAINER_COST = 8

# What a property name counts for when the drawing works it out as it runs, as in
# ``o[i / 7] = 0`` or ``Object.fromEntries(pairs)``, besides its value. The object keeps
# the name as a text and a place to find it by, about a hundred bytes. A number as the
# name is charged nowhere else as a text, so without this a loop could fill the memory
# with names that count for almost nothing. A name that stands in the drawing's code is
# there only once, however many objects have it.
NEW_KEY_COST = 8


@dataclass(eq=False)
class Budget:
    """How much work a drawing may still do. Running the drawing uses it up.

    One budget is shared by every expression and loop of a drawing, so a template cannot
    get round it by splitting the work into many small expressions. A budget belongs to
    one drawing and one thread.

    Attributes:
        steps: Syntax-tree nodes and loop rounds still allowed.
        size: Array items and characters still allowed to be made.
        depth: How deeply functions are calling each other right now.

    """

    steps: int
    size: int
    depth: int = 0
    # What the evaluator keeps for this drawing, such as its expressions already parsed.
    _cache: dict[str, object] = field(default_factory=dict, init=False, repr=False)
    # Whether the drawing has changed an array or object it made. The stamp is another
    # one after each change: a size worked out before it may be wrong now, because
    # another array can hold the changed one.
    _has_changed: bool = field(default=False, init=False, repr=False)
    _stamp: object = field(default_factory=object, init=False, repr=False)
    # The arrays a built-in is walking now, such as that of a ``map``, and
    # ``EVERYTHING`` while nothing at all may change.
    _walked: list[object] = field(default_factory=list, init=False, repr=False)


def drawing_budget(max_steps: int = DEFAULT_MAX_STEPS) -> Budget:
    """Make a fresh budget for one drawing.

    Args:
        max_steps: How many steps it allows, a whole number from 1 up to 2^53 - 1, the
            last one that the TypeScript package can count down one by one. There is no
            value for "no limit", because a drawing can go on without end.

    Returns:
        The budget.

    Raises:
        TypeError: If ``max_steps`` is no ``int``.
        ValueError: If it is below 1, or 2 to the power of 53 or more.

    """
    if not isinstance(max_steps, int) or isinstance(max_steps, bool):
        raise TypeError(f"max_steps must be a whole number, not {max_steps!r}")
    if not 1 <= max_steps <= LARGEST_COUNT:
        raise ValueError(
            f"max_steps must be a whole number from 1 to {LARGEST_COUNT}, "
            f"not {max_steps}"
        )
    return Budget(steps=max_steps, size=_MAX_SIZE)


def spend(budget: Budget, size: int = 0, steps: int = 1) -> None:
    """Take steps and some size from a budget.

    What can't be paid uses up everything that was left, whether it asks for a little
    too much or for an endless amount, as ``"x".padEnd(Infinity)`` does. So in an answer
    it takes the same share from the drawings after it. A size from ``PAST_ANY_BUDGET``
    up is refused for any budget, and leaves a fixed number: in the TypeScript package
    plain subtraction would leave -Infinity, or round a large number another way than
    here.

    Args:
        budget: The drawing's budget.
        size: How many items or characters are about to be made. An endless number has
            to be given as ``PAST_ANY_BUDGET``.
        steps: How many steps: 1 for nearly everything, and more for a calculation that
            takes as long as several (``_prices``).

    Raises:
        ExprError: If either has run out.

    """
    budget.steps -= steps
    budget.size = budget.size - size if size < PAST_ANY_BUDGET else -PAST_ANY_BUDGET
    # Written this way round, a budget that is not a number is refused as well.
    if not (budget.steps >= 0 and budget.size >= 0):
        raise out_of_budget(budget)


def out_of_budget(budget: Budget) -> ExprError:
    """Make the error for a drawing that needs too much work.

    It takes nothing from the budget and only reads which part ran out. So it is for
    code that has just charged it: a refusal made with this alone would cost less than
    the same one in the TypeScript package.

    Args:
        budget: The drawing's budget.

    Returns:
        The error. When the steps ran out it names the setting that allows more.

    """
    reason = (
        "it makes more than the fixed limit on size allows"
        if budget.steps >= 0
        else "more steps than max_steps allows"
    )
    return ExprError(
        f"The drawing needs too much work: {reason}", RefusalCode.TOO_MUCH_WORK
    )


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


def charge_places(budget: Budget, places: int) -> None:
    """Charge for looking at the places of a container one by one, before it happens.

    Args:
        budget: The drawing's budget.
        places: How many; too few to matter are free, step included.

    Raises:
        ExprError: If the budget runs out.

    """
    if places >= _PLACES_PER_UNIT:
        spend(budget, places // _PLACES_PER_UNIT)


def charge_names(budget: Budget, names: int) -> None:
    """Charge for copying names into the scope of a call or a loop round.

    A function may have hundreds of thousands of parameters, and every call copies them.

    Args:
        budget: The drawing's budget.
        names: How many names. The first ``_CHEAP_NAMES`` are charged as
            ``charge_places`` does.

    Raises:
        ExprError: If the budget runs out.

    """
    charge_places(budget, min(names, _CHEAP_NAMES))
    if names > _CHEAP_NAMES:
        spend(budget, names - _CHEAP_NAMES)


def charge_function(budget: Budget, names: int) -> None:
    """Charge for making a function of the drawing.

    Args:
        budget: The drawing's budget.
        names: How many names are around the function.

    Raises:
        ExprError: If the budget runs out.

    """
    spend(budget, _FUNCTION_COST + names)


def forget_state(budget: Budget) -> None:
    """Forget what is remembered about the drawing before, for the next of an answer.

    They share a budget, and a drawing must cost the same wherever it stands: from the
    first change on, measuring a value is charged.

    Args:
        budget: The answer's budget, with nothing of a drawing running.

    """
    budget._has_changed = False
    budget._stamp = object()


def note_change(budget: Budget) -> None:
    """Note that the drawing changed what one of its arrays or objects holds.

    Every size worked out before is worked out again when it is next needed.

    Args:
        budget: The drawing's budget.

    """
    budget._has_changed = True
    budget._stamp = object()


def last_change(budget: Budget) -> object:
    """Give what stands for the last change that ``note_change`` was told of.

    A method that calls the drawing's own code compares it with the one before, to see
    whether that code changed anything.

    Args:
        budget: The drawing's budget.

    Returns:
        The stamp, which is another object after each change.

    """
    return budget._stamp


@contextmanager
def while_walking(budget: Budget, items: object) -> Generator[None]:
    """Forbid an array to become longer or shorter while a built-in walks it.

    Args:
        budget: The drawing's budget.
        items: The array, or ``EVERYTHING``.

    Yields:
        Nothing, while the built-in runs.

    """
    budget._walked.append(items)
    try:
        yield
    finally:
        budget._walked.pop()


def is_walked(budget: Budget, items: object) -> bool:
    """Say whether a built-in is walking an array right now.

    Args:
        budget: The drawing's budget.
        items: The array about to change, or ``EVERYTHING``.

    Returns:
        True inside the callback of a ``map`` over that array, for example.

    """
    return any(walked is items for walked in budget._walked)
