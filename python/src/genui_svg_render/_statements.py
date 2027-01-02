"""The instructions for functions with statements in braces, and for patterns.

As those in ``_instructions``, they work on a stack of values. Each name such a function
defines is a ``Variable`` in the scope, so that the functions inside it see a change.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast

from genui_svg_render._budget import (
    CONTAINER_COST,
    NEW_KEY_COST,
    Budget,
    charge_function,
    charge_names,
    charge_scan,
    note_change,
    spend,
)
from genui_svg_render._containers import (
    BlockScope,
    JSSet,
    ListIterator,
    Scope,
    Variable,
    items_of,
    require_own,
    require_resizable,
    spread_items,
)
from genui_svg_render._errors import ExprError, RefusalCode
from genui_svg_render._instructions import (
    MAX_CALL_DEPTH,
    Code,
    Instruction,
    Names,
    run_code,
)
from genui_svg_render._operators import charge_conversion
from genui_svg_render._own_methods import argument
from genui_svg_render._properties import read_property, refuse_key
from genui_svg_render._tree import Declared
from genui_svg_render._values import (
    UNDEFINED,
    EmptyPlaces,
    JSArray,
    JSFunction,
    JSNamespace,
    JSObject,
    Value,
    is_array_index,
    is_small,
    logical_size,
    to_number,
    to_text,
)


def nothing(_stack: list[Value], _scope: Scope) -> None:
    """Do nothing, where only steps have to be charged.

    Steps are charged with an instruction. Those counted just before a place where a
    jump arrives need one to themselves, or whoever jumps there would pay for them too.
    """


def drop(stack: list[Value], _scope: Scope) -> None:
    """Take a value that nobody needs.

    Args:
        stack: The stack, with the value last.

    """
    stack.pop()


# ---------- scopes ----------


def _declare(scope: Scope, names: list[Declared]) -> None:
    """Add variables that have no value yet.

    Args:
        scope: The scope they are added to.
        names: The variables.

    """
    for declared in names:
        scope[declared.name] = Variable(is_constant=declared.is_constant)


def new_scope(scope: Scope, names: list[Declared], budget: Budget) -> BlockScope:
    """Make the scope of a block or of a loop's round.

    Args:
        scope: The names around it.
        names: What it defines.
        budget: The drawing's budget, charged for the names copied.

    Returns:
        The scope.

    Raises:
        ExprError: If the budget runs out.

    """
    charge_names(budget, len(scope) + len(names))
    inner = BlockScope(scope)
    _declare(inner, names)
    return inner


def open_scope(names: list[Declared], budget: Budget) -> Instruction:
    """Make the instruction that starts a block.

    Args:
        names: What the block defines.
        budget: The drawing's budget.

    Returns:
        The instruction, after which the block's scope is used.

    """
    return lambda _stack, scope: new_scope(scope, names, budget)


def close_scopes(count: int) -> Instruction:
    """Make the instruction that ends blocks.

    One instruction can end several, because a ``break`` or ``continue`` leaves all
    blocks between it and its loop at once.

    Args:
        count: How many.

    Returns:
        The instruction, after which the scope around them is used.

    """

    def run(_stack: list[Value], scope: Scope) -> Scope:
        """Go back to the scope around the blocks.

        Args:
            scope: That of the innermost one.

        Returns:
            The scope around them all.

        """
        for _ in range(count):
            # Each of them was opened by ``open_scope`` or ``renew_scope``.
            scope = cast(BlockScope, scope).outer
        return scope

    return run


def renew_scope(names: list[Declared], budget: Budget) -> Instruction:
    """Make the instruction that gives a loop's next round variables of its own.

    A function made in the round before keeps those of that round.

    The new scope takes the place of the old one: it stands inside the same scope around
    the loop, so the rounds don't nest.

    Args:
        names: The loop's variables.
        budget: The drawing's budget.

    Returns:
        The instruction, after which a scope with new variables of the same values is
        used.

    """

    def run(_stack: list[Value], scope: Scope) -> Scope:
        """Make the new scope.

        Args:
            scope: That of the round before.

        Returns:
            The new one.

        Raises:
            ExprError: If the budget runs out.

        """
        inner = new_scope(scope, names, budget)
        inner.outer = cast(BlockScope, scope).outer
        for declared in names:
            before = cast(Variable, scope[declared.name])
            _set_first(inner, declared.name, before.value)
        return inner

    return run


def declare_here(names: list[Declared]) -> Instruction:
    """Make the instruction that adds a function's variables to its own scope.

    Args:
        names: The variables.

    Returns:
        The instruction. The call has paid for them.

    """
    return lambda _stack, scope: _declare(scope, names)


# ---------- names and patterns ----------


def _set_first(scope: Scope, name: str, value: Value) -> None:
    """Give a variable its first value.

    Args:
        scope: The scope that has it.
        name: Its name.
        value: The value.

    """
    # The scope was opened with a variable for every name defined in it.
    variable = cast(Variable, scope[name])
    variable.value = value
    variable.is_set = True


def initialize(name: str) -> Instruction:
    """Make the instruction that gives a variable its first value.

    Args:
        name: The variable.

    Returns:
        The instruction, which takes the value.

    """
    return lambda stack, scope: _set_first(scope, name, stack.pop())


def store(name: str) -> Instruction:
    """Make the instruction that puts a value in the scope that never changes.

    It is used where nothing can assign to the name and none is asked for before its
    turn, as for the parameters of a function that is one expression. A plain value in
    the scope is faster to read than a variable.

    Args:
        name: The name.

    Returns:
        The instruction, which takes the value.

    """

    def run(stack: list[Value], scope: Scope) -> None:
        """Take the value.

        Args:
            stack: The stack, with the value last.
            scope: The scope it goes to, which only this code uses.

        """
        scope[name] = stack.pop()

    return run


def require_properties(stack: list[Value], _scope: Scope) -> None:
    """Refuse a value that an object pattern cannot take apart.

    Args:
        stack: The stack, with the value last.

    Raises:
        ExprError: If it is null or undefined.

    """
    value = stack[-1]
    if value is None or value is UNDEFINED:
        raise ExprError(f"Cannot take {to_text(value)} apart", RefusalCode.BAD_TYPE)


def pick_property(name: str, budget: Budget) -> Instruction:
    """Make the instruction that reads one property for an object pattern.

    A missing property gives undefined, which a fallback then replaces. The object stays
    for the next property of the pattern.

    Args:
        name: The property.
        budget: The drawing's budget: a long name may be compared with an equal one.

    Returns:
        The instruction, which leaves the object below the property.

    """

    def run(stack: list[Value], _scope: Scope) -> None:
        """Add the property's value.

        Args:
            stack: The stack, with the object last.

        Raises:
            ExprError: If the property may not be read, or the budget runs out.

        """
        charge_scan(budget, len(name))
        stack.append(read_property(stack[-1], name, is_called=False))

    return run


def take_item(budget: Budget) -> Instruction:
    """Make the instruction that gives the next place of a list pattern its item.

    One instruction reads one item, so the iterator goes no further than the pattern has
    places.

    Args:
        budget: The drawing's budget.

    Returns:
        The instruction, which leaves what ``start_items`` made below the item. That is
        undefined after the last one.

    """

    def run(stack: list[Value], _scope: Scope) -> None:
        """Add the item.

        Args:
            stack: The stack, with the iterator last.

        Raises:
            ExprError: If the budget runs out.

        """
        item = cast(ListIterator, stack[-1]).next(budget)
        stack.append(UNDEFINED if item is None else item[0])

    return run


def take_rest(budget: Budget) -> Instruction:
    """Make the instruction for the ``...rest`` of a list pattern.

    It takes all that the places before it left over, so the iterator is at its end
    afterwards.

    Args:
        budget: The drawing's budget.

    Returns:
        The instruction, which leaves the iterator below the new array.

    """

    def run(stack: list[Value], _scope: Scope) -> None:
        """Add an array of the items left.

        Args:
            stack: The stack, with the iterator last.

        Raises:
            ExprError: If the budget runs out.

        """
        rest = JSArray(cast(ListIterator, stack[-1]).take_all(budget))
        spend(budget, logical_size(rest, budget))
        stack.append(rest)

    return run


def pick_item(index: int) -> Instruction:
    """Make the instruction that reads one argument for a parameter.

    Args:
        index: Its place.

    Returns:
        The instruction, which leaves the list below the item.

    """
    return lambda stack, _scope: stack.append(argument(cast(JSArray, stack[-1]), index))


def pick_rest(start: int, budget: Budget) -> Instruction:
    """Make the instruction for the ``...rest`` of a function's parameters.

    The arguments are a plain list here and no iterator, so their items from one place
    on are copied.

    Args:
        start: The place of the first item in it.
        budget: The drawing's budget.

    Returns:
        The instruction, which leaves the list below the new array.

    """

    def run(stack: list[Value], _scope: Scope) -> None:
        """Add an array of the items left.

        Args:
            stack: The stack, with the list last.

        Raises:
            ExprError: If the budget runs out.

        """
        rest = JSArray(cast(JSArray, stack[-1])[start:])
        spend(budget, logical_size(rest, budget))
        stack.append(rest)

    return run


def jump_if_given(target: int) -> Instruction:
    """Make the instruction that skips a fallback nobody needs.

    Only undefined asks for the fallback, as in JavaScript. Null, 0 and an empty text
    are values.

    Args:
        target: Where the fallback ends.

    Returns:
        The instruction. It takes an undefined and goes on, or leaves any other value
        and jumps.

    """

    def run(stack: list[Value], _scope: Scope) -> int | None:
        """Look at the value.

        Args:
            stack: The stack, with the value last.

        Returns:
            The target, or None to work out the fallback.

        """
        if stack[-1] is not UNDEFINED:
            return target
        stack.pop()
        return None

    return run


# ---------- loops ----------


def start_items(budget: Budget) -> Instruction:
    """Make the instruction that starts a ``for…of`` or a list pattern.

    Both read item by item and may stop early, which is why they need an iterator and
    not a copy.

    Args:
        budget: The drawing's budget.

    Returns:
        The instruction, which replaces the list by an iterator over it.

    """

    def run(stack: list[Value], _scope: Scope) -> None:
        """Replace the list.

        Args:
            stack: The stack, with the list last.

        Raises:
            ExprError: As ``items_of`` does.

        """
        stack[-1] = items_of(budget, stack[-1])

    return run


def next_item(target: int, budget: Budget) -> Instruction:
    """Make the instruction that gives a ``for…of`` its next item.

    The iterator reads its list only now, so items that the loop's body added are seen
    too, as in JavaScript. Each item is charged when it is read.

    Args:
        target: Where the loop ends.
        budget: The drawing's budget.

    Returns:
        The instruction, which adds the item, or jumps when there is none.

    """

    def run(stack: list[Value], _scope: Scope) -> int | None:
        """Add the item.

        Args:
            stack: The stack, with the iterator last.

        Returns:
            The target after the last item, else None.

        Raises:
            ExprError: If the budget runs out.

        """
        item = cast(ListIterator, stack[-1]).next(budget)
        if item is None:
            return target
        stack.append(item[0])
        return None

    return run


# ---------- changes ----------


def _set_name(names: Names, name: str, value: Value, scope: Scope) -> None:
    """Do ``name = value``, for a variable of the function's own code.

    Only a variable, which a function's own ``let`` or parameter makes, can be changed.
    Every other name belongs to something that others see too, so changing it could
    alter another part of the picture. Whether a name is unknown or only not changeable
    gives two different refusals.

    Args:
        names: The names beyond the scope's.
        name: The variable's name.
        value: What it gets.
        scope: The names the assignment can see.

    Raises:
        ExprError: If it is a constant, has no value yet, is nowhere, or is no variable
            of this code: a loop's of the template, a definition or a global.

    """
    variable = scope.get(name)
    if not isinstance(variable, Variable):
        if not names.has(name, scope):
            raise ExprError(f"Unknown name {name}", RefusalCode.UNKNOWN_NAME)
        raise ExprError(f"{name} cannot be changed here", RefusalCode.BLOCKED)
    if not variable.is_set:
        raise ExprError(f"{name} has no value yet", RefusalCode.UNKNOWN_NAME)
    if variable.is_constant:
        raise ExprError(f"{name} is a constant", RefusalCode.NATIVE_ERROR)
    if variable.is_shared:
        raise ExprError(f"{name} cannot be changed any more", RefusalCode.BLOCKED)
    variable.value = value


def _set_property(owner: Value, key: Value, value: Value, budget: Budget) -> None:
    """Do ``owner[key] = value``, for an array or object the same code made.

    An array takes one at a place it has, or at its end. A place further on would leave
    holes. The places of ``Array(n)`` can only be filled with ``fill``.

    Args:
        owner: What is changed.
        key: The name or place, already charged. A name the object doesn't have yet
            costs ``NEW_KEY_COST``, since it is kept.
        value: What it gets, which is charged for everything it stands for.
        budget: The drawing's budget.

    Raises:
        ExprError: If ``owner`` cannot have the property, it or the name may not be
            changed, or the budget runs out.

    """
    name = to_text(key)
    if owner is None or owner is UNDEFINED:
        raise ExprError(f"Cannot set {name} of {to_text(owner)}", RefusalCode.BAD_TYPE)
    refuse_key(name, value)
    before: Value = UNDEFINED
    if isinstance(owner, JSArray) and not isinstance(owner, EmptyPlaces):
        require_own(owner, budget)
        if not is_array_index(name):
            raise ExprError(
                f"Unsupported property {name}", RefusalCode.UNSUPPORTED_PROPERTY
            )
        place = int(name)
        is_new = place == len(owner)
        if place > len(owner):
            raise ExprError("An array cannot have holes", RefusalCode.BAD_TYPE)
        if is_new:
            require_resizable(owner, budget)
        else:
            before = owner[place]
    elif isinstance(owner, JSObject):
        require_own(owner, budget)
        is_new = name not in owner
        before = owner.get(name)
    elif isinstance(owner, JSNamespace) and owner.name == "Math":
        raise ExprError("Math cannot be changed", RefusalCode.BLOCKED)
    else:
        raise ExprError(f"Cannot set {name} of this value", RefusalCode.BAD_TYPE)

    # An empty text has no size, and still takes a place.
    size = max(1, logical_size(value, budget))
    is_new_key = is_new and isinstance(owner, JSObject)
    spend(budget, size + (NEW_KEY_COST if is_new_key else 0))
    if is_new or not is_small(before) or not is_small(value):
        note_change(budget)
    if isinstance(owner, JSObject):
        owner[name] = value
    elif is_new:
        owner.append(value)
    else:
        owner[place] = value


def assign_name(name: str, names: Names) -> Instruction:
    """Make the instruction for ``name = value``.

    Args:
        name: The variable.
        names: The names beyond the scope's.

    Returns:
        The instruction, which leaves the value.

    """
    return lambda stack, scope: _set_name(names, name, stack[-1], scope)


def charge_key(budget: Budget) -> Instruction:
    """Make the instruction that charges the key of ``owner[key] = value``.

    It runs before the new value is worked out, so a key that can't be one is refused
    first.

    Args:
        budget: The drawing's budget: an array as a key becomes text, and a long text
            may be compared with an equal one.

    Returns:
        The instruction, which leaves the key.

    """

    def run(stack: list[Value], _scope: Scope) -> None:
        """Charge the key.

        Args:
            stack: The stack, with the key last.

        Raises:
            ExprError: If the key is a function, or the budget runs out.

        """
        charge_conversion(budget, stack[-1])
        if isinstance(stack[-1], str):
            charge_scan(budget, len(stack[-1]))

    return run


def read_target(stack: list[Value], _scope: Scope) -> None:
    """Add the value a property has before it is changed.

    Args:
        stack: The stack, with the owner and the key last.

    Raises:
        ExprError: If the property may not be read.

    """
    stack.append(read_property(stack[-2], stack[-1], is_called=False))


def assign_property(budget: Budget) -> Instruction:
    """Make the instruction for ``owner[key] = value``.

    The value takes the owner's place on the stack, since ``a = b = 1`` needs it again.

    Args:
        budget: The drawing's budget.

    Returns:
        The instruction, which takes the owner, the key and the value and leaves the
        value.

    """

    def run(stack: list[Value], _scope: Scope) -> None:
        """Set the property.

        Args:
            stack: The stack, with the owner, the key and the value last.

        Raises:
            ExprError: As ``_set_property`` does.

        """
        value = stack.pop()
        key = stack.pop()
        _set_property(stack[-1], key, value, budget)
        stack[-1] = value

    return run


def _stepped(old: Value, by: float, budget: Budget) -> tuple[float, float]:
    """Work out ``old++`` or ``old--``.

    Args:
        old: The value before.
        by: What is added.
        budget: The drawing's budget.

    Returns:
        The value before as a number, and the one after.

    Raises:
        ExprError: If the value is a function, or the budget runs out.

    """
    if type(old) is float:
        return old, old + by
    charge_conversion(budget, old)
    if isinstance(old, str):
        charge_scan(budget, len(old))
    before = to_number(old)
    return before, before + by


def step_name(
    name: str, by: float, names: Names, budget: Budget, *, is_prefix: bool
) -> Instruction:
    """Make the instruction for ``name++`` and the like.

    The value before is turned into a number first, so ``i++`` gives a number even when
    ``i`` held a text.

    Args:
        name: The variable.
        by: What is added.
        names: The names beyond the scope's.
        budget: The drawing's budget.
        is_prefix: Whether the expression's value is the new one.

    Returns:
        The instruction, which adds that value.

    """

    def run(stack: list[Value], scope: Scope) -> None:
        """Change the variable.

        Args:
            stack: The stack.
            scope: The names it can see.

        Raises:
            ExprError: If the variable may not be read or changed.

        """
        before, after = _stepped(names.read(name, scope), by, budget)
        _set_name(names, name, after, scope)
        stack.append(after if is_prefix else before)

    return run


def step_property(by: float, budget: Budget, *, is_prefix: bool) -> Instruction:
    """Make the instruction for ``owner[key]++`` and the like.

    The owner and the key are worked out once and used for both reading and setting, so
    an expression in the brackets doesn't run twice.

    Args:
        by: What is added.
        budget: The drawing's budget.
        is_prefix: Whether the expression's value is the new one.

    Returns:
        The instruction, which replaces the owner and the key by that value.

    """

    def run(stack: list[Value], _scope: Scope) -> None:
        """Change the property.

        Args:
            stack: The stack, with the owner and the key last.

        Raises:
            ExprError: If the property may not be read or changed.

        """
        key = stack.pop()
        old = read_property(stack[-1], key, is_called=False)
        before, after = _stepped(old, by, budget)
        _set_property(stack[-1], key, after, budget)
        stack[-1] = after if is_prefix else before

    return run


def delete_property(budget: Budget) -> Instruction:
    """Make the instruction for ``delete owner[key]``.

    Only an object that the same code made can lose a property. An array is refused,
    because that would leave a hole. Deleting what isn't there does nothing and still
    gives true, as in JavaScript.

    Args:
        budget: The drawing's budget.

    Returns:
        The instruction, which replaces the owner and the key by true.

    """

    def run(stack: list[Value], _scope: Scope) -> None:
        """Delete the property, if there is one.

        Args:
            stack: The stack, with the owner and the key last.

        Raises:
            ExprError: If the owner is no object, or it or the name may not be changed.

        """
        name = to_text(stack.pop())
        owner = stack[-1]
        if not isinstance(owner, JSObject):
            raise ExprError(
                "Only a property of an object can be deleted", RefusalCode.BAD_TYPE
            )
        refuse_key(name, UNDEFINED)
        require_own(owner, budget)
        note_change(budget)
        owner.pop(name, None)
        stack[-1] = True

    return run


# ---------- objects, sets and functions ----------


def spread_into_object(budget: Budget) -> Instruction:
    """Make the instruction for a ``...value`` in an object literal.

    Null and undefined add nothing, as in JavaScript. A property that is there already
    is replaced and keeps its place.

    Args:
        budget: The drawing's budget, charged for each property before it is copied: the
            same object can be spread many times into one that counts each name once. A
            long key may be compared with an equal one, too.

    Returns:
        The instruction, which takes the value and copies its properties into the
        object below it.

    """

    def run(stack: list[Value], _scope: Scope) -> None:
        """Copy the properties.

        Args:
            stack: The stack, with the object and then the value last.

        Raises:
            ExprError: If the value is no object, or the budget runs out.

        """
        value = stack.pop()
        if value is None or value is UNDEFINED:
            return
        if not isinstance(value, JSObject):
            raise ExprError("Only an object can be spread here", RefusalCode.BAD_TYPE)
        made = cast(JSObject, stack[-1])
        spend(budget, len(value))
        for key, item in value.listed_items():
            refuse_key(key, item)
            charge_scan(budget, len(key))
            made[key] = item

    return run


def make_set(budget: Budget) -> Instruction:
    """Make the instruction for ``new Set(items)``.

    An item that is there twice is kept once, where it stood first.

    Args:
        budget: The drawing's budget.

    Returns:
        The instruction, which replaces the list of items, or null for none, by the set.

    """

    def run(stack: list[Value], _scope: Scope) -> None:
        """Make the set.

        Args:
            stack: The stack, with the items last.

        Raises:
            ExprError: As ``spread_items`` does.

        """
        spend(budget, CONTAINER_COST)
        items = stack[-1]
        made = JSSet()
        if items is not None and items is not UNDEFINED:
            for item in spread_items(budget, items):
                made.add(item)
        stack[-1] = made

    return run


@dataclass(frozen=True, eq=False)
class FunctionPlan:
    """A function that is more than one expression of its plain parameters.

    Attributes:
        name: Its own name, by which it can call itself, or None.
        parameters: The parameters that are variables, because it has statements or a
            fallback could ask for one before its turn.
        names: How many names a call adds to those around the function.
        code: What takes the arguments, an array on the stack, and leaves the result.

    """

    name: str | None
    parameters: list[Declared]
    names: int
    code: Code


def make_long_function(
    plan: FunctionPlan, visible: Names, budget: Budget
) -> Instruction:
    """Make the instruction for a function with statements, patterns or fallbacks.

    It keeps the names around it, and each call gets a copy of them with its own names
    added, so that calls don't see each other's variables. ``_function_code`` in the
    evaluator writes the code that takes the arguments apart.

    Args:
        plan: The function.
        visible: The names beyond those of a scope, as for ``make_function``.
        budget: The drawing's budget.

    Returns:
        The instruction, which adds the function. It sees the names around it and
        refuses to run inside too many others.

    """

    def make(stack: list[Value], scope: Scope) -> None:
        """Add the function, tied to the scope it is made in.

        Making it costs size, for the names around it too, because it keeps them for as
        long as it exists. A function with a name can call itself by it.

        Args:
            stack: The stack.
            scope: The names the function will see besides its own.

        """
        charge_function(budget, len(scope))
        names = len(scope) + plan.names
        find = visible.find

        def run(_this: Value, arguments: list[Value]) -> Value:
            """Run the code with the arguments.

            Args:
                arguments: What it is called with.

            Returns:
                What it gives back.

            Raises:
                ExprError: If calls are nested too deeply, the budget runs out, or the
                    code is refused.

            """
            find_before = visible.find
            visible.find = find
            budget.depth += 1
            try:
                if budget.depth > MAX_CALL_DEPTH:
                    raise ExprError("Calls nested too deeply", RefusalCode.TOO_DEEP)
                charge_names(budget, names)
                inner: Scope = dict(scope)
                if plan.name is not None:
                    inner[plan.name] = made
                _declare(inner, plan.parameters)
                return run_code(plan.code, inner, budget, [JSArray(arguments)])
            finally:
                budget.depth -= 1
                visible.find = find_before

        made = JSFunction(run, scope=scope)
        stack.append(made)

    return make
