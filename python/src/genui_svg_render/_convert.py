"""Turns a caller's Python values into the evaluator's, and results back."""

from __future__ import annotations

import math
from collections.abc import Mapping

from genui_svg_render._containers import Scope, share
from genui_svg_render._text import from_units, to_units
from genui_svg_render._values import UNDEFINED, JSArray, JSObject, Value


def scope_from_python(values: Mapping[str, object]) -> Scope:
    """Turn a caller's named values into the names an expression can see.

    Args:
        values: As for ``from_python``.

    Returns:
        The names. A drawing can't change what they hold.

    Raises:
        TypeError: As ``from_python`` does.

    """
    names = from_python(values)
    share(names)
    return dict(names)


def from_python(values: Mapping[str, object]) -> JSObject:
    """Turn a caller's named values into an object the evaluator can use.

    Args:
        values: Each value by its name: None, ``UNDEFINED``, a boolean, number or text,
            or a list, tuple or dictionary of them. One that appears twice stays one
            value, so ``a === a`` holds.

    Returns:
        The object. It shares nothing the caller could change.

    Raises:
        TypeError: If anything in it is of another type, or a dictionary's key is not
            text.
        OverflowError: If a whole number is too large for a double.

    """
    made: dict[int, tuple[object, JSArray | JSObject]] = {}
    # Containers made but not yet filled. Filling them one after another, rather than
    # each inside the last, works however deeply they are nested.
    waiting: list[tuple[object, JSArray | JSObject]] = []

    def convert(value: object) -> Value:
        """Turn one value, leaving a container to be filled later.

        Args:
            value: The caller's value.

        Returns:
            The evaluator's.

        Raises:
            TypeError: If its type has no counterpart.

        """
        if value is None or value is UNDEFINED:
            return value
        if isinstance(value, bool):
            return value
        # A subclass, such as numpy's float64 or a StrEnum's member, becomes the plain
        # type: the evaluator tells its values apart by their exact type.
        if isinstance(value, int | float):
            return _to_float(value)
        if isinstance(value, str):
            return to_units(str.__str__(value))
        if not isinstance(value, list | tuple | Mapping):
            raise TypeError(f"A drawing cannot use a {type(value).__name__}")
        _, container = made.get(id(value), (None, None))
        if container is None:
            container = JSObject() if isinstance(value, Mapping) else JSArray()
            # Holding on to the value keeps its id from being given to another one.
            made[id(value)] = (value, container)
            waiting.append((value, container))
        return container

    result = JSObject()
    waiting.append((values, result))
    while waiting:
        source, target = waiting.pop()
        if isinstance(source, Mapping) and isinstance(target, JSObject):
            for key, item in source.items():
                if not isinstance(key, str):
                    raise TypeError(f"A name must be text, not {type(key).__name__}")
                target[to_units(key)] = convert(item)
        elif isinstance(source, list | tuple) and isinstance(target, JSArray):
            for item in source:
                target.append(convert(item))
    return result


def _to_float(number: float) -> float:
    """Turn a caller's number into a plain ``float``.

    Args:
        number: An ``int``, a ``float``, or a subclass of one.

    Returns:
        The number, or an infinity for an ``int`` past the largest ``float``.

    """
    try:
        return float(number)
    except OverflowError:
        return math.inf if number > 0 else -math.inf


def to_python(value: Value) -> object:
    """Turn a result into ordinary Python values.

    Args:
        value: The evaluator's value.

    Returns:
        The same as lists, dictionaries, ``float``, ``str``, ``bool``, None and
        ``UNDEFINED``. An array that appears twice becomes one list that does. A
        function is given as it is; there is nothing a caller can do with it.

    """
    made: dict[int, list[object] | dict[str, object]] = {}
    waiting: list[JSArray | JSObject] = []

    def convert(item: Value) -> object:
        """Turn one value, leaving a container to be filled later.

        Args:
            item: The evaluator's value.

        Returns:
            The caller's.

        """
        if isinstance(item, str):
            return from_units(item)
        if not isinstance(item, JSArray | JSObject):
            return item
        container = made.get(id(item))
        if container is None:
            container = [] if isinstance(item, JSArray) else {}
            made[id(item)] = container
            waiting.append(item)
        return container

    result = convert(value)
    while waiting:
        source = waiting.pop()
        target = made[id(source)]
        if isinstance(source, JSArray) and isinstance(target, list):
            for item in source:
                target.append(convert(item))
        elif isinstance(source, JSObject) and isinstance(target, dict):
            for key in source.ordered_keys():
                target[from_units(key)] = convert(source[key])
    return result
