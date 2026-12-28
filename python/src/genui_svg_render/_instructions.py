"""The instructions an expression is turned into, and what runs them.

They work on a stack of values, as Python's own code does. Each function here either is
an instruction or makes one.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import cast

from genui_svg_render._budget import (
    Budget,
    charge_names,
    charge_scan,
    out_of_budget,
    spend,
)
from genui_svg_render._calls import call_function, spread_items
from genui_svg_render._errors import ExprError, RefusalCode
from genui_svg_render._methods import (
    argument,
)
from genui_svg_render._operators import (
    ON_NUMBERS,
    apply_operator,
    charge_conversion,
    charge_operands,
)
from genui_svg_render._properties import read_property
from genui_svg_render._values import (
    UNDEFINED,
    JSArray,
    JSFunction,
    JSObject,
    Value,
    is_true,
    logical_size,
    to_number,
    to_text,
    type_name,
)

# The names JavaScript looks for when it turns an object into text, a number or JSON. An
# object may not hold a function under one: it would be called for every item, and what
# it returns could not be charged in time.
_CONVERSIONS = frozenset({"toString", "valueOf", "toJSON"})

# Arrow functions calling each other deeper than this are refused.
_MAX_CALL_DEPTH = 64

type Scope = Mapping[str, Value]

# One instruction takes what it needs from the end of the stack and adds what it makes.
# It returns the position of the instruction to go on with, or None for the next one.
type Instruction = Callable[[list[Value], Scope], int | None]

# Instructions, each with the steps to charge before it: the syntax-tree nodes that
# begin there. That is where the TypeScript package charges them.
type Code = list[tuple[int, Instruction]]


def run_code(code: Code, scope: Scope, budget: Budget) -> Value:
    """Run instructions.

    Args:
        code: The instructions.
        scope: The names they can see.
        budget: The drawing's budget.

    Returns:
        The one value they leave.

    Raises:
        ExprError: If one of them refuses, or the budget runs out.

    """
    stack: list[Value] = []
    position = 0
    while position < len(code):
        steps, instruction = code[position]
        if steps:
            budget.steps -= steps
            if not (budget.steps >= 0 and budget.size >= 0):
                raise out_of_budget()
        target = instruction(stack, scope)
        position = position + 1 if target is None else target
    return stack.pop()


def unfilled(_stack: list[Value], _scope: Scope) -> int | None:
    """Stand where a jump will be; it is always replaced before it can run."""
    raise AssertionError


def push(value: Value) -> Instruction:
    """Make the instruction that adds a value written in the source.

    Args:
        value: The value.

    Returns:
        The instruction.

    """

    def run(stack: list[Value], _scope: Scope) -> None:
        """Add the value."""
        stack.append(value)

    return run


def look_up(name: str, names: dict[str, Value]) -> Instruction:
    """Make the instruction that adds the value of a name.

    Args:
        name: The name: one of the scope's, which come first, or a global one.
        names: The global names.

    Returns:
        The instruction. It refuses a name that is neither.

    """

    def run(stack: list[Value], scope: Scope) -> None:
        """Add the name's value."""
        if name in scope:
            stack.append(scope[name])
        elif name in names:
            stack.append(names[name])
        else:
            raise ExprError(f"Unknown name {name}", RefusalCode.UNKNOWN_NAME)

    return run


def type_of_name(name: str, names: dict[str, Value], budget: Budget) -> Instruction:
    """Make the instruction for ``typeof name``, where the name may be unknown.

    Args:
        name: The name.
        names: The global names.
        budget: The drawing's budget: reading a name that is known is a step.

    Returns:
        The instruction, which gives ``undefined`` for an unknown name.

    """

    def run(stack: list[Value], scope: Scope) -> None:
        """Add the name of the type."""
        if name in scope or name in names:
            spend(budget)
            stack.append(type_name(scope[name] if name in scope else names[name]))
        else:
            stack.append("undefined")

    return run


def type_of(stack: list[Value], _scope: Scope) -> None:
    """Replace a value by the name of its type."""
    stack[-1] = type_name(stack[-1])


def negate(stack: list[Value], _scope: Scope) -> None:
    """Replace a value by whether it counts as false."""
    stack[-1] = not is_true(stack[-1])


def to_signed(budget: Budget, *, is_negative: bool) -> Instruction:
    """Make the instruction for ``+a`` or ``-a``.

    Args:
        budget: The drawing's budget, charged for reading text as a number.
        is_negative: Whether it is ``-a``.

    Returns:
        The instruction.

    """

    def run(stack: list[Value], _scope: Scope) -> None:
        """Replace the value by its number."""
        value = stack[-1]
        charge_conversion(budget, value)
        if isinstance(value, str):
            charge_scan(budget, len(value))
        number = to_number(value)
        stack[-1] = -number if is_negative else number

    return run


def operate(name: str, budget: Budget) -> Instruction:
    """Make the instruction for a binary operator.

    Args:
        name: The operator.
        budget: The drawing's budget, charged for what is converted or compared, and for
            text that is made.

    Returns:
        The instruction.

    """
    on_numbers = ON_NUMBERS[name]

    def run(stack: list[Value], _scope: Scope) -> None:
        """Replace the two operands by the result."""
        b = stack.pop()
        a = stack[-1]
        if type(a) is float and type(b) is float:
            stack[-1] = on_numbers(a, b)
            return
        charge_operands(budget, name, a, b)
        result = apply_operator(name, a, b)
        if isinstance(result, str):
            spend(budget, len(result))
        stack[-1] = result

    return run


def keep_or_drop(
    stops: Callable[[Value], bool],
) -> Callable[[int], Instruction]:
    """Make the jump of ``&&``, ``||`` or ``??`` past its right side.

    Args:
        stops: Whether the left side is already the result.

    Returns:
        What makes the instruction, given where the right side ends.

    """

    def make(target: int) -> Instruction:
        """Make the instruction for a target."""

        def run(stack: list[Value], _scope: Scope) -> int | None:
            """Keep the left value and jump, or drop it and go on."""
            if stops(stack[-1]):
                return target
            stack.pop()
            return None

        return run

    return make


def jump(target: int) -> Instruction:
    """Make the instruction that always jumps.

    Args:
        target: Where to.

    Returns:
        The instruction.

    """
    return lambda _stack, _scope: target


def jump_if_false(target: int) -> Instruction:
    """Make the instruction that takes a condition and jumps when it does not hold.

    Args:
        target: Where to.

    Returns:
        The instruction.

    """
    return lambda stack, _scope: None if is_true(stack.pop()) else target


def leave_chain(count: int, *, is_called: bool) -> Callable[[int], Instruction]:
    """Make the jump of a ``?.`` that met null or undefined.

    Args:
        count: How many values the chain has on the stack here.
        is_called: Whether the chain is in parentheses and called, as in ``(a?.b)()``;
            then it leaves an owner as well.

    Returns:
        What makes the instruction, given where the chain ends.

    """
    left: list[Value] = [UNDEFINED] * (2 if is_called else 1)

    def make(target: int) -> Instruction:
        """Make the instruction for a target."""

        def run(stack: list[Value], _scope: Scope) -> int | None:
            """Leave undefined as the chain's value and jump, or go on."""
            if stack[-1] is not None and stack[-1] is not UNDEFINED:
                return None
            stack[-count:] = left
            return target

        return run

    return make


def convert_to_text(budget: Budget) -> Instruction:
    """Make the instruction that turns a value into text for a template literal.

    Args:
        budget: The drawing's budget.

    Returns:
        The instruction.

    """

    def run(stack: list[Value], _scope: Scope) -> None:
        """Replace the value by its text."""
        charge_conversion(budget, stack[-1])
        stack[-1] = to_text(stack[-1])

    return run


def join_template(texts: list[str], budget: Budget) -> Instruction:
    """Make the instruction that puts a template literal together.

    Args:
        texts: Its fixed pieces.
        budget: The drawing's budget, charged for the whole text.

    Returns:
        The instruction, which takes one value for each gap between the pieces.

    """
    gaps = len(texts) - 1

    def run(stack: list[Value], _scope: Scope) -> None:
        """Replace the values by the text."""
        pieces = [texts[0]]
        first = len(stack) - gaps
        for value, text in zip(stack[first:], texts[1:], strict=True):
            pieces += (cast(str, value), text)
        # Charged before they are joined: one long text can be in it many times.
        spend(budget, sum(map(len, pieces)))
        stack[first:] = ["".join(pieces)]

    return run


def start_list(stack: list[Value], _scope: Scope) -> None:
    """Add an empty array, for the instructions that follow to fill."""
    stack.append(JSArray())


def append_to_list(stack: list[Value], _scope: Scope) -> None:
    """Put a value at the end of the array below it."""
    value = stack.pop()
    cast(JSArray, stack[-1]).append(value)


def extend_list(budget: Budget) -> Instruction:
    """Make the instruction for a ``...a`` in an array or a call.

    Args:
        budget: The drawing's budget.

    Returns:
        The instruction, which puts the value's items in the array below it.

    """

    def run(stack: list[Value], _scope: Scope) -> None:
        """Take the value and add its items."""
        value = stack.pop()
        cast(JSArray, stack[-1]).extend(spread_items(budget, value))

    return run


def charge_size(budget: Budget) -> Instruction:
    """Make the instruction that ends an array or object literal.

    Args:
        budget: The drawing's budget.

    Returns:
        The instruction, which charges all that the literal stands for.

    """

    def run(stack: list[Value], _scope: Scope) -> None:
        """Charge the value's size and leave it."""
        spend(budget, logical_size(stack[-1]))

    return run


def start_object(stack: list[Value], _scope: Scope) -> None:
    """Add an empty object, for the instructions that follow to fill."""
    stack.append(JSObject())


def refuse_key(key: str) -> Instruction:
    """Make the instruction that refuses a key no object may have.

    Args:
        key: The key.

    Returns:
        The instruction.

    """

    def run(_stack: list[Value], _scope: Scope) -> None:
        """Refuse."""
        raise ExprError(f"Blocked key {key}", RefusalCode.BLOCKED)

    return run


def set_key(key: str, budget: Budget) -> Instruction:
    """Make the instruction that puts a value in the object below it.

    Args:
        key: The key to put it under.
        budget: The drawing's budget: a long key may be compared with an equal one.

    Returns:
        The instruction. It refuses a function under a name JavaScript converts with.

    """

    def run(stack: list[Value], _scope: Scope) -> None:
        """Take the value and put it in the object."""
        value = stack.pop()
        if key in _CONVERSIONS and isinstance(value, JSFunction):
            raise ExprError(f"Blocked key {key}", RefusalCode.BLOCKED)
        charge_scan(budget, len(key))
        cast(JSObject, stack[-1])[key] = value

    return run


def read_named(name: str, budget: Budget, *, is_called: bool) -> Instruction:
    """Make the instruction for ``a.name``.

    Args:
        name: The property.
        budget: The drawing's budget: a long name may be compared with an equal one.
        is_called: Whether it is called next; then its owner stays, for ``this``.

    Returns:
        The instruction.

    """

    def run(stack: list[Value], _scope: Scope) -> None:
        """Read the property of the last value."""
        charge_scan(budget, len(name))
        value = read_property(stack[-1], name, is_called=is_called)
        if is_called:
            stack.append(value)
        else:
            stack[-1] = value

    return run


def read_computed(budget: Budget, *, is_called: bool) -> Instruction:
    """Make the instruction for ``a[key]``.

    Args:
        budget: The drawing's budget: an array as a key becomes text, and a long text
            may be compared with an equal one.
        is_called: Whether it is called next; then its owner stays, for ``this``.

    Returns:
        The instruction.

    """

    def run(stack: list[Value], _scope: Scope) -> None:
        """Take the key and read that property of the value below it."""
        key = stack.pop()
        charge_conversion(budget, key)
        if isinstance(key, str):
            charge_scan(budget, len(key))
        value = read_property(stack[-1], key, is_called=is_called)
        if is_called:
            stack.append(value)
        else:
            stack[-1] = value

    return run


def add_no_owner(stack: list[Value], _scope: Scope) -> None:
    """Put undefined below a function that was not read from anything."""
    stack.insert(-1, UNDEFINED)


def call(budget: Budget) -> Instruction:
    """Make the instruction for a call.

    Args:
        budget: The drawing's budget.

    Returns:
        The instruction, which takes the function's owner, the function and an array of
        its arguments.

    """

    def run(stack: list[Value], _scope: Scope) -> None:
        """Replace the three by what the call returns."""
        arguments = cast(JSArray, stack.pop())
        function = stack.pop()
        stack[-1] = call_function(budget, function, stack[-1], arguments)

    return run


def make_function(parameters: list[str], body: Code, budget: Budget) -> Instruction:
    """Make the instruction for an arrow function.

    Args:
        parameters: The names of what it is given.
        body: The instructions that work out what it gives back.
        budget: The drawing's budget.

    Returns:
        The instruction, which adds the function. The function sees the names around it
        and refuses to run inside too many others.

    """

    def make(stack: list[Value], scope: Scope) -> None:
        """Add the function, tied to the scope it is made in."""
        names = len(scope) + len(parameters)

        def run(_this: Value, arguments: list[Value]) -> Value:
            """Run the body with the arguments under their names."""
            budget.depth += 1
            try:
                if budget.depth > _MAX_CALL_DEPTH:
                    raise ExprError("Calls nested too deeply", RefusalCode.TOO_DEEP)
                charge_names(budget, names)
                inner = dict(scope)
                for index, parameter in enumerate(parameters):
                    inner[parameter] = argument(arguments, index)
                return run_code(body, inner, budget)
            finally:
                budget.depth -= 1

        stack.append(JSFunction(run))

    return make
