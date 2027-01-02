"""The syntax tree of an expression: ``_parser`` builds it, ``_evaluator`` runs it."""

from __future__ import annotations

from dataclasses import dataclass

# ---------- expressions ----------


@dataclass(frozen=True, slots=True, eq=False)
class Literal:
    """A value written out: a number, a text, ``true``, ``false`` or ``null``.

    Attributes:
        value: The value.

    """

    value: bool | float | str | None


@dataclass(frozen=True, slots=True, eq=False)
class Identifier:
    """A name to look up.

    Attributes:
        name: The name.

    """

    name: str


@dataclass(frozen=True, slots=True, eq=False)
class TemplateLiteral:
    """A text with expressions in it.

    Attributes:
        texts: Its fixed pieces, one more than there are values.
        values: The expression between each two pieces.

    """

    texts: list[str]
    values: list[Node]


@dataclass(frozen=True, slots=True, eq=False)
class ArrayLiteral:
    """``[a, ...b]``.

    Attributes:
        items: Its items.

    """

    items: list[Node]


@dataclass(frozen=True, slots=True, eq=False)
class ObjectLiteral:
    """``{a: b}``.

    Attributes:
        properties: Each key with its value; None as a key for a ``...value``.

    """

    properties: list[tuple[str | None, Node]]


@dataclass(frozen=True, slots=True, eq=False)
class Spread:
    """``...a`` in an array or a call.

    Attributes:
        value: What is spread.

    """

    value: Node


@dataclass(frozen=True, slots=True, eq=False)
class Unary:
    """``-a``, ``+a``, ``!a`` or ``typeof a``.

    Attributes:
        operator: The operator.
        operand: What it applies to.

    """

    operator: str
    operand: Node


@dataclass(frozen=True, slots=True, eq=False)
class Binary:
    """``a + b`` and the like, ``&&``, ``||`` and ``??`` included.

    Attributes:
        operator: The operator.
        left: What is before it.
        right: What is after it.

    """

    operator: str
    left: Node
    right: Node


@dataclass(frozen=True, slots=True, eq=False)
class Conditional:
    """``a ? b : c``.

    Attributes:
        condition: What decides.
        if_true: The value when it holds.
        if_false: The value when it does not.

    """

    condition: Node
    if_true: Node
    if_false: Node


@dataclass(frozen=True, slots=True, eq=False)
class Member:
    """``a.b`` or ``a[b]``.

    Attributes:
        owner: What the property is read from.
        key: The property's name; a literal for ``a.b``.
        is_optional: Whether it is ``a?.b`` or ``a?.[b]``.

    """

    owner: Node
    key: Node
    is_optional: bool


@dataclass(frozen=True, slots=True, eq=False)
class Call:
    """``a(b)``.

    Attributes:
        function: What is called.
        arguments: What it is given.
        is_optional: Whether it is ``a?.(b)``.

    """

    function: Node
    arguments: list[Node]
    is_optional: bool


@dataclass(frozen=True, slots=True, eq=False)
class Group:
    """An optional chain in parentheses, which end it: ``(a?.b).c``.

    With ``a`` null, ``a?.b.c`` is undefined, while this reads ``c`` of undefined.
    Parentheses change nothing around any other expression, so those are not kept.

    Attributes:
        chain: The chain.

    """

    chain: Member | Call


@dataclass(frozen=True, slots=True, eq=False)
class Function:
    """``(a, b) => c``, or a function with statements in braces.

    Attributes:
        name: Its own name, by which it can call itself, or None.
        parameters: What it is given.
        body: What it gives back, or its statements.
        changes_parameters: Whether the body is an expression with something in it that
            may change a parameter. False for one with statements, whose parameters can
            always be changed.

    """

    name: str | None
    parameters: Parameters
    body: Node | Block
    changes_parameters: bool = False


@dataclass(frozen=True, slots=True, eq=False)
class NewSet:
    """``new Set(a)``.

    Attributes:
        items: The list of its items, or None.

    """

    items: Node | None


@dataclass(frozen=True, slots=True, eq=False)
class Assign:
    """``a = b``, ``a += b`` and the like.

    Attributes:
        operator: The operator before the ``=``; empty for none.
        target: What is changed.
        value: What stands after the ``=``.

    """

    operator: str
    target: Identifier | Member
    value: Node


@dataclass(frozen=True, slots=True, eq=False)
class Step:
    """``a++``, ``++a``, ``a--`` or ``--a``.

    Attributes:
        by: What is added, 1 or -1.
        is_prefix: Whether its value is the new one.
        target: What is changed.

    """

    by: float
    is_prefix: bool
    target: Identifier | Member


@dataclass(frozen=True, slots=True, eq=False)
class Delete:
    """``delete a.b``.

    Attributes:
        target: The property.

    """

    target: Member


type Node = (
    Literal
    | Identifier
    | TemplateLiteral
    | ArrayLiteral
    | ObjectLiteral
    | Spread
    | Unary
    | Binary
    | Conditional
    | Member
    | Call
    | Function
    | Group
    | NewSet
    | Assign
    | Step
    | Delete
)


# ---------- patterns ----------


@dataclass(frozen=True, slots=True, eq=False)
class Element:
    """One place of a pattern, or a parameter.

    Attributes:
        target: The name or the pattern the value goes to.
        fallback: What it gets when there is no value, or None.

    """

    target: Pattern
    fallback: Node | None


@dataclass(frozen=True, slots=True, eq=False)
class ListPattern:
    """``[a, , b, ...c]``.

    Attributes:
        items: Its places; None for a hole.
        rest: What the items past them go to, or None.

    """

    items: list[Element | None]
    rest: Pattern | None


@dataclass(frozen=True, slots=True, eq=False)
class ObjectPattern:
    """``{a, b: c}``.

    Attributes:
        properties: Each property's name with its place.

    """

    properties: list[tuple[str, Element]]


# What a declaration, a parameter or a loop gives its value to.
type Pattern = str | ListPattern | ObjectPattern


@dataclass(frozen=True, slots=True, eq=False)
class Parameters:
    """What a function has between its parentheses.

    Attributes:
        items: The parameters in order.
        rest: What the arguments past them go to, or None.
        names: Every name they define.
        has_fallbacks: Whether one has a fallback, which may ask for a later one too
            early.
        has_functions: Whether a function in a fallback could keep the names around it.

    """

    items: list[Element]
    rest: Pattern | None
    names: list[str]
    has_fallbacks: bool = False
    has_functions: bool = False


def names_in(pattern: Pattern) -> list[str]:
    """List the names a pattern defines.

    A list of what is still to be looked at takes the place of calls inside each other.
    It is filled from the back, so that the names come out as they are written.

    Args:
        pattern: The pattern.

    Returns:
        The names, in order. One that is there twice is listed twice.

    """
    names: list[str] = []
    # What is still to be looked at, the first one last.
    waiting: list[Pattern] = [pattern]
    while waiting:
        found = waiting.pop()
        if isinstance(found, str):
            names.append(found)
            continue
        if isinstance(found, ObjectPattern):
            targets = [element.target for _, element in found.properties]
        else:
            targets = [element.target for element in found.items if element is not None]
            if found.rest is not None:
                targets.append(found.rest)
        waiting.extend(reversed(targets))
    return names


def has_fallback(pattern: Pattern) -> bool:
    """Say whether a pattern has a fallback in it.

    A pattern without one needs no variables in a call, since nothing in it can ask for
    another name before its turn.

    Args:
        pattern: The pattern.

    Returns:
        True for ``[a = 1]``, also when it is further inside.

    """
    waiting: list[Pattern] = [pattern]
    while waiting:
        found = waiting.pop()
        if isinstance(found, str):
            continue
        if isinstance(found, ObjectPattern):
            elements = [element for _, element in found.properties]
        else:
            elements = [element for element in found.items if element is not None]
            if found.rest is not None:
                waiting.append(found.rest)
        if any(element.fallback is not None for element in elements):
            return True
        waiting.extend(element.target for element in elements)
    return False


# ---------- statements ----------


@dataclass(frozen=True, slots=True, eq=False)
class Declared:
    """A name that a block defines for everything in it.

    Attributes:
        name: The name.
        is_constant: Whether it is a ``const``.

    """

    name: str
    is_constant: bool


@dataclass(frozen=True, slots=True, eq=False)
class Block:
    """Statements in braces.

    Attributes:
        names: What they define.
        functions: The functions among that. They are made first, as JavaScript lets a
            drawing call one that is written further down.
        body: The statements.

    """

    names: list[Declared]
    functions: list[tuple[str, Function]]
    body: list[Statement]


@dataclass(frozen=True, slots=True, eq=False)
class Declaration:
    """``const a = 1, b = 2``.

    Attributes:
        parts: Each pattern with its value, or None without one.

    """

    parts: list[tuple[Pattern, Node | None]]


@dataclass(frozen=True, slots=True, eq=False)
class Do:
    """Expressions run for what they change.

    Attributes:
        expressions: Them, in order.

    """

    expressions: list[Node]


@dataclass(frozen=True, slots=True, eq=False)
class If:
    """``if (a) … else …``.

    Attributes:
        condition: What decides.
        if_true: What runs when it holds.
        if_false: What runs when it does not, or None.

    """

    condition: Node
    if_true: Statement
    if_false: Statement | None


@dataclass(frozen=True, slots=True, eq=False)
class For:
    """``for (…; …; …) …`` or ``while (…) …``.

    Attributes:
        names: What it defines.
        start: The declaration that does, or None.
        test: What must hold for a round, or None for always.
        update: What runs after each round.
        body: What each round does.
        has_functions: Whether a function in it could keep a round's variables.

    """

    names: list[Declared]
    start: Declaration | None
    test: Node | None
    update: list[Node]
    body: Statement
    has_functions: bool


@dataclass(frozen=True, slots=True, eq=False)
class ForOf:
    """``for (const a of b) …``.

    Attributes:
        names: What it defines.
        pattern: What each item goes to.
        items: The list.
        body: What each round does.

    """

    names: list[Declared]
    pattern: Pattern
    items: Node
    body: Statement


@dataclass(frozen=True, slots=True, eq=False)
class Return:
    """``return a``.

    Attributes:
        value: What is returned, or None.

    """

    value: Node | None


@dataclass(frozen=True, slots=True, eq=False)
class LeaveRound:
    """``break`` or ``continue``.

    Attributes:
        is_break: Whether it ends the whole loop.

    """

    is_break: bool


type Statement = Block | Declaration | Do | If | For | ForOf | Return | LeaveRound


def is_optional_chain(node: Node) -> bool:
    """Say whether a node is a chain of property reads and calls with a ``?.`` in it.

    Args:
        node: Any node.

    Returns:
        Whether it is.

    """
    link = node
    while isinstance(link, Member | Call):
        if link.is_optional:
            return True
        link = link.owner if isinstance(link, Member) else link.function
    return False
