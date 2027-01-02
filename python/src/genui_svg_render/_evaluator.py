"""Runs expressions, the last of three steps (see ``_tokens``).

The TypeScript package walks the syntax tree by recursion. Python allows far fewer calls
inside each other, so here a tree first becomes a flat list of instructions that work on
a stack of values, as Python's own code does. Only a call of one of the drawing's own
functions runs inside another run.

What an expression can reach is a list of what is allowed: the names it is given, a few
global names and their own properties, and the methods in ``_methods`` and
``_own_methods``. It can change the variables of its own functions and what it made
itself, and nothing else (see ``_containers``).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from genui_svg_render import _instructions, _statements
from genui_svg_render._budget import Budget, forget_state
from genui_svg_render._builtins import make_globals
from genui_svg_render._containers import Definition, Scope, Variable
from genui_svg_render._errors import ExprError, RefusalCode
from genui_svg_render._instructions import Code, Instruction, Names, run_code
from genui_svg_render._parser import parse
from genui_svg_render._properties import BLOCKED_NAMES
from genui_svg_render._tree import (
    ArrayLiteral,
    Assign,
    Binary,
    Block,
    Call,
    Conditional,
    Declaration,
    Declared,
    Delete,
    Do,
    Element,
    For,
    ForOf,
    Function,
    Group,
    Identifier,
    If,
    LeaveRound,
    ListPattern,
    Literal,
    Member,
    NewSet,
    Node,
    ObjectLiteral,
    ObjectPattern,
    Pattern,
    Return,
    Spread,
    Statement,
    Step,
    TemplateLiteral,
    Unary,
    names_in,
)
from genui_svg_render._values import UNDEFINED, Value, is_true
from genui_svg_render._walk import Walk, run_walk

# When an operator that may leave out its right side stops at its left one.
_STOPS_AT_LEFT: dict[str, Callable[[Value], bool]] = {
    "&&": lambda left: not is_true(left),
    "||": is_true,
    "??": lambda left: left is not None and left is not UNDEFINED,
}


def evaluate(source: str, scope: Scope, budget: Budget) -> Value:
    """Give the value of an expression.

    Args:
        source: The expression, as UTF-16 units.
        scope: The names it can see, beyond the global ones.
        budget: The drawing's budget.

    Returns:
        The value.

    Raises:
        ExprError: If the expression is not supported, may not do what it does, or
            costs too much.

    """
    drawing = _drawing(budget)
    code = drawing.codes.get(source)
    if code is None:
        # One inside a loop is parsed, and charged for it, once and not every round.
        code = _Compiler(drawing).compile(parse(source, budget))
        drawing.codes[source] = code
    return run_code(code, scope, budget)


def run_definition(block: Block, scope: Scope, budget: Budget) -> Scope:
    """Run the declarations of a ``{@body}`` line.

    Args:
        block: What ``parse_definition`` gave.
        scope: The names the line can see.
        budget: The drawing's budget.

    Returns:
        A scope that has the names it defines, as variables.

    Raises:
        ExprError: As ``evaluate`` does.

    """
    inner = _statements.new_scope(scope, block.names, budget)
    run_code(_Compiler(_drawing(budget)).compile_block(block), inner, budget)
    return inner


def bind_item(pattern: Pattern, item: Value, scope: Scope, budget: Budget) -> None:
    """Put an item of the template's ``#each`` into the scope of its round.

    A plain name just gets the item. A pattern is turned into instructions once and kept
    for the drawing, because a loop runs the same one for every item.

    Args:
        pattern: What each item goes to.
        item: The item.
        scope: The round's own scope, which this changes.
        budget: The drawing's budget.

    Raises:
        ExprError: If the item is nothing the pattern can take apart, or as an
            expression in it does.

    """
    if isinstance(pattern, str):
        scope[pattern] = item
        return
    drawing = _drawing(budget)
    code = drawing.patterns.get(pattern)
    if code is None:
        code = _Compiler(drawing).compile_pattern(pattern)
        drawing.patterns[pattern] = code
    # Until its turn a name has no value, and hides one from further out.
    for name in names_in(pattern):
        scope[name] = Variable(is_constant=True)
    run_code(code, scope, budget, [UNDEFINED, item])


def start_next(budget: Budget) -> None:
    """Prepare an answer's budget for the next drawing, loop or condition.

    Nothing that was kept for the one before is used again, so that each costs the same
    wherever it stands in the answer: an expression is charged when it is parsed.

    Args:
        budget: The answer's budget, with nothing running on it.

    """
    _drawing(budget).codes.clear()
    forget_state(budget)


def definitions_now(budget: Budget) -> Callable[[str], Definition | None]:
    """Give what ``use_definitions`` was last given.

    Args:
        budget: The drawing's budget.

    Returns:
        What finds a definition by its name; one that finds none when there was nothing.

    """
    return _drawing(budget).names.find


def use_definitions(budget: Budget, find: Callable[[str], Definition | None]) -> None:
    """Give the code that runs next the names that ``{@body}`` lines define.

    Args:
        budget: The drawing's budget.
        find: Finds a definition by its name, or gives None.

    """
    _drawing(budget).names.find = find


@dataclass(eq=False)
class _Drawing:
    """What the evaluator keeps for one drawing.

    Attributes:
        budget: Its budget.
        names: The names any expression of it can see. Some of the global ones charge
            that budget.
        codes: Each expression's instructions, by its source.
        patterns: The same for what an ``#each`` gives its items to.

    """

    budget: Budget
    names: Names
    codes: dict[str, Code] = field(default_factory=dict)
    patterns: dict[Pattern, Code] = field(default_factory=dict)


def _drawing(budget: Budget) -> _Drawing:
    """Give what is kept for a budget's drawing, making it the first time.

    Args:
        budget: The budget.

    Returns:
        The drawing.

    """
    kept = budget._cache.get("drawing")
    if isinstance(kept, _Drawing):
        return kept
    drawing = _Drawing(budget, Names(make_globals(budget)))
    budget._cache["drawing"] = drawing
    return drawing


def _has_variables(node: Function) -> bool:
    """Say whether the parameters of a function are variables and not plain values.

    Args:
        node: The function.

    Returns:
        True for one with statements, for one with a fallback, which may ask for a
        parameter before it has a value, and for one whose expression changes a
        parameter, in a function inside it.

    """
    return (
        isinstance(node.body, Block)
        or node.parameters.has_fallbacks
        or node.changes_parameters
    )


@dataclass
class _Loop:
    """A loop whose instructions are being made.

    Attributes:
        break_depth: How many blocks are open where a ``break`` goes.
        continue_depth: The same for a ``continue``.
        breaks: The jumps of each ``break``, to be filled in.
        continues: Those of each ``continue``.

    """

    break_depth: int
    continue_depth: int
    breaks: list[int] = field(default_factory=list)
    continues: list[int] = field(default_factory=list)


class _Compiler:
    """Turns one syntax tree into instructions.

    Each node adds instructions that end up leaving its one value on the stack. The
    methods that come back to themselves are walks (see ``_walk``).
    """

    def __init__(self, drawing: _Drawing) -> None:
        """Start with no instructions.

        Args:
            drawing: The drawing the expression belongs to.

        """
        self._drawing = drawing
        self._budget = drawing.budget
        self._code: Code = []
        # The nodes begun since the last instruction.
        self._steps = 0
        # The blocks and loops around the statement being read, and the jumps of each
        # `return`.
        self._depth = 0
        self._loops: list[_Loop] = []
        self._returns: list[int] = []

    def compile(self, tree: Node) -> Code:
        """Turn a whole tree into instructions.

        Args:
            tree: The tree.

        Returns:
            The instructions.

        """
        run_walk(self._node(tree))
        return self._code

    def compile_block(self, block: Block) -> Code:
        """Turn the statements of a definition into instructions.

        Args:
            block: The statements. The scope has their names already.

        Returns:
            The instructions, which leave undefined.

        """
        run_walk(self._run_in(block))
        self._emit(_instructions.push(UNDEFINED))
        return self._code

    def compile_pattern(self, pattern: Pattern) -> Code:
        """Turn a pattern of the template into instructions.

        Args:
            pattern: The pattern.

        Returns:
            The instructions. They take the item from the stack.

        """
        run_walk(self._pattern(pattern, _statements.store))
        return self._code

    def _emit(self, instruction: Instruction) -> None:
        """Add an instruction, with the steps of the nodes begun before it.

        Args:
            instruction: The instruction.

        """
        self._code.append((self._steps, instruction))
        self._steps = 0

    def _reserve(self) -> int:
        """Leave room for a jump whose target is not known yet.

        Returns:
            The position to give to ``_fill``.

        """
        self._emit(_instructions.unfilled)
        return len(self._code) - 1

    def _label(self) -> int:
        """Give the position where a jump can go to.

        Steps still to be charged belong to what came before, and not to what runs after
        the jump, so they get an instruction of their own.

        Returns:
            The position of the next instruction.

        """
        if self._steps:
            self._emit(_statements.nothing)
        return len(self._code)

    def _fill(self, position: int, make: Callable[[int], Instruction]) -> None:
        """Put a jump to here into the room left for it.

        Args:
            position: What ``_reserve`` gave.
            make: Makes the jump, given its target.

        """
        steps, _ = self._code[position]
        self._code[position] = (steps, make(len(self._code)))

    def _node(self, node: Node) -> Walk[None, None]:
        """Add the instructions of any node.

        A node counts as one step, added to the next instruction; a binary operator
        counts its own. Those with parts are handed to the method for their kind.

        Args:
            node: The node.

        Raises:
            ExprError: If the node may never run, such as a spread outside a list.

        """
        match node:
            case Spread():
                # Only an array or a call holds one, and both see to it themselves.
                raise ExprError("Spread outside a list", RefusalCode.SYNTAX)
            case Binary():
                yield from self._binary(node)
                return
            case _:
                self._steps += 1
        match node:
            case Literal(value):
                self._emit(_instructions.push(value))
            case Identifier(name):
                self._emit(_instructions.look_up(name, self._drawing.names))
            case TemplateLiteral(texts, values):
                yield from self._template(texts, values)
            case ArrayLiteral(items):
                yield from self._items(items)
                self._emit(_instructions.charge_size(self._budget))
            case ObjectLiteral(properties):
                yield from self._object(properties)
            case Unary():
                yield from self._unary(node)
            case Conditional():
                yield from self._conditional(node)
            case Member() | Call():
                yield from self._chain(node)
            case Group(chain):
                yield from self._chain(chain)
            case Function():
                yield from self._function(node)
            case NewSet(given):
                if given is None:
                    self._emit(_instructions.push(None))
                else:
                    yield self._node(given)
                self._emit(_statements.make_set(self._budget))
            case Assign():
                yield from self._assign(node)
            case Step():
                yield from self._step(node)
            case Delete(target):
                yield from self._target(target)
                self._emit(_statements.delete_property(self._budget))

    def _template(self, texts: list[str], values: list[Node]) -> Walk[None, None]:
        """Add a template literal: each value becomes text as soon as it is known.

        Args:
            texts: The fixed pieces.
            values: The expression between each two.

        """
        for value in values:
            yield self._node(value)
            self._emit(_instructions.convert_to_text(self._budget))
        self._emit(_instructions.join_template(texts, self._budget))

    def _items(self, items: list[Node]) -> Walk[None, None]:
        """Add the items of an array, or the arguments of a call, as one array.

        Args:
            items: The items, which may be spreads.

        """
        self._emit(_instructions.start_list)
        for item in items:
            if isinstance(item, Spread):
                yield self._node(item.value)
                self._emit(_instructions.extend_list(self._budget))
            else:
                yield self._node(item)
                self._emit(_instructions.append_to_list)

    def _object(self, properties: list[tuple[str | None, Node]]) -> Walk[None, None]:
        """Add an object literal.

        The properties are set in the order they are written, so a later one replaces an
        earlier one of the same name, a spread one included.

        Args:
            properties: Each key with its value; no key for a spread.

        """
        self._emit(_instructions.start_object)
        for key, value in properties:
            if key is None:
                yield self._node(value)
                self._emit(_statements.spread_into_object(self._budget))
                continue
            if key in BLOCKED_NAMES:
                # Refused when it runs, not before: `false && {constructor: 1}` is fine.
                self._emit(_instructions.refuse_blocked_key(key))
                return
            yield self._node(value)
            self._emit(_instructions.set_key(key, self._budget))
        self._emit(_instructions.charge_size(self._budget))

    def _unary(self, node: Unary) -> Walk[None, None]:
        """Add ``-a``, ``+a``, ``!a`` or ``typeof a``.

        Args:
            node: The node.

        """
        if node.operator == "typeof" and isinstance(node.operand, Identifier):
            names = self._drawing.names
            self._emit(
                _instructions.type_of_name(node.operand.name, names, self._budget)
            )
            return
        yield self._node(node.operand)
        if node.operator == "typeof":
            self._emit(_instructions.type_of)
        elif node.operator == "!":
            self._emit(_instructions.negate)
        else:
            self._emit(
                _instructions.to_signed(self._budget, is_negative=node.operator == "-")
            )

    def _binary(self, node: Binary) -> Walk[None, None]:
        """Add a binary operator, or a whole chain of them such as ``a + b + c``.

        The tree of a chain is as deep on its left as the chain is long, so that side is
        followed in a loop.

        Args:
            node: The last operator of the chain.

        """
        chain: list[Binary] = []
        first: Node = node
        while isinstance(first, Binary):
            chain.append(first)
            first = first.left
        self._steps += len(chain)
        yield self._node(first)
        for link in reversed(chain):
            stops = _STOPS_AT_LEFT.get(link.operator)
            if stops is None:
                yield self._node(link.right)
                self._emit(_instructions.operate(link.operator, self._budget))
            else:
                jump = self._reserve()
                yield self._node(link.right)
                self._fill(jump, _instructions.keep_or_drop(stops))

    def _conditional(self, node: Conditional) -> Walk[None, None]:
        """Add ``a ? b : c``, of which only one side runs.

        Args:
            node: The node.

        """
        yield self._node(node.condition)
        to_false = self._reserve()
        yield self._node(node.if_true)
        to_end = self._reserve()
        self._fill(to_false, _instructions.jump_if_false)
        yield self._node(node.if_false)
        self._fill(to_end, _instructions.jump)

    def _chain(
        self, node: Member | Call, *, is_called: bool = False
    ) -> Walk[None, None]:
        """Add a chain of property reads and calls, such as ``a.b(c)?.d``.

        A ``?.`` that meets null or undefined ends the whole chain, which is then
        undefined. A chain counts as one node, whatever its length.

        Args:
            node: The last link.
            is_called: Whether it is a property read in parentheses that is called next,
                as in ``(a?.b)()``. It then leaves its owner below the function.

        """
        links: list[Member | Call] = []
        first: Node = node
        while isinstance(first, Member | Call):
            links.append(first)
            first = first.owner if isinstance(first, Member) else first.function
        links.reverse()
        has_owner = (
            isinstance(first, Group)
            and isinstance(first.chain, Member)
            and isinstance(links[0], Call)
        )
        if isinstance(first, Group) and has_owner:
            self._steps += 1
            yield self._chain(first.chain, is_called=True)
        else:
            yield self._node(first)

        # Where to leave the chain, each with how many values the stack then has on it.
        exits: list[tuple[int, int]] = []
        for index, link in enumerate(links):
            if isinstance(link, Member):
                if link.is_optional:
                    exits.append((self._reserve(), 1))
                following = links[index + 1] if index + 1 < len(links) else None
                is_read_to_call = isinstance(following, Call) or (
                    is_called and following is None
                )
                if isinstance(link.key, Literal) and isinstance(link.key.value, str):
                    self._steps += 1
                    self._emit(
                        _instructions.read_named(
                            link.key.value, self._budget, is_called=is_read_to_call
                        )
                    )
                else:
                    yield self._node(link.key)
                    self._emit(
                        _instructions.read_computed(
                            self._budget, is_called=is_read_to_call
                        )
                    )
            else:
                # A property read that is called leaves its owner below the function.
                if (index == 0 and not has_owner) or (
                    index > 0 and isinstance(links[index - 1], Call)
                ):
                    self._emit(_instructions.add_no_owner)
                if link.is_optional:
                    exits.append((self._reserve(), 2))
                yield from self._items(link.arguments)
                self._emit(_instructions.call(self._budget))
        for position, count in exits:
            self._fill(position, _instructions.leave_chain(count, is_called=is_called))

    # ---------- functions ----------

    def _function(self, node: Function) -> Walk[None, None]:
        """Add a function.

        Most functions are plain: names as parameters and one expression as the body.
        They run once per item of a list, so they get the shorter of two instructions,
        which puts the arguments under their names. All others take their arguments
        apart with instructions of their own. With statements or a fallback the
        parameters are variables, which have no value until their turn: a fallback that
        asks for a later one is refused, as in JavaScript. They are variables, too, when
        a function inside an expression changes one. Both ways cost the same steps.

        Args:
            node: The function.

        """
        parameters, body = node.parameters, node.body
        inner = _Compiler(self._drawing)
        is_plain = (
            not node.changes_parameters
            and parameters.rest is None
            and all(
                isinstance(item.target, str) and item.fallback is None
                for item in parameters.items
            )
        )
        if is_plain and not isinstance(body, Block):
            yield inner._node(body)
            self._emit(
                _instructions.make_function(
                    parameters.names, inner._code, self._drawing.names, self._budget
                )
            )
            return

        yield inner._function_code(node)
        names = len(parameters.names) + (0 if node.name is None else 1)
        variables: list[Declared] = []
        if isinstance(body, Block):
            names += len(body.names)
        if _has_variables(node):
            variables = [Declared(name, is_constant=False) for name in parameters.names]
        plan = _statements.FunctionPlan(node.name, variables, names, inner._code)
        self._emit(
            _statements.make_long_function(plan, self._drawing.names, self._budget)
        )

    def _function_code(self, node: Function) -> Walk[None, None]:
        """Add what a function does with the array of its arguments.

        The parameters are filled from left to right, then the rest, then the body runs.
        The body's variables usually stand beside the parameters, which saves a scope
        for every call. Only when a fallback holds a function do they get a scope of
        their own: that function would otherwise see the body's variables, which
        JavaScript hides from it. A body in braces gives undefined unless it returns
        something.

        Args:
            node: The function.

        """
        body, parameters = node.body, node.parameters
        store = _statements.initialize if _has_variables(node) else _statements.store
        for index, item in enumerate(parameters.items):
            self._emit(_statements.pick_item(index))
            yield from self._element(item, store)
        if parameters.rest is not None:
            count = len(parameters.items)
            self._emit(_statements.pick_rest(count, self._budget))
            yield self._pattern(parameters.rest, store)
        if not isinstance(body, Block):
            yield self._node(body)
            return
        if parameters.has_functions:
            # A function in a fallback must not see the body's variables.
            self._open(body.names)
        else:
            self._emit(_statements.declare_here(body.names))
        yield from self._run_in(body)
        self._emit(_instructions.push(UNDEFINED))
        for position in self._returns:
            self._fill(position, _instructions.jump)

    def _element(
        self, element: Element, store: Callable[[str], Instruction]
    ) -> Walk[None, None]:
        """Add what gives a value on the stack to one place of a pattern.

        Args:
            element: The place.
            store: Makes the instruction that keeps the value of a name.

        """
        if element.fallback is not None:
            jump = self._reserve()
            yield self._node(element.fallback)
            self._fill(jump, _statements.jump_if_given)
        yield self._pattern(element.target, store)

    def _pattern(
        self, pattern: Pattern, store: Callable[[str], Instruction]
    ) -> Walk[None, None]:
        """Add what gives a value on the stack to a name, or takes it apart.

        A list pattern reads an iterator, item by item, and no further than it needs,
        which a drawing can notice when it reads on afterwards. The value itself leaves
        the stack at the end.

        Each place in a pattern counts as a step, and so does each hole: a function with
        a million of them could be called a million times.

        Args:
            pattern: The pattern.
            store: Makes the instruction that keeps the value of a name.

        """
        match pattern:
            case str():
                self._emit(store(pattern))
                return
            case ObjectPattern(properties):
                self._emit(_statements.require_properties)
                for name, element in properties:
                    self._emit(_statements.pick_property(name, self._budget))
                    self._steps += 1
                    yield from self._element(element, store)
            case ListPattern(items, rest):
                self._emit(_statements.start_items(self._budget))
                for item in items:
                    # A hole uses up an item, too.
                    self._emit(_statements.take_item(self._budget))
                    if item is None:
                        self._steps += 1
                        self._emit(_statements.drop)
                        continue
                    self._steps += 1
                    yield from self._element(item, store)
                if rest is not None:
                    self._emit(_statements.take_rest(self._budget))
                    yield self._pattern(rest, store)
        self._emit(_statements.drop)

    # ---------- changes ----------

    def _target(self, target: Member) -> Walk[None, None]:
        """Add the owner and the key of a property that is changed.

        Args:
            target: The property.

        """
        yield self._node(target.owner)
        yield self._node(target.key)
        self._emit(_statements.charge_key(self._budget))

    def _assign(self, node: Assign) -> Walk[None, None]:
        """Add ``a = b`` or ``a += b``.

        The order is JavaScript's: the owner and the key of a property first, then its
        old value for ``a += b``, then the new value. A plain ``=`` doesn't read the old
        value, so it also works for a property that isn't there yet. The value stays on
        the stack, as that of the whole expression.

        Args:
            node: The node.

        """
        target, names = node.target, self._drawing.names
        if isinstance(target, Member):
            yield from self._target(target)
        if node.operator:
            self._emit(
                _statements.read_target
                if isinstance(target, Member)
                else _instructions.look_up(target.name, names)
            )
        yield self._node(node.value)
        if node.operator:
            self._emit(_instructions.operate(node.operator, self._budget))
        self._emit(
            _statements.assign_property(self._budget)
            if isinstance(target, Member)
            else _statements.assign_name(target.name, names)
        )

    def _step(self, node: Step) -> Walk[None, None]:
        """Add ``a++`` or the like.

        Reading, adding and setting are one instruction here and not three, because
        every round of an ordinary loop does it.

        Args:
            node: The node.

        """
        target, is_prefix = node.target, node.is_prefix
        if isinstance(target, Member):
            yield from self._target(target)
            self._emit(
                _statements.step_property(node.by, self._budget, is_prefix=is_prefix)
            )
        else:
            self._emit(
                _statements.step_name(
                    target.name,
                    node.by,
                    self._drawing.names,
                    self._budget,
                    is_prefix=is_prefix,
                )
            )

    # ---------- statements ----------

    def _run_in(self, block: Block) -> Walk[None, None]:
        """Add the statements of a block whose scope has its variables already.

        Args:
            block: The block. Its functions come first.

        """
        for name, function in block.functions:
            yield self._node(function)
            self._emit(_statements.initialize(name))
        for statement in block.body:
            yield self._statement(statement)

    def _statement(self, statement: Statement) -> Walk[None, None]:
        """Add one statement, which leaves the stack as it was.

        Each one counts as a step, and so does every round of a loop, so that none can
        go on without end.

        Args:
            statement: The statement.

        """
        self._steps += 1
        match statement:
            case Block(names):
                self._open(names)
                yield from self._run_in(statement)
                self._close(names)
            case Declaration(parts):
                for pattern, value in parts:
                    if value is None:
                        self._emit(_instructions.push(UNDEFINED))
                    else:
                        yield self._node(value)
                    yield self._pattern(pattern, _statements.initialize)
            case Do(expressions):
                yield from self._do(expressions)
            case If():
                yield from self._if(statement)
            case For():
                yield from self._for(statement)
            case ForOf():
                yield from self._for_of(statement)
            case Return(value):
                if value is None:
                    self._emit(_instructions.push(UNDEFINED))
                else:
                    yield self._node(value)
                self._returns.append(self._reserve())
            case LeaveRound(is_break):
                loop = self._loops[-1]
                depth = loop.break_depth if is_break else loop.continue_depth
                if self._depth > depth:
                    self._emit(_statements.close_scopes(self._depth - depth))
                jumps = loop.breaks if is_break else loop.continues
                jumps.append(self._reserve())

    def _open(self, names: list[Declared]) -> None:
        """Add the start of a block, if it needs a scope of its own.

        Args:
            names: What it defines.

        """
        if names:
            self._emit(_statements.open_scope(names, self._budget))
            self._depth += 1

    def _close(self, names: list[Declared]) -> None:
        """Add the end of a block that ``_open`` began.

        Args:
            names: What it defines.

        """
        if names:
            self._emit(_statements.close_scopes(1))
            self._depth -= 1

    def _do(self, expressions: list[Node]) -> Walk[None, None]:
        """Add expressions whose values nobody needs.

        Args:
            expressions: Them.

        """
        for expression in expressions:
            yield self._node(expression)
            self._emit(_statements.drop)

    def _if(self, statement: If) -> Walk[None, None]:
        """Add ``if (a) … else …``.

        Where to jump is known only once the statement to skip has been added, so room
        is left for the jump and filled in afterwards.

        Args:
            statement: The statement.

        """
        yield self._node(statement.condition)
        to_false = self._reserve()
        yield self._statement(statement.if_true)
        self._label()
        if statement.if_false is None:
            self._fill(to_false, _instructions.jump_if_false)
            return
        to_end = self._reserve()
        self._fill(to_false, _instructions.jump_if_false)
        yield self._statement(statement.if_false)
        self._label()
        self._fill(to_end, _instructions.jump)

    def _for(self, statement: For) -> Walk[None, None]:
        """Add a ``for`` with a test, or a ``while``.

        JavaScript gives every round variables of its own, so that a function made in
        one round keeps the values of that round. Copying them costs time, so it is done
        only when the loop holds a function: once before the first round, for a function
        in the loop's head, and then after each round, before the update changes them.

        Args:
            statement: The statement.

        """
        names = statement.names
        self._open(names)
        if statement.start is not None:
            yield self._statement(statement.start)
        is_renewed = statement.has_functions and bool(names)
        if is_renewed:
            # The first round, too: a function in the loop's head has its own.
            self._emit(_statements.renew_scope(names, self._budget))
        start = self._label()
        self._steps += 1
        loop = _Loop(self._depth, self._depth)
        if statement.test is not None:
            yield self._node(statement.test)
            to_end = self._reserve()
        self._loops.append(loop)
        yield self._statement(statement.body)
        self._loops.pop()
        self._label()
        for position in loop.continues:
            self._fill(position, _instructions.jump)
        if is_renewed:
            self._emit(_statements.renew_scope(names, self._budget))
        yield from self._do(statement.update)
        self._emit(_instructions.jump(start))
        if statement.test is not None:
            self._fill(to_end, _instructions.jump_if_false)
        for position in loop.breaks:
            self._fill(position, _instructions.jump)
        self._close(names)

    def _for_of(self, statement: ForOf) -> Walk[None, None]:
        """Add ``for (const a of b) …``.

        The list is worked out with the loop's names already known but without a value,
        so ``for (const x of x)`` is refused as in JavaScript and doesn't read an ``x``
        from further out. The items come from an iterator, one at a time: a list that
        grows during the loop is read to its new end. Each round has a scope of its own.

        Args:
            statement: The statement.

        """
        # The list can't see a variable of that name from further out.
        self._open(statement.names)
        yield self._node(statement.items)
        self._close(statement.names)
        self._emit(_statements.start_items(self._budget))
        start = self._reserve()
        self._steps += 1
        loop = _Loop(self._depth, self._depth + (1 if statement.names else 0))
        self._open(statement.names)
        yield self._pattern(statement.pattern, _statements.initialize)
        self._loops.append(loop)
        yield self._statement(statement.body)
        self._loops.pop()
        self._label()
        for position in loop.continues:
            self._fill(position, _instructions.jump)
        self._close(statement.names)
        self._emit(_instructions.jump(start))
        self._fill(start, lambda target: _statements.next_item(target, self._budget))
        for position in loop.breaks:
            self._fill(position, _instructions.jump)
        self._emit(_statements.drop)
