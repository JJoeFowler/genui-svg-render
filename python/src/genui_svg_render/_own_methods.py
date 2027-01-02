"""The methods that change a value in place or make as much as they are told.

Each is charged for what it is about to make before it makes it, so ``"x".repeat(1e9)``
is refused at once. The TypeScript package has the same methods with the same charges.

Each function takes ``this``, the list of arguments and the drawing's budget.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterable
from typing import cast

from genui_svg_render._budget import (
    CONTAINER_COST,
    NEW_KEY_COST,
    PAST_ANY_BUDGET,
    Budget,
    charge_scan,
    last_change,
    note_change,
    spend,
)
from genui_svg_render._containers import (
    JSSet,
    ListIterator,
    require_own,
    require_resizable,
    spread_items,
)
from genui_svg_render._errors import ExprError, RefusalCode, native_error
from genui_svg_render._numbers import to_english, to_integer
from genui_svg_render._operators import charge_conversion
from genui_svg_render._values import (
    UNDEFINED,
    ChargedCode,
    EmptyPlaces,
    JSArray,
    JSFunction,
    JSObject,
    Value,
    is_small,
    is_text_of_function,
    logical_size,
    refused_places,
    to_number,
    to_text,
)

# An array longer than JavaScript allows.
_TOO_LONG = 2**32

# Below this many items an array is sorted in one go; a longer one in pieces of _PIECE,
# which are then merged.
_SHORT_LIST = 64
_PIECE = 32

# What each comparison of a ``sort`` costs besides what its function does. Being called
# from here takes about as long as so many steps, and a sort of a long list makes
# millions of calls.
_STEPS_PER_COMPARISON = 6

# Compares two items as a ``sort`` callback does: below 0 puts the first one first.
type _Compare = Callable[[Value, Value], float]

# What stands for a part of the text in the replacement of ``replace``.
_REPLACEMENT_MARK = re.compile(r"(\$[$&`'])")


# ---------- arguments ----------


def argument(arguments: list[Value], index: int) -> Value:
    """Give one argument of a call.

    Args:
        arguments: The arguments.
        index: Which one, from 0.

    Returns:
        The argument, or undefined when the call has fewer.

    """
    return arguments[index] if index < len(arguments) else UNDEFINED


def place_in(value: Value, length: int, default: int) -> int:
    """Read an argument that is a place in an array or text, where -1 is the last.

    Args:
        value: The argument.
        length: How long the array or text is.
        default: What undefined means.

    Returns:
        A place from 0 to ``length``.

    """
    if value is UNDEFINED:
        return default
    place = to_integer(to_number(value))
    if place < 0:
        place += length
    return int(min(max(place, 0), length))


def _as_text(value: Value) -> str:
    """Turn an argument into text, refusing what would hold a function's source.

    Args:
        value: The argument, whose size has been worked out for the call.

    Returns:
        The text.

    Raises:
        ExprError: If it holds a function, or as ``to_text`` does.

    """
    if is_text_of_function(value):
        raise ExprError("A function has no text or number", RefusalCode.BAD_TYPE)
    return to_text(value)


# ---------- what globals do ----------


def make_array(arguments: list[Value], budget: Budget) -> Value:
    """``Array(n)`` or ``Array(a, b)``.

    Empty places count for ``CONTAINER_COST`` besides their number, or a drawing could
    keep any number of ``Array(0)``. An array of items counts for everything in it, like
    one written with brackets.

    Args:
        arguments: One length, or the items.
        budget: The drawing's budget.

    Returns:
        So many empty places for a number, otherwise an array of the items.

    Raises:
        ExprError: If the number is no length, or past the budget.

    """
    length = argument(arguments, 0)
    if len(arguments) != 1 or not isinstance(length, float):
        made = JSArray(arguments)
        spend(budget, logical_size(made, budget))
        return made
    if not length.is_integer() or not 0 <= length < _TOO_LONG:
        raise native_error("Invalid array length")
    spend(budget, int(length) + CONTAINER_COST)
    return EmptyPlaces(int(length))


def object_from(
    entries: Value, budget: Budget, refuse_key: Callable[[str, Value], None]
) -> JSObject:
    """``Object.fromEntries``.

    Later pairs replace earlier ones of the same name. Each name goes through
    ``refuse_key``, since a list can hold any text and so could make a name that no
    literal may have. Each pair costs ``NEW_KEY_COST`` before its name is kept, also
    when the name is there already.

    Args:
        entries: Pairs of a name and a value.
        budget: The drawing's budget.
        refuse_key: Refuses a name an object may not have, or not with that value.

    Returns:
        The object.

    Raises:
        ExprError: If a pair is no array or an ``Array(n)`` that is not filled, and as
            ``refuse_key`` does.

    """
    made = JSObject()
    for entry in spread_items(budget, entries):
        if not isinstance(entry, JSArray) or isinstance(entry, EmptyPlaces):
            raise ExprError("Object.fromEntries needs pairs", RefusalCode.BAD_TYPE)
        key, value = argument(entry, 0), argument(entry, 1)
        charge_conversion(budget, key)
        name = to_text(key)
        refuse_key(name, value)
        spend(budget, NEW_KEY_COST)
        charge_scan(budget, len(name))
        made[name] = value
    return made


# ---------- sorting ----------


def _sort_short(work: list[Value], compare: _Compare) -> None:
    """Sort a short list by inserting each item where it belongs.

    It asks the comparison in the order V8 long did for a short list; newer versions ask
    in another order for four to seven items. That only matters for a callback that
    contradicts itself, such as ``(a, b) => a > b``, where the result depends on the
    questions, and JavaScript leaves it open.

    Args:
        work: The list, which this changes.
        compare: The comparison.

    """
    if len(work) < 2:
        return
    # What is in order already, or exactly the wrong way round, is kept.
    done = 2
    is_falling = compare(work[1], work[0]) < 0
    while done < len(work) and (compare(work[done], work[done - 1]) < 0) == is_falling:
        done += 1
    if is_falling:
        work[:done] = reversed(work[:done])

    for place in range(done, len(work)):
        item = work[place]
        low, high = 0, place
        while low < high:
            middle = (low + high) // 2
            if compare(item, work[middle]) < 0:
                high = middle
            else:
                low = middle + 1
        work.insert(low, work.pop(place))


def _sort_with(items: list[Value], compare: _Compare) -> list[Value]:
    """Sort a list with a comparison. Items that count as equal keep their order.

    A short list is sorted by inserting (see ``_sort_short``). A longer list is cut into
    pieces, each sorted by inserting, and the pieces are merged two at a time. That
    needs about as few comparisons as possible, which matters because each may run a
    function of the drawing. Python's own sort would compare other pairs than the
    TypeScript package does, which a drawing can notice when its function counts its
    calls or contradicts itself.

    Args:
        items: The list, which this changes.
        compare: The comparison.

    Returns:
        The sorted items.

    """
    if len(items) < _SHORT_LIST:
        _sort_short(items, compare)
        return items
    for start in range(0, len(items), _PIECE):
        # In a list of its own: putting an item into a long one moves all after it.
        piece = items[start : start + _PIECE]
        _sort_short(piece, compare)
        items[start : start + _PIECE] = piece
    width = _PIECE
    while width < len(items):
        merged: list[Value] = []
        for start in range(0, len(items), 2 * width):
            middle = min(start + width, len(items))
            end = min(start + 2 * width, len(items))
            left, right = start, middle
            while left < middle and right < end:
                if compare(items[right], items[left]) < 0:
                    merged.append(items[right])
                    right += 1
                else:
                    merged.append(items[left])
                    left += 1
            merged += items[left:middle] + items[right:end]
        items = merged
        width *= 2
    return items


def _sorted(items: JSArray, arguments: list[Value], budget: Budget) -> list[Value]:
    """Give the items of an array in the order of ``sort``.

    Without a function the items are compared as texts, as in JavaScript, so 10 comes
    before 9. Each text is made once and not again for every comparison.

    Args:
        items: The array, which stays as it is.
        arguments: The drawing's own function, or none to sort them as texts.
        budget: The drawing's budget. Each comparison costs
            ``_STEPS_PER_COMPARISON``; texts are charged for reading them once per round
            of halving the list.

    Returns:
        A new list. Undefined always comes last, without being compared.

    Raises:
        ExprError: If the argument is no function, and as that function does.

    """
    function = argument(arguments, 0)
    if function is not UNDEFINED and not isinstance(function, JSFunction):
        raise native_error("The comparison is not a function")
    defined: list[Value] = [item for item in items if item is not UNDEFINED]
    if isinstance(function, JSFunction):
        code = function.run

        def compare(a: Value, b: Value) -> float:
            """Ask the drawing's function.

            Args:
                a: An item.
                b: Another.

            Returns:
                Its answer as a number, 0 for NaN.

            Raises:
                ExprError: As the function does.

            """
            budget.steps -= _STEPS_PER_COMPARISON - 1
            spend(budget)
            order = code(UNDEFINED, [a, b])
            charge_conversion(budget, order)
            number = to_number(order)
            return 0.0 if math.isnan(number) else number

        result = _sort_with(defined, compare)
    else:
        texts: list[tuple[str, Value]] = []
        for item in defined:
            charge_conversion(budget, item)
            texts.append((to_text(item), item))
        rounds = len(f"{len(texts):b}")
        charge_scan(budget, sum(len(text) for text, _ in texts) * rounds)
        texts.sort(key=lambda pair: pair[0])
        result = [item for _, item in texts]
    return result + [UNDEFINED] * (len(items) - len(result))


# ---------- arrays ----------


def _array_entries(items: JSArray, _arguments: list[Value], _budget: Budget) -> Value:
    """``entries``: each place with its item.

    Args:
        items: The array the method is called on.

    Returns:
        An iterator, which whoever reads it pays for, of arrays of two.

    """
    return ListIterator(items, "entries")


def _array_fill(items: JSArray, arguments: list[Value], budget: Budget) -> Value:
    """``fill``: puts one value in every place, or in those between two.

    It is the same for an array and for the places of ``Array(n)``. Each place is
    charged for everything the value stands for, before any is filled. Sizes worked out
    before are forgotten, with one exception: an empty place counts for one, and so does
    a number, so ``Array(5).fill(0)`` changes no size. That is how most drawings start a
    list, and each measuring after a change is charged.

    Args:
        items: The array the method is called on.
        arguments: The value and the two places, the second one not included. A negative
            place counts from the end.
        budget: The drawing's budget.

    Returns:
        The same array.

    Raises:
        ExprError: If the array may not change, or the budget runs out.

    """
    require_own(items, budget)
    value = argument(arguments, 0)
    start = place_in(argument(arguments, 1), len(items), 0)
    end = place_in(argument(arguments, 2), len(items), len(items))
    count = max(0, end - start)
    spend(budget, count * max(1, logical_size(value, budget)))
    if isinstance(items, EmptyPlaces):
        if not items.is_untouched or not is_small(value):
            note_change(budget)
        items.fill_places(value, start, start + count)
    else:
        note_change(budget)
        items[start : start + count] = [value] * count
    return items


def _array_keys(items: JSArray, _arguments: list[Value], _budget: Budget) -> Value:
    """``keys``: the places of the items.

    Args:
        items: The array the method is called on.

    Returns:
        An iterator, which whoever reads it pays for, of numbers.

    """
    return ListIterator(items, "keys")


def _array_pop(items: JSArray, _arguments: list[Value], budget: Budget) -> Value:
    """``pop``: takes the last item out.

    Args:
        items: The array the method is called on.
        budget: The drawing's budget.

    Returns:
        That item, or undefined when there is none.

    Raises:
        ExprError: If the array may not change.

    """
    require_resizable(items, budget)
    note_change(budget)
    return items.pop() if items else UNDEFINED


def _array_push(items: JSArray, arguments: list[Value], budget: Budget) -> Value:
    """``push``: adds items at the end.

    Args:
        items: The array the method is called on.
        arguments: The items.
        budget: The drawing's budget.

    Returns:
        How many there are now.

    Raises:
        ExprError: If the array may not change.

    """
    require_resizable(items, budget)
    note_change(budget)
    items.extend(arguments)
    return float(len(items))


def _array_reverse(items: JSArray, _arguments: list[Value], budget: Budget) -> Value:
    """``reverse``: turns the order round, in place.

    The items are paid for by ``call_function``, before and after: for walking the array
    and for returning it. There is no ``note_change``, because the same items in another
    order have the same size.

    Args:
        items: The array the method is called on.
        budget: The drawing's budget.

    Returns:
        The same array.

    Raises:
        ExprError: If the array may not change.

    """
    require_own(items, budget)
    items.reverse()
    return items


def _array_shift(items: JSArray, _arguments: list[Value], budget: Budget) -> Value:
    """``shift``: takes the first item out.

    Args:
        items: The array the method is called on.
        budget: The drawing's budget.

    Returns:
        That item, or undefined when there is none.

    Raises:
        ExprError: If the array may not change.

    """
    require_resizable(items, budget)
    note_change(budget)
    # Every other item moves one place forward.
    charge_scan(budget, len(items))
    return items.pop(0) if items else UNDEFINED


def _array_sort(items: JSArray, arguments: list[Value], budget: Budget) -> Value:
    """``sort``: puts the items in order, in place.

    Another order has the same size, as for ``reverse``. But the comparison may have put
    something else in the array and had that measured, and then the old items come back.
    So the sizes are forgotten when it changed anything. Otherwise a long text could be
    in the array and count for nothing.

    Args:
        items: The array the method is called on.
        arguments: A function that compares two items, or none.
        budget: The drawing's budget.

    Returns:
        The same array.

    Raises:
        ExprError: If the array may not change, and as ``_sorted`` does.

    """
    require_own(items, budget)
    before = last_change(budget)
    items[:] = _sorted(items, arguments, budget)
    if last_change(budget) is not before:
        note_change(budget)
    return items


def _array_to_reversed(
    items: JSArray, _arguments: list[Value], _budget: Budget
) -> Value:
    """``toReversed``: the items the other way round.

    Args:
        items: The array the method is called on.

    Returns:
        A new array.

    """
    return JSArray(reversed(items))


def _array_to_sorted(items: JSArray, arguments: list[Value], budget: Budget) -> Value:
    """``toSorted``: the items in order.

    Args:
        items: The array the method is called on.
        arguments: As for ``sort``.
        budget: The drawing's budget.

    Returns:
        A new array.

    Raises:
        ExprError: As ``_sorted`` does.

    """
    return JSArray(_sorted(items, arguments, budget))


def _array_values(items: JSArray, _arguments: list[Value], _budget: Budget) -> Value:
    """``values``: the items.

    Args:
        items: The array the method is called on.

    Returns:
        An iterator, which whoever reads it pays for, of them.

    """
    return ListIterator(items)


# ---------- strings ----------


def _pad(text: str, arguments: list[Value], budget: Budget, *, is_start: bool) -> str:
    """Make a text as long as asked, for ``padStart`` and ``padEnd``.

    The filling is repeated and cut off where the length is reached, and the added
    characters are charged before they are made. An endless length is charged like any
    other that is past the budget. A length counts characters as
    JavaScript does.

    Args:
        text: The text.
        arguments: The length and what to fill with, a space when left out.
        budget: The drawing's budget.
        is_start: Whether the filling goes before the text.

    Returns:
        The text; as it is when it is long enough or there is nothing to fill with.

    Raises:
        ExprError: If the budget runs out, or as ``to_text`` does for an argument.

    """
    given = argument(arguments, 1)
    filling = " " if given is UNDEFINED else _as_text(given)
    length = argument(arguments, 0)
    missing = (0.0 if length is UNDEFINED else to_integer(to_number(length))) - len(
        text
    )
    if missing <= 0 or not filling:
        return text
    # An endless length has to be a whole number to be charged.
    count = int(min(missing, PAST_ANY_BUDGET))
    spend(budget, count)
    full = (filling * (count // len(filling) + 1))[:count]
    return full + text if is_start else text + full


def _string_pad_end(text: str, arguments: list[Value], budget: Budget) -> Value:
    """``padEnd``: the text with something after it, up to a length.

    Args:
        text: The text the method is called on.
        arguments: The length, and what to add; a space when left out.
        budget: The drawing's budget.

    Returns:
        The text.

    Raises:
        ExprError: As ``_pad`` does.

    """
    return _pad(text, arguments, budget, is_start=False)


def _string_pad_start(text: str, arguments: list[Value], budget: Budget) -> Value:
    """``padStart``: the text with something before it, up to a length.

    Args:
        text: The text the method is called on.
        arguments: The length, and what to add; a space when left out.
        budget: The drawing's budget.

    Returns:
        The text.

    Raises:
        ExprError: As ``_pad`` does.

    """
    return _pad(text, arguments, budget, is_start=True)


def _string_repeat(text: str, arguments: list[Value], budget: Budget) -> Value:
    """``repeat``: the text this many times.

    Args:
        text: The text the method is called on.
        arguments: How many times.
        budget: The drawing's budget.

    Returns:
        The text.

    Raises:
        ExprError: If the count is negative or infinite, or past the budget.

    """
    given = argument(arguments, 0)
    count = 0.0 if given is UNDEFINED else to_integer(to_number(given))
    if count < 0 or math.isinf(count):
        raise native_error("Invalid count value")
    spend(budget, len(text) * int(count))
    return text * int(count) if text else ""


def _string_replace(text: str, arguments: list[Value], budget: Budget) -> Value:
    """``replace``: the text with the first place of another one replaced.

    Args:
        text: The text the method is called on.
        arguments: What to look for, and what to put there.
        budget: The drawing's budget.

    Returns:
        The text.

    Raises:
        ExprError: As ``_replace`` does.

    """
    return _replace(text, arguments, budget, is_all=False)


def _string_replace_all(text: str, arguments: list[Value], budget: Budget) -> Value:
    """``replaceAll``: the text with every place of another one replaced.

    Args:
        text: The text the method is called on.
        arguments: What to look for, and what to put there.
        budget: The drawing's budget.

    Returns:
        The text.

    Raises:
        ExprError: As ``_replace`` does.

    """
    return _replace(text, arguments, budget, is_all=True)


def _replace(text: str, arguments: list[Value], budget: Budget, *, is_all: bool) -> str:
    """Replace one text by another.

    The replacement is cut once into plain text and marks: ``$$`` is a dollar sign,
    ``$&`` what was found, and the other two the text before and after it. The result is
    put together piece by piece and not with a pattern, since what is looked for is
    plain text. Only text is taken here; a function as the replacement would run code
    for every place.

    Args:
        text: The text to search.
        arguments: What to look for, an empty text being everywhere, and what to put
            there. In that, ``$&`` and the like stand for parts of the text, as in
            JavaScript.
        budget: The drawing's budget, charged for each piece before it is copied.
        is_all: Whether every place is replaced or only the first.

    Returns:
        The result.

    Raises:
        ExprError: If an argument is a function, or the budget runs out.

    """
    pattern, replacement = argument(arguments, 0), argument(arguments, 1)
    for value in (pattern, replacement):
        if is_text_of_function(value):
            raise ExprError("A function has no text or number", RefusalCode.BAD_TYPE)
    wanted, written = to_text(pattern), to_text(replacement)
    # Cut at each `$` with a meaning, so that a piece is either text or a mark.
    pieces = _REPLACEMENT_MARK.split(written)
    out: list[str] = []

    def add(piece: str) -> None:
        """Add a piece of the result, charged before it is copied.

        Args:
            piece: The piece.

        Raises:
            ExprError: If the budget runs out.

        """
        spend(budget, len(piece))
        out.append(piece)

    end = 0
    place = text.find(wanted)
    while place >= 0:
        add(text[end:place])
        end = place + len(wanted)
        for index, piece in enumerate(pieces):
            # split() puts what the pattern found at every second place.
            if index % 2 == 0:
                add(piece)
            elif piece == "$$":
                add("$")
            elif piece == "$&":
                add(wanted)
            elif piece == "$`":
                add(text[:place])
            else:
                add(text[end:])
        after = place + max(1, len(wanted))
        place = text.find(wanted, after) if is_all and after <= len(text) else -1
    add(text[end:])
    return "".join(out)


# ---------- numbers, sets and empty places ----------


def _number_to_locale_string(
    x: float, arguments: list[Value], _budget: Budget
) -> Value:
    """``toLocaleString``: the number the way English writes it.

    JavaScript's own answer depends on the reader's language, and a drawing should look
    the same for everyone, so the one in the chat is only matched where that is English.

    Args:
        x: The number the method is called on.
        arguments: Nothing, or ``"en-US"``.

    Returns:
        The text.

    Raises:
        ExprError: If it is asked for another language or with options.

    """
    language, *others = [*arguments, UNDEFINED]
    if language not in (UNDEFINED, "en-US") or any(
        other is not UNDEFINED for other in others
    ):
        raise ExprError(
            "toLocaleString() only writes numbers in English, without options",
            RefusalCode.BAD_TYPE,
        )
    return to_english(x)


def _set_add(items: JSSet, arguments: list[Value], budget: Budget) -> Value:
    """``add``: puts an item in a set.

    Args:
        items: The set.
        arguments: The item.
        budget: The drawing's budget.

    Returns:
        The set.

    Raises:
        ExprError: If the set may not change.

    """
    require_own(items, budget)
    items.add(argument(arguments, 0))
    return items


def _set_has(items: JSSet, arguments: list[Value], _budget: Budget) -> Value:
    """``has``: whether an item is in a set.

    Args:
        items: The set.
        arguments: The item.

    Returns:
        Whether it is.

    """
    return items.has(argument(arguments, 0))


def _places_join(places: EmptyPlaces, arguments: list[Value], budget: Budget) -> Value:
    """``join``: only what goes between the places, one time less than there are.

    Args:
        places: The empty places.
        arguments: The text between them; a comma when left out.
        budget: The drawing's budget.

    Returns:
        The text.

    Raises:
        ExprError: If a part is filled already, which would be left out of the text, the
            argument holds a function, or the budget runs out.

    """
    if not places.is_untouched:
        raise refused_places()
    separator = argument(arguments, 0)
    between = "," if separator is UNDEFINED else _as_text(separator)
    count = max(0, len(places) - 1)
    spend(budget, count * len(between))
    return between * count


# ---------- the lists ----------


def _named_methods[Receiver](
    receiver: type[Receiver],
    methods: Iterable[Callable[[Receiver, list[Value], Budget], Value]],
) -> dict[str, JSFunction]:
    """Make the functions an expression can call on one kind of value.

    Names are taken from the Python functions, so a method can't be listed under a name
    that isn't its own.

    Args:
        receiver: The kind of value; only a type checker needs it.
        methods: What each one does, given the value, the arguments and the budget. Its
            name here becomes its JavaScript name: ``_array_to_sorted`` is
            ``toSorted``.

    Returns:
        The functions by their JavaScript name.

    """
    functions: dict[str, JSFunction] = {}
    for method in methods:
        _, _, words = method.__name__.lstrip("_").partition("_")
        name = re.sub("_(.)", lambda match: match[1].upper(), words)
        # The evaluator finds it by its value's type, so ``this`` always is of that
        # type.
        functions[name] = JSFunction(
            _needs_budget, name=name, charged_run=cast(ChargedCode, method)
        )
    return functions


def _needs_budget(_this: Value, _arguments: list[Value]) -> Value:
    """Stand where a function without a budget would be; it never runs.

    Returns:
        Nothing: it never returns.

    Raises:
        AssertionError: Always. Running it would be a bug here.

    """
    raise AssertionError


OWN_ARRAY_METHODS = _named_methods(
    JSArray,
    (
        _array_entries,
        _array_fill,
        _array_keys,
        _array_pop,
        _array_push,
        _array_reverse,
        _array_shift,
        _array_sort,
        _array_to_reversed,
        _array_to_sorted,
        _array_values,
    ),
)

OWN_STRING_METHODS = _named_methods(
    str,
    (
        _string_pad_end,
        _string_pad_start,
        _string_repeat,
        _string_replace,
        _string_replace_all,
    ),
)

OWN_NUMBER_METHODS = _named_methods(float, (_number_to_locale_string,))

SET_METHODS = _named_methods(JSSet, (_set_add, _set_has))

PLACES_METHODS = {
    **_named_methods(JSArray, (_array_fill, _array_keys)),
    **_named_methods(EmptyPlaces, (_places_join,)),
}
