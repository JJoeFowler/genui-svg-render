"""Which properties of a value an expression may read."""

from __future__ import annotations

from collections.abc import Mapping

from genui_svg_render._containers import JSSet, ListIterator
from genui_svg_render._errors import ExprError, RefusalCode
from genui_svg_render._methods import (
    ARRAY_METHODS,
    NUMBER_METHODS,
    STRING_METHODS,
)
from genui_svg_render._own_methods import PLACES_METHODS, SET_METHODS
from genui_svg_render._values import (
    UNDEFINED,
    EmptyPlaces,
    JSArray,
    JSFunction,
    JSNamespace,
    JSObject,
    Value,
    to_text,
)

# Names an expression may never read. In JavaScript they lead to `Function`, to shared
# prototypes, or to calling a method on another object. Nothing here would, but a
# drawing that JavaScript refuses is refused in Python too.
BLOCKED_NAMES = frozenset(
    {
        "constructor",
        "__proto__",
        "prototype",
        "__defineGetter__",
        "__defineSetter__",
        "__lookupGetter__",
        "__lookupSetter__",
        "call",
        "apply",
        "bind",
        "caller",
        "arguments",
    }
)

# The names JavaScript looks for when it turns an object into text, a number or JSON. An
# object may not hold a function under one: it would be called for every item, and what
# it returns could not be charged in time.
_CONVERSIONS = frozenset({"toString", "valueOf", "toJSON"})

# What JavaScript's values inherit and an expression may not use. Reading one is
# refused, while a property that exists nowhere is undefined. As in Node.js v26.15.0;
# the blocked names are left out.
_OBJECT_INHERITS = frozenset(
    "hasOwnProperty isPrototypeOf propertyIsEnumerable toLocaleString toString"
    " valueOf".split()
)
_ARRAY_INHERITS = _OBJECT_INHERITS | frozenset(
    "copyWithin findLast findLastIndex reduceRight splice toSpliced unshift"
    " with".split()
)
_STRING_INHERITS = _OBJECT_INHERITS | frozenset(
    "anchor big blink bold codePointAt concat fixed fontcolor fontsize isWellFormed"
    " italics link localeCompare match matchAll normalize search small"
    " strike sub substr sup toLocaleLowerCase toLocaleUpperCase toWellFormed trimLeft"
    " trimRight".split()
)


def read_property(owner: Value, key: Value, *, is_called: bool) -> Value:
    """Read ``owner[key]``, if that is allowed.

    Only what is on a list can be read, and this is the one place that decides it. The
    order matters: a blocked name is refused first, whatever the owner holds. Then come
    the owner's own items and properties, then the methods for its type. A name
    JavaScript would find but the lists don't have is refused, so that a drawing never
    quietly gets undefined for it. Only a name that JavaScript doesn't know either is
    undefined.

    Args:
        owner: What the property is read from.
        key: The property's name or position.
        is_called: Whether it is called on the spot. A method is only given for that and
            never as a value, because JavaScript would let it be put on another object.

    Returns:
        An item, a ``length``, a constant or function of a global, or an allowed method;
        undefined when there is no such property.

    Raises:
        ExprError: If ``owner`` is null or undefined, or the property is not allowed.
            Among those are the ``length`` and ``name`` of a function: those of an arrow
            function would describe this library's code, not the drawing's.

    """
    if isinstance(key, float) and isinstance(owner, JSArray | str):
        # The usual case, an item by its position.
        if (
            0 <= key < len(owner)
            and key.is_integer()
            and not isinstance(owner, EmptyPlaces)
        ):
            return owner[int(key)]
    name = to_text(key)
    if owner is None or owner is UNDEFINED:
        raise ExprError(f"Cannot read {name} of {to_text(owner)}", RefusalCode.BAD_TYPE)
    if name in BLOCKED_NAMES:
        raise ExprError(f"Blocked property {name}", RefusalCode.BLOCKED)

    if isinstance(owner, JSSet | ListIterator | EmptyPlaces):
        return _container_property(owner, name, is_called=is_called)
    methods: Mapping[str, JSFunction] = {}
    inherited = _OBJECT_INHERITS
    if isinstance(owner, JSArray | str):
        if name == "length":
            return float(len(owner))
        if _is_position(name, len(owner)):
            return owner[int(name)]
        if isinstance(owner, str):
            methods, inherited = STRING_METHODS, _STRING_INHERITS
        else:
            methods, inherited = ARRAY_METHODS, _ARRAY_INHERITS
    elif isinstance(owner, float):
        methods, inherited = NUMBER_METHODS, _OBJECT_INHERITS
    elif isinstance(owner, JSObject):
        if name in owner:
            return owner[name]
    elif isinstance(owner, JSFunction | JSNamespace):
        if isinstance(owner, JSFunction) and name in ("length", "name"):
            raise ExprError(
                f"Unsupported property {name}", RefusalCode.UNSUPPORTED_PROPERTY
            )
        if name in owner.properties:
            return owner.properties[name]
        if name == "raw" and owner.properties.get("name") == "String":
            # String.raw reads its argument's length, which nobody would have charged.
            raise ExprError(f"Blocked property {name}", RefusalCode.BLOCKED)

    method = methods.get(name)
    if method is not None:
        if not is_called:
            raise ExprError(
                f"The method {name} can only be called",
                # The code these had before a drawing could call them at all.
                RefusalCode.BLOCKED
                if method.charged_run is None
                else RefusalCode.UNSUPPORTED_PROPERTY,
            )
        return method
    if name in inherited:
        raise ExprError(
            f"Unsupported property {name}", RefusalCode.UNSUPPORTED_PROPERTY
        )
    return UNDEFINED


def refuse_key(key: str, value: Value) -> None:
    """Refuse a name an object of the drawing may not have, or not with this value.

    Args:
        key: The name.
        value: What it would hold.

    Raises:
        ExprError: If it may not.

    """
    if key in BLOCKED_NAMES or (key in _CONVERSIONS and isinstance(value, JSFunction)):
        raise ExprError(f"Blocked key {key}", RefusalCode.BLOCKED)


def _container_property(
    owner: JSSet | ListIterator | EmptyPlaces, name: str, *, is_called: bool
) -> Value:
    """Read a property of a set, an iterator or empty places.

    These three have nothing but what is listed for them. An unknown name is refused and
    never undefined, because it is most likely a part of JavaScript that is missing
    here.

    Args:
        owner: The value.
        name: The property's name.
        is_called: Whether it is called on the spot.

    Returns:
        A set's ``size``, a ``length``, or a method.

    Raises:
        ExprError: For any other name, or a method that is not called.

    """
    methods: Mapping[str, JSFunction] = {}
    if isinstance(owner, JSSet):
        if name == "size":
            return float(len(owner.items))
        methods = SET_METHODS
    elif isinstance(owner, EmptyPlaces):
        if name == "length":
            return float(len(owner))
        methods = PLACES_METHODS
    method = methods.get(name)
    if method is None:
        raise ExprError(
            f"Unsupported property {name}", RefusalCode.UNSUPPORTED_PROPERTY
        )
    if not is_called:
        raise ExprError(f"The method {name} can only be called", RefusalCode.BLOCKED)
    return method


def _is_position(name: str, length: int) -> bool:
    """Say whether a property name is the position of an item.

    Args:
        name: The name.
        length: How many items there are.

    Returns:
        Whether it is a whole number below that, written as JavaScript writes it.

    """
    # The length first: reading all of a very long name would cost a drawing nothing.
    return (
        len(name) <= len(str(length))
        and name.isdigit()
        and name.isascii()
        and (name == "0" or name[0] != "0")
        and int(name) < length
    )
