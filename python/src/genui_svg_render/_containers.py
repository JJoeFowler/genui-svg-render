"""The values a drawing can change, and the rule for when it may.

Only an array, object or set that the same piece of code made. What a caller handed
over, what a ``{@body}`` line of the answer defined, and the built-ins stay as they are,
so one drawing can never change what the next one sees.

That rule also keeps definitions independent of their order. They are worked out only
when a drawing needs them, so one that changed another's array would give a different
picture depending on which names a drawing happens to use.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable, Mapping, Sequence
from typing import Literal

from genui_svg_render._budget import EVERYTHING, Budget, is_walked, spend
from genui_svg_render._errors import ExprError, RefusalCode
from genui_svg_render._text import split_code_points
from genui_svg_render._values import (
    UNDEFINED,
    JSArray,
    JSFunction,
    JSNamespace,
    JSObject,
    Value,
)


class Variable:
    """A variable of a function's body.

    The functions inside that body and every round of a loop in it share the variable
    itself, not a copy of its value.

    Attributes:
        value: Its value; nothing to be read until ``is_set``.
        is_constant: Whether it was declared with ``const``.
        is_set: Whether its declaration has run. Before that JavaScript refuses to read
            it.
        is_shared: Whether other code can see it by now, so that it must not change.

    """

    __slots__ = ("is_constant", "is_set", "is_shared", "value")

    def __init__(self, *, is_constant: bool) -> None:
        """Make a variable that has no value yet.

        Args:
            is_constant: Whether it was declared with ``const``.

        """
        self.value: Value = UNDEFINED
        self.is_constant = is_constant
        self.is_set = False
        self.is_shared = False


class Definition(ABC):
    """A name defined outside the expression, by a ``{@body const …}`` line.

    It is worked out when it is first read, so a line that no drawing uses can't cause a
    refusal.
    """

    @abstractmethod
    def read(self, name: str) -> Value:
        """Give the value of one of the names it defines.

        Args:
            name: The name.

        Returns:
            The value.

        Raises:
            ExprError: When the line is refused, each time it is read.

        """


# What a name in a scope stands for.
type Named = Value | Variable | Definition

# The names an expression can see.
type Scope = dict[str, Named]


class BlockScope(dict[str, "Named"]):
    """The names a block of statements or a round of a loop can see.

    Attributes:
        outer: The names around it, to go back to at its end.

    """

    __slots__ = ("outer",)

    def __init__(self, outer: Scope) -> None:
        """Start with a copy of the names around it.

        The copy holds the same variables, so a change of one is seen in both.

        Args:
            outer: Those names.

        """
        super().__init__(outer)
        self.outer = outer


class ArrayNamespace(JSObject):
    """The ``Array`` of a drawing, which can also be called: ``Array(5)``."""

    __slots__ = ()


class JSONNamespace(JSObject):
    """The ``JSON`` of a drawing, whose text is ``[object JSON]``.

    Any other object becomes ``[object Object]``, so this needs a type of its own.
    """

    __slots__ = ()

    tag = "JSON"


class JSSet(JSNamespace):
    """What ``new Set(…)`` makes.

    Attributes:
        items: Its items, in the order they were added.
        is_shared: As for an array.

    """

    __slots__ = ("_known", "is_shared", "items")

    def __init__(self) -> None:
        """Make an empty set."""
        super().__init__("Set", {})
        self.items = JSArray()
        self.is_shared = False
        # The same items, to find one at once.
        self._known: set[object] = set()

    def add(self, item: Value) -> None:
        """Add an item, unless the set has it.

        Args:
            item: Any value.

        """
        key = _identity(item)
        if key not in self._known:
            self._known.add(key)
            # A set makes a -0 a 0, as in JavaScript.
            self.items.append(0.0 if isinstance(item, float) and item == 0 else item)

    def has(self, item: Value) -> bool:
        """Say whether an item is in the set.

        Args:
            item: Any value.

        Returns:
            True when it was added before. NaN equals itself here.

        """
        return _identity(item) in self._known


def _identity(item: Value) -> object:
    """Give what tells an item of a set from others.

    Args:
        item: Any value.

    Returns:
        Something Python can keep in a set, equal for items that count as the same. For
        Python alone, 1 and True would be equal, and NaN not equal to itself.

    """
    if isinstance(item, float):
        return "NaN" if item != item else item  # only NaN differs
    if isinstance(item, str):
        return (item,)
    if isinstance(item, bool) or item is None or item is UNDEFINED:
        return repr(item)
    # The set holds the item itself, which keeps its id from being given to another.
    return (id(item), 0)


# What a pair of ``entries()`` counts for: itself, its place and its item.
_PAIR_SIZE = 3


class ListIterator(JSNamespace):
    """What an array's ``keys()``, ``values()`` and ``entries()`` give.

    It goes through the array once. As in JavaScript it holds no copy, so it gives what
    the array holds when it is asked, and a loop that stops early leaves the rest for
    the next one.

    Attributes:
        is_shared: As for an array.

    """

    __slots__ = ("_kind", "_list", "_place", "is_shared")

    def __init__(
        self,
        items: Sequence[Value],
        kind: Literal["keys", "values", "entries"] = "values",
    ) -> None:
        """Start before the first item.

        Args:
            items: What to go through. It may change meanwhile.
            kind: What to give: each place, each item, or pairs of the two.

        """
        super().__init__("Array Iterator", {})
        self.is_shared = False
        # What it goes through, or None once the end was reached.
        self._list: Sequence[Value] | None = items
        # The place of the next item.
        self._place = 0
        self._kind = kind

    @property
    def left(self) -> int:
        """How many items are left, if the array stays as it is."""
        return 0 if self._list is None else max(0, len(self._list) - self._place)

    def next(self, budget: Budget) -> tuple[Value] | None:
        """Give the next item.

        The place moves on by one with every call. The end is final: the list is let go,
        as JavaScript does, so items added later are not given.

        Args:
            budget: The drawing's budget, charged for a pair.

        Returns:
            The item alone in a tuple, as it may be None itself, or None at the end.
            After that no call gives one, even when the array grew.

        Raises:
            ExprError: If the budget runs out.

        """
        items, place = self._list, self._place
        if items is None or place >= len(items):
            self._list = None
            return None
        self._place += 1
        if self._kind == "keys":
            return (float(place),)
        if self._kind == "values":
            return (items[place],)
        spend(budget, _PAIR_SIZE)
        return (JSArray((float(place), items[place])),)

    def take_all(self, budget: Budget) -> list[Value]:
        """Give everything that is left.

        This is what spreading an iterator needs. The count is known, so the whole cost
        is charged at once and before the copy is made.

        Args:
            budget: The drawing's budget, charged for all of it first.

        Returns:
            The items, in a new list. The next call gives none.

        Raises:
            ExprError: If the budget runs out.

        """
        count, start = self.left, self._place
        items = self._list or ()
        self._list = None
        spend(budget, count * (_PAIR_SIZE if self._kind == "entries" else 1))
        if self._kind == "keys":
            return [float(place) for place in range(start, start + count)]
        left = items[start:]
        if self._kind == "values":
            return list(left)
        return [JSArray((float(place), item)) for place, item in enumerate(left, start)]


class EmptyPlaces(JSNamespace):
    """What ``Array(5)`` gives before it is filled: five places with nothing in them.

    In JavaScript that is an array whose ``map`` calls nothing, which surprises people.
    Here it has only the uses that make sense: filling it, spreading it, joining it,
    looping over it and asking for its keys or length. Any other use is refused.

    Attributes:
        length: How many places.

    """

    __slots__ = ("length",)

    def __init__(self, length: int) -> None:
        """Make the places, without setting any memory aside.

        Args:
            length: How many, already charged for.

        """
        super().__init__("Array", {})
        self.length = length

    def to_text(self) -> str:
        """Refuse to become text.

        Returns:
            Nothing: it never returns.

        Raises:
            ExprError: Always.

        """
        raise refused_places()


def refused_places() -> ExprError:
    """Make the refusal of an ``Array(5)`` used before it is filled.

    Returns:
        The error, to be raised.

    """
    return ExprError("Array(n) must be filled before it is used", RefusalCode.BAD_TYPE)


def share(value: object) -> None:
    """Mark everything that can be reached from a value as never to be changed.

    That is the arrays and objects in it, and the variables its functions can see.

    What is marked already is not gone through again, and that includes the names a
    function sees. So all calls together do no more work than making the values did,
    which was charged, and a loop over a thousand functions costs nothing extra here. A
    scope is complete by the time a function made in it is shared, so no name can be
    missed.

    Args:
        value: The value of a definition, or an item of a loop around a drawing.

    """
    waiting: list[object] = [value]
    # The scopes gone through in this call; functions often have the same one.
    seen: set[int] = set()
    while waiting:
        reached = waiting.pop()
        found: Iterable[object] = ()
        if isinstance(reached, JSFunction):
            if reached.is_shared:
                continue
            reached.is_shared = True
            scope: Mapping[str, object] | None = reached.scope
            if scope is not None and id(scope) not in seen:
                seen.add(id(scope))
                found = scope.values()
        elif isinstance(reached, Variable):
            if not reached.is_shared:
                reached.is_shared = True
                found = (reached.value,)
        elif isinstance(reached, JSArray | JSObject | JSSet | ListIterator):
            if not reached.is_shared:
                reached.is_shared = True
                if isinstance(reached, JSObject):
                    found = reached.values()
                elif isinstance(reached, JSArray):
                    found = reached
                elif isinstance(reached, JSSet):
                    found = reached.items
        waiting.extend(
            item
            for item in found
            if isinstance(
                item, JSArray | JSObject | JSNamespace | JSFunction | Variable
            )
        )


def require_own(
    container: JSArray | JSObject | JSSet | ListIterator, budget: Budget
) -> None:
    """Refuse to change what other code can see, or anything while JSON is written.

    Args:
        container: What is about to change.
        budget: The drawing's budget.

    Raises:
        ExprError: If it may not.

    """
    if is_walked(budget, EVERYTHING):
        raise ExprError("Nothing can be changed here", RefusalCode.BLOCKED)
    if container.is_shared:
        raise ExprError(
            "Only an array or object made in the same place can be changed; "
            "copy it first, as in [...list].sort()",
            RefusalCode.BLOCKED,
        )


def require_resizable(items: JSArray, budget: Budget) -> None:
    """Refuse to make an array longer or shorter that must stay as it is.

    Args:
        items: The array: one that is not the drawing's own, or that a ``map`` or the
            like is walking at this moment.
        budget: The drawing's budget.

    Raises:
        ExprError: If it may not.

    """
    require_own(items, budget)
    if is_walked(budget, items):
        raise ExprError(
            "An array cannot become longer or shorter while it is walked",
            RefusalCode.BLOCKED,
        )


def spread_items(budget: Budget, value: Value) -> list[Value]:
    """Give the items a value has when it is spread or looped over.

    This is what ``...value`` reads in an array and in a call, and ``Array.from`` when
    it is given no function. Everything is charged before it is copied. An iterator is
    read to its end here, so it gives nothing the next time, as in JavaScript.

    Args:
        budget: The drawing's budget, charged for each.
        value: An array or a set, a text, whose items are its whole characters, what is
            left of an iterator, or empty places, which give undefined.

    Returns:
        The items, in a new list.

    Raises:
        ExprError: If it is anything else, an iterator that other code can see, or the
            budget runs out.

    """
    if isinstance(value, JSArray):
        spend(budget, len(value))
        return list(value)
    if isinstance(value, str):
        spend(budget, len(value))
        return list(split_code_points(value))
    if isinstance(value, JSSet):
        spend(budget, len(value.items))
        return list(value.items)
    if isinstance(value, ListIterator):
        # Reading it uses it up, which is a change like any other.
        require_own(value, budget)
        return value.take_all(budget)
    if isinstance(value, EmptyPlaces):
        spend(budget, value.length)
        return [UNDEFINED] * value.length
    raise ExprError("Only arrays and strings can be spread", RefusalCode.BAD_TYPE)


def items_of(budget: Budget, value: Value) -> ListIterator:
    """Give the items of a value one at a time.

    That is for a loop or a pattern, which may stop early or change the list meanwhile.

    Args:
        budget: The drawing's budget, charged as ``spread_items`` does when the items
            have to be made first.
        value: The list of a loop, or what a pattern takes apart.

    Returns:
        The value itself when it is an iterator, so that it stays where the loop left
        it, or a new one.

    Raises:
        ExprError: As ``spread_items`` does.

    """
    if isinstance(value, ListIterator):
        require_own(value, budget)
        return value
    if isinstance(value, JSArray):
        return ListIterator(value)
    if isinstance(value, JSSet):
        return ListIterator(value.items)
    return ListIterator(spread_items(budget, value))
