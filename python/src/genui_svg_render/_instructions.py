"""The instructions an expression is turned into, and what runs them.

They work on a stack of values, as Python's own code does. Each function here either is
an instruction or makes one.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import cast

from genui_svg_render._budget import (
    Budget,
    charge_function,
    charge_names,
    charge_scan,
    out_of_budget,
    spend,
)
from genui_svg_render._calls import call_function
from genui_svg_render._containers import (
    Definition,
    Scope,
    Variable,
    spread_items,
)
from genui_svg_render._errors import ExprError, RefusalCode
from genui_svg_render._operators import (
    ON_NUMBERS,
    apply_operator,
    charge_conversion,
    charge_operands,
)
from genui_svg_render._own_methods import argument
from genui_svg_render._prices import power_steps
from genui_svg_render._properties import read_property, refuse_key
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

# Functions calling each other deeper than this are refused.
MAX_CALL_DEPTH = 64

# One instruction takes what it needs from the end of the stack and adds what it makes.
# It returns the position of the instruction to go on with, or None for the next one.
# One that opens or closes a block returns the scope for the next ones.
type Instruction = Callable[[list[Value], Scope], int | Scope | None]

# Instructions, each with the steps to charge before it: the syntax-tree nodes that
# begin there. That is where the TypeScript package charges them.
type Code = list[tuple[int, Instruction]]


@dataclass(eq=False)
class Names:
    """The names of a drawing beyond those of a scope.

    Attributes:
        built_in: The global names.
        find: Finds what a ``{@body}`` line defined, or None. Its names come first. A
            function and a definition put the one of the place where they are written
            here while they run, and the one before back afterwards.

    """

    built_in: dict[str, Value]
    find: Callable[[str], Definition | None] = lambda _name: None

    def read(self, name: str, scope: Scope) -> Value:
        """Give the value of a name.

        The scope comes first, then the definitions, then the built-in names, so a
        drawing can use a name such as ``name`` for itself. A variable that is declared
        further down has no value yet; reading it is refused, as in JavaScript.

        Args:
            name: The name.
            scope: The names that come before these.

        Returns:
            The value.

        Raises:
            ExprError: If nothing has it, or it has no value yet, or as its definition
                does.

        """
        if name in scope:
            found = scope[name]
        else:
            definition = self.find(name)
            if definition is not None:
                return definition.read(name)
            if name not in self.built_in:
                raise ExprError(f"Unknown name {name}", RefusalCode.UNKNOWN_NAME)
            return self.built_in[name]
        if isinstance(found, Variable):
            if not found.is_set:
                raise ExprError(f"{name} has no value yet", RefusalCode.UNKNOWN_NAME)
            return found.value
        return found.read(name) if isinstance(found, Definition) else found

    def has(self, name: str, scope: Scope) -> bool:
        """Say whether something has a name.

        Args:
            name: The name.
            scope: The names that come before these.

        Returns:
            Whether ``read`` would find it.

        """
        return name in scope or self.find(name) is not None or name in self.built_in


def run_code(
    code: Code, scope: Scope, budget: Budget, stack: list[Value] | None = None
) -> Value:
    """Run instructions.

    Each instruction comes with the steps it stands for, which are taken off before it
    runs. It works on the stack and gives back nothing, the place to go on at, or the
    scope to use from now on. A loop and not calls inside each other, so the depth of an
    expression costs no Python stack.

    Args:
        code: The instructions.
        scope: The names they can see.
        budget: The drawing's budget.
        stack: What the first instruction finds on the stack; nothing when left out.

    Returns:
        The value they leave last.

    Raises:
        ExprError: If one of them refuses, or the budget runs out.

    """
    if stack is None:
        stack = []
    position = 0
    end = len(code)
    while position < end:
        steps, instruction = code[position]
        if steps:
            budget.steps -= steps
            if not (budget.steps >= 0 and budget.size >= 0):
                raise out_of_budget(budget)
        target = instruction(stack, scope)
        if target is None:
            position += 1
        elif isinstance(target, int):
            position = target
        else:
            scope = target
            position += 1
    return stack.pop()


def unfilled(_stack: list[Value], _scope: Scope) -> int | None:
    """Stand where a jump will be; it is always replaced before it can run.

    Returns:
        Nothing: it never returns.

    Raises:
        AssertionError: Always. Running it would mean that the evaluator forgot a jump,
            which is a bug here and nothing a drawing can cause.

    """
    raise AssertionError


def push(value: Value) -> Instruction:
    """Make the instruction that adds a value written in the source.

    Args:
        value: The value.

    Returns:
        The instruction.

    """

    def run(stack: list[Value], _scope: Scope) -> None:
        """Add the value.

        Args:
            stack: The stack.

        """
        stack.append(value)

    return run


def look_up(name: str, names: Names) -> Instruction:
    """Make the instruction that adds the value of a name.

    The name is looked up each time the instruction runs, because a function can run it
    with other values.

    Args:
        name: The name.
        names: Those beyond the scope's.

    Returns:
        The instruction. It refuses a name that is neither.

    """

    def run(stack: list[Value], scope: Scope) -> None:
        """Add the name's value.

        Args:
            stack: The stack.
            scope: The names of the drawing.

        Raises:
            ExprError: As ``Names.read`` does.

        """
        stack.append(names.read(name, scope))

    return run


def type_of_name(name: str, names: Names, budget: Budget) -> Instruction:
    """Make the instruction for ``typeof name``, where the name may be unknown.

    It is an instruction of its own because ``typeof`` is the one operator that takes a
    name nothing defines, without an error.

    Args:
        name: The name.
        names: Those beyond the scope's.
        budget: The drawing's budget: reading a name that is known is a step.

    Returns:
        The instruction, which gives ``undefined`` for an unknown name.

    """

    def run(stack: list[Value], scope: Scope) -> None:
        """Add the name of the type.

        Args:
            stack: The stack.
            scope: The names of the drawing.

        Raises:
            ExprError: As ``Names.read`` does for a name that is known.

        """
        if names.has(name, scope):
            spend(budget)
            stack.append(type_name(names.read(name, scope)))
        else:
            stack.append("undefined")

    return run


def type_of(stack: list[Value], _scope: Scope) -> None:
    """Replace a value by the name of its type.

    Args:
        stack: The stack, with the value last.

    """
    stack[-1] = type_name(stack[-1])


def negate(stack: list[Value], _scope: Scope) -> None:
    """Replace a value by whether it counts as false.

    Args:
        stack: The stack, with the value last.

    """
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
        """Replace the value by its number.

        Args:
            stack: The stack, with the value last.

        Raises:
            ExprError: If the value is a function, or the budget runs out.

        """
        value = stack[-1]
        charge_conversion(budget, value)
        if isinstance(value, str):
            charge_scan(budget, len(value))
        number = to_number(value)
        stack[-1] = -number if is_negative else number

    return run


def _raise_to_power(budget: Budget) -> Instruction:
    """Make the instruction for ``**``.

    It has one of its own because a power that has to be worked out with a logarithm
    costs more steps than one, for two numbers as well. Asking for that in ``operate``
    would slow down every other operator.

    Args:
        budget: The drawing's budget.

    Returns:
        The instruction.

    """

    def run(stack: list[Value], _scope: Scope) -> None:
        """Replace the two operands by the power.

        Args:
            stack: The stack, with the base and then the exponent last.

        Raises:
            ExprError: If an operand is a function, or the budget runs out.

        """
        exponent = stack.pop()
        base = stack[-1]
        if type(base) is not float or type(exponent) is not float:
            charge_operands(budget, "**", base, exponent)
        if steps := power_steps(exponent):
            spend(budget, steps=steps)
        stack[-1] = apply_operator("**", base, exponent)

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
    if name == "**":
        return _raise_to_power(budget)
    on_numbers = ON_NUMBERS[name]

    def run(stack: list[Value], _scope: Scope) -> None:
        """Replace the two operands by the result.

        Args:
            stack: The stack, with the left and then the right operand last.

        Raises:
            ExprError: If an operand is a function, or the budget runs out.

        """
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
        """Make the instruction for a target.

        Args:
            target: Where the right side ends.

        Returns:
            The instruction.

        """

        def run(stack: list[Value], _scope: Scope) -> int | None:
            """Keep the left value and jump, or drop it and go on.

            Args:
                stack: The stack, with the left value last.

            Returns:
                Where the right side ends, or None to work it out.

            """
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
        """Make the instruction for a target.

        Args:
            target: Where the chain ends.

        Returns:
            The instruction.

        """

        def run(stack: list[Value], _scope: Scope) -> int | None:
            """Leave undefined as the chain's value and jump, or go on.

            Args:
                stack: The stack, with what stands before the ``?.`` last.

            Returns:
                Where the chain ends, or None to go on.

            """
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
        """Replace the value by its text.

        Args:
            stack: The stack, with the value last.

        Raises:
            ExprError: If the value is a function, or the budget runs out.

        """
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
        """Replace the values by the text.

        Args:
            stack: The stack, with one text for each gap last.

        Raises:
            ExprError: If the budget runs out.

        """
        pieces = [texts[0]]
        first = len(stack) - gaps
        for value, text in zip(stack[first:], texts[1:], strict=True):
            pieces += (cast(str, value), text)
        # Charged before they are joined: one long text can be in it many times.
        spend(budget, sum(map(len, pieces)))
        stack[first:] = ["".join(pieces)]

    return run


def start_list(stack: list[Value], _scope: Scope) -> None:
    """Add an empty array, for the instructions that follow to fill.

    Args:
        stack: The stack.

    """
    stack.append(JSArray())


def append_to_list(stack: list[Value], _scope: Scope) -> None:
    """Put a value at the end of the array below it.

    Args:
        stack: The stack, with the array and then the value last. The value is taken.

    """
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
        """Take the value and add its items.

        Args:
            stack: The stack, with the array and then the value last.

        Raises:
            ExprError: If the value is no array or text, or the budget runs out.

        """
        value = stack.pop()
        cast(JSArray, stack[-1]).extend(spread_items(budget, value))

    return run


def charge_size(budget: Budget) -> Instruction:
    """Make the instruction that ends an array or object literal.

    The items were charged as they were worked out. This adds what they hold: a list of
    ten long lists is as large as all ten.

    Args:
        budget: The drawing's budget.

    Returns:
        The instruction, which charges all that the literal stands for.

    """

    def run(stack: list[Value], _scope: Scope) -> None:
        """Charge the value's size and leave it.

        Args:
            stack: The stack, with the finished array or object last.

        Raises:
            ExprError: If the budget runs out.

        """
        spend(budget, logical_size(stack[-1], budget))

    return run


def start_object(stack: list[Value], _scope: Scope) -> None:
    """Add an empty object, for the instructions that follow to fill.

    Args:
        stack: The stack.

    """
    stack.append(JSObject())


def refuse_blocked_key(key: str) -> Instruction:
    """Make the instruction that refuses a key no object may have.

    Names such as ``constructor`` lead to the language's own functions in JavaScript, so
    no object of a drawing may have one.

    Args:
        key: The key.

    Returns:
        The instruction.

    """

    def run(_stack: list[Value], _scope: Scope) -> None:
        """Refuse.

        Raises:
            ExprError: Always. It runs only where JavaScript would set the key, so a
                branch that is not taken refuses nothing.

        """
        raise ExprError(f"Blocked key {key}", RefusalCode.BLOCKED)

    return run


def set_key(key: str, budget: Budget) -> Instruction:
    """Make the instruction that puts a value in the object below it.

    The object stays on the stack for the next property.

    Args:
        key: The key to put it under.
        budget: The drawing's budget: a long key may be compared with an equal one.

    Returns:
        The instruction. It refuses a function under a name JavaScript converts with.

    """

    def run(stack: list[Value], _scope: Scope) -> None:
        """Take the value and put it in the object.

        Args:
            stack: The stack, with the object and then the value last.

        Raises:
            ExprError: If the value is a function JavaScript would call to convert the
                object, or the budget runs out.

        """
        value = stack.pop()
        refuse_key(key, value)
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
        """Read the property of the last value.

        Args:
            stack: The stack, with the owner last.

        Raises:
            ExprError: If the property may not be read, or the budget runs out.

        """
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
        """Take the key and read that property of the value below it.

        Args:
            stack: The stack, with the owner and then the key last.

        Raises:
            ExprError: If the property may not be read, or the budget runs out.

        """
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
    """Put undefined below a function that was not read from anything.

    Args:
        stack: The stack, with the function last.

    """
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
        """Replace the three by what the call returns.

        Args:
            stack: The stack, with the owner, the function and the arguments last.

        Raises:
            ExprError: As ``call_function`` does.

        """
        arguments = cast(JSArray, stack.pop())
        function = stack.pop()
        stack[-1] = call_function(budget, function, stack[-1], arguments)

    return run


def make_function(
    parameters: list[str], body: Code, visible: Names, budget: Budget
) -> Instruction:
    """Make the instruction for a function that is one expression, ``x => x * 2``.

    Nearly every function of a drawing is one, and runs once per item, so this does no
    more than it must. ``_statements`` makes the others.

    Args:
        parameters: The names of what it is given.
        body: The instructions that work out what it gives back.
        visible: The names beyond those of a scope. What it finds changes with the code
            that runs, and a call puts back what the function could see where it was
            made.
        budget: The drawing's budget.

    Returns:
        The instruction, which adds the function. The function sees the names around it
        and refuses to run inside too many others.

    """

    def make(stack: list[Value], scope: Scope) -> None:
        """Add the function, tied to the scope it is made in.

        Making it costs size, for the names around it too, because it keeps them for as
        long as it exists. A call copies those names and adds its own, which is charged
        as steps when there are many.

        Args:
            stack: The stack.
            scope: The names the function will see besides its own.

        """
        charge_function(budget, len(scope))
        names = len(scope) + len(parameters)
        find = visible.find

        def run(_this: Value, arguments: list[Value]) -> Value:
            """Run the body with the arguments under their names.

            Args:
                arguments: What it is called with. One left out is undefined, and any
                    more are ignored.

            Returns:
                The body's value.

            Raises:
                ExprError: If calls are nested too deeply, the budget runs out, or the
                    body is refused.

            """
            find_before = visible.find
            visible.find = find
            budget.depth += 1
            try:
                if budget.depth > MAX_CALL_DEPTH:
                    raise ExprError("Calls nested too deeply", RefusalCode.TOO_DEEP)
                charge_names(budget, names)
                inner = dict(scope)
                for index, parameter in enumerate(parameters):
                    inner[parameter] = argument(arguments, index)
                return run_code(body, inner, budget)
            finally:
                budget.depth -= 1
                visible.find = find_before

        stack.append(JSFunction(run, scope=scope))

    return make
