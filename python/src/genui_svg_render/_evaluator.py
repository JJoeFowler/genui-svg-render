"""Runs expressions, the last of three steps (see ``_tokens``).

The TypeScript package walks the syntax tree by recursion. Python allows far fewer calls
inside each other, so here a tree first becomes a flat list of instructions that work on
a stack of values, as Python's own code does. Only a call of one of the drawing's arrow
functions runs inside another run.

What an expression can reach is a list of what is allowed: the names it is given, a few
global names and their own properties, and the methods in ``_methods``.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from genui_svg_render import _instructions
from genui_svg_render._budget import (
    Budget,
)
from genui_svg_render._builtins import make_globals
from genui_svg_render._errors import ExprError, RefusalCode
from genui_svg_render._instructions import Code, Instruction, Scope, run_code
from genui_svg_render._parser import (
    ArrayLiteral,
    Arrow,
    Binary,
    Call,
    Conditional,
    Group,
    Identifier,
    Literal,
    Member,
    Node,
    ObjectLiteral,
    Spread,
    TemplateLiteral,
    Unary,
    parse,
)
from genui_svg_render._properties import BLOCKED_NAMES
from genui_svg_render._values import (
    UNDEFINED,
    Value,
    is_true,
)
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


@dataclass(eq=False)
class _Drawing:
    """What the evaluator keeps for one drawing.

    Attributes:
        budget: Its budget.
        names: The global names, some of which charge that budget.
        codes: Each expression's instructions, by its source.

    """

    budget: Budget
    names: dict[str, Value]
    codes: dict[str, Code]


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
    drawing = _Drawing(budget, make_globals(budget), {})
    budget._cache["drawing"] = drawing
    return drawing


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

    def compile(self, tree: Node) -> Code:
        """Turn a whole tree into instructions.

        Args:
            tree: The tree.

        Returns:
            The instructions.

        """
        run_walk(self._node(tree))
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
            case Arrow(parameters, body):
                inner = _Compiler(self._drawing)
                yield inner._node(body)
                self._emit(
                    _instructions.make_function(parameters, inner._code, self._budget)
                )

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

    def _object(self, properties: list[tuple[str, Node]]) -> Walk[None, None]:
        """Add an object literal.

        Args:
            properties: Each key with its value.

        """
        self._emit(_instructions.start_object)
        for key, value in properties:
            if key in BLOCKED_NAMES:
                # Refused when it runs, not before: `false && {constructor: 1}` is fine.
                self._emit(_instructions.refuse_key(key))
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
