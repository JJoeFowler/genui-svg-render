"""Builds the syntax tree of an expression from its tokens.

It is a recursive descent parser: each method reads one level of JavaScript's grammar
and asks the next tighter level for its operands. Where a method can come back to itself
it is a walk (see ``_walk``), so how deeply an expression may be nested depends only on
the limit here and not on Python's call stack.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from genui_svg_render._budget import Budget, spend
from genui_svg_render._errors import ExprError, RefusalCode
from genui_svg_render._numbers import number_to_text
from genui_svg_render._tokens import (
    MAX_NESTING,
    End,
    Mark,
    Name,
    Number,
    Template,
    Text,
    Token,
    can_name_value,
    tokenize,
)
from genui_svg_render._walk import Walk, run_walk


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
        properties: Each key with its value.

    """

    properties: list[tuple[str, Node]]


@dataclass(frozen=True, slots=True, eq=False)
class Spread:
    """``...a``, which only an array or a call can hold.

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
class Arrow:
    """``(a, b) => c``.

    Attributes:
        parameters: The names of what it is given.
        body: What it gives back.

    """

    parameters: list[str]
    body: Node


@dataclass(frozen=True, slots=True, eq=False)
class Group:
    """An optional chain in parentheses, which end it: ``(a?.b).c``.

    With ``a`` null, ``a?.b.c`` is undefined, while this reads ``c`` of undefined.
    Parentheses change nothing around any other expression, so those are not kept.

    Attributes:
        chain: The chain.

    """

    chain: Member | Call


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
    | Arrow
    | Group
)

# Operators by how tightly they bind, as in JavaScript: 1 + 2 * 3 is 1 + (2 * 3). The
# gaps are JavaScript's bit operators, which drawings do not use.
_PRECEDENCE = {
    "??": 1,
    "||": 2,
    "&&": 3,
    "==": 6,
    "!=": 6,
    "===": 6,
    "!==": 6,
    "<": 7,
    ">": 7,
    "<=": 7,
    ">=": 7,
    "+": 9,
    "-": 9,
    "*": 10,
    "/": 10,
    "%": 10,
    "**": 11,
}

_NAMED_VALUES: dict[str, bool | None] = {"true": True, "false": False, "null": None}


def _is_unary_operator(token: Token) -> bool:
    """Say whether a token is an operator that stands before its one operand.

    Args:
        token: The token.

    Returns:
        Whether it is.

    """
    if isinstance(token, Mark):
        return token.value in ("-", "+", "!")
    return isinstance(token, Name) and token.value == "typeof"


def _is_optional(chain: Member | Call) -> bool:
    """Say whether a chain has a ``?.`` in it.

    Args:
        chain: Its last link.

    Returns:
        Whether it has.

    """
    link: Node = chain
    while isinstance(link, Member | Call):
        if link.is_optional:
            return True
        link = link.owner if isinstance(link, Member) else link.function
    return False


def _syntax_error(message: str) -> ExprError:
    """Make the error for a source that is not in the supported language.

    Args:
        message: What is wrong.

    Returns:
        The error, to be raised.

    """
    return ExprError(message, RefusalCode.SYNTAX)


def parse(source: str, budget: Budget) -> Node:
    """Build the syntax tree of an expression.

    Args:
        source: The expression, as UTF-16 units.
        budget: The drawing's budget, charged for the source's length, and again for
            each ``${…}`` in it, which is read once more on its own.

    Returns:
        The tree.

    Raises:
        ExprError: If the source is not one whole expression of the supported language,
            is nested too deeply, or costs too much.

    """
    return run_walk(_parse_source(source, budget, _Nesting()))


@dataclass
class _Nesting:
    """How deeply the part being parsed is nested, template literals included.

    Attributes:
        depth: The levels open now.

    """

    depth: int = 0

    def enter(self) -> None:
        """Go one level deeper.

        Raises:
            ExprError: If that is too deep.

        """
        self.depth += 1
        if self.depth > MAX_NESTING:
            raise ExprError("The expression is nested too deeply", RefusalCode.TOO_DEEP)

    def leave(self) -> None:
        """Come back one level."""
        self.depth -= 1


def _parse_source(source: str, budget: Budget, nesting: _Nesting) -> Walk[Node, Node]:
    """Parse one source, the whole one or that of a ``${…}``.

    Args:
        source: The source.
        budget: The drawing's budget.
        nesting: How deep it is, shared by the sources inside each other.

    Returns:
        The tree.

    Raises:
        ExprError: As ``parse`` does.

    """
    spend(budget, len(source))
    nesting.enter()
    parser = _Parser(tokenize(source), budget, nesting)
    tree = yield parser.expression()
    if not isinstance(parser.peek(), End):
        raise _syntax_error("Unexpected text after the expression")
    nesting.leave()
    return tree


@dataclass
class _Parser:
    """Reads the tokens of one source.

    Attributes:
        tokens: The tokens.
        budget: The drawing's budget.
        nesting: How deep the source is.

    """

    tokens: list[Token]
    budget: Budget
    nesting: _Nesting
    _position: int = field(default=0, init=False)
    # The operations written in parentheses.
    _in_parentheses: set[Binary] = field(default_factory=set, init=False)

    def peek(self, offset: int = 0) -> Token:
        """Look at a token without reading it.

        Args:
            offset: How many places ahead.

        Returns:
            The token; past the last one, ``End``.

        """
        position = self._position + offset
        return self.tokens[position] if position < len(self.tokens) else End()

    def _next(self) -> Token:
        """Read the next token.

        Returns:
            The token, or ``End`` past the last one.

        """
        token = self.peek()
        self._position += 1
        return token

    def _is_mark(self, mark: str, offset: int = 0) -> bool:
        """Say whether a token ahead is this operator or bracket.

        Args:
            mark: The operator or bracket.
            offset: How many places ahead; 0 is the next token.

        Returns:
            Whether it is; false for a text with the same characters.

        """
        token = self.peek(offset)
        return isinstance(token, Mark) and token.value == mark

    def _skip(self, mark: str) -> bool:
        """Read this operator or bracket if it comes next, and say whether it did.

        Args:
            mark: The operator or bracket.

        Returns:
            Whether it came next. When it did not, nothing is read.

        """
        if not self._is_mark(mark):
            return False
        self._position += 1
        return True

    def _expect(self, mark: str) -> None:
        """Read this operator or bracket.

        Args:
            mark: The one that must come next.

        Raises:
            ExprError: If something else does.

        """
        if not self._skip(mark):
            raise _syntax_error(f"Expected {mark}")

    def expression(self) -> Walk[Node, Node]:
        """Read any expression: an arrow function, or a ternary and all below it.

        Returns:
            The tree of the longest expression that starts at the next token.

        Raises:
            ExprError: If no expression starts there, it is nested too deeply, or it has
                a part that is not supported, such as a function body in braces.

        """
        self.nesting.enter()
        parameters = self._arrow_parameters()
        if parameters is None:
            tree = yield from self._ternary()
        else:
            if not all(map(can_name_value, parameters)):
                raise _syntax_error("A parameter has a reserved name")
            # Braces hold statements. Read as an object, `x => {x}` would give one where
            # JavaScript gives undefined.
            if self._is_mark("{"):
                raise _syntax_error("A function body in braces is not supported")
            tree = Arrow(parameters, (yield self.expression()))
        self.nesting.leave()
        return tree

    def _arrow_parameters(self) -> list[str] | None:
        """Read ``x =>`` or ``(a, b) =>``.

        Returns:
            The names, or None with nothing read when no arrow function comes next:
            ``(a, b)`` is only one when ``=>`` follows.

        """
        first = self.peek()
        if isinstance(first, Name) and self._is_mark("=>", 1):
            self._position += 2
            return [first.value]
        start = self._position
        if not self._skip("("):
            return None
        names: list[str] = []
        while not self._skip(")"):
            token = self._next()
            if isinstance(token, Name) and (self._skip(",") or self._is_mark(")")):
                names.append(token.value)
            else:
                self._position = start
                return None
        if self._skip("=>"):
            return names
        self._position = start
        return None

    def _ternary(self) -> Walk[Node, Node]:
        """Read ``a ? b : c``, or just ``a``.

        Returns:
            The tree.

        """
        condition = yield self._binary(0)
        if not self._skip("?"):
            return condition
        if_true = yield self.expression()
        self._expect(":")
        return Conditional(condition, if_true, (yield self.expression()))

    def _binary(self, loosest: int) -> Walk[Node, Node]:
        """Read a chain of binary operators by precedence climbing.

        Args:
            loosest: The precedence of the loosest operator to take here; a looser one
                is left for a caller further out.

        Returns:
            The tree.

        Raises:
            ExprError: If it has ``-a ** b`` or ``a ?? b || c``, which JavaScript
                refuses without parentheses.

        """
        starts_with_sign = _is_unary_operator(self.peek())
        left = yield self._unary()
        while True:
            token = self.peek()
            precedence = (
                _PRECEDENCE.get(token.value, -1) if isinstance(token, Mark) else -1
            )
            if not isinstance(token, Mark) or precedence < max(loosest, 1):
                return left
            # JavaScript can't tell which of `(-a) ** b` and `-(a ** b)` is meant.
            if token.value == "**" and starts_with_sign and isinstance(left, Unary):
                raise _syntax_error("A sign before ** needs parentheses")
            self._position += 1
            # a ** b ** c is a ** (b ** c); the others group from the left.
            is_right_first = token.value == "**"
            right = yield self._binary(precedence + (0 if is_right_first else 1))
            # The same goes for `??` beside `&&` or `||`.
            if token.value == "??" and (
                self._is_bare_logic(left) or self._is_bare_logic(right)
            ):
                raise _syntax_error("?? with && or || needs parentheses")
            left = Binary(token.value, left, right)

    def _is_bare_logic(self, tree: Node) -> bool:
        """Say whether a tree is an ``&&`` or ``||`` with no parentheses around it.

        Args:
            tree: The tree.

        Returns:
            Whether it is.

        """
        return (
            isinstance(tree, Binary)
            and tree.operator in ("&&", "||")
            and tree not in self._in_parentheses
        )

    def _unary(self) -> Walk[Node, Node]:
        """Read ``-a``, ``+a``, ``!a``, ``typeof a``, or an expression without one.

        Returns:
            The tree.

        """
        self.nesting.enter()
        token = self.peek()
        tree: Node
        if isinstance(token, Mark | Name) and _is_unary_operator(token):
            self._position += 1
            tree = Unary(token.value, (yield self._unary()))
        else:
            start = yield from self._primary()
            tree = yield from self._postfix(start)
        self.nesting.leave()
        return tree

    def _list(self, closing: str) -> Walk[Node, list[Node]]:
        """Read the items of an array or the arguments of a call.

        Args:
            closing: The bracket that ends them, which is read too.

        Returns:
            Them; each may be a spread.

        Raises:
            ExprError: If something other than a comma or ``closing`` follows an item.

        """
        items: list[Node] = []
        while not self._skip(closing):
            if self._skip("..."):
                items.append(Spread((yield self.expression())))
            else:
                items.append((yield self.expression()))
            if not self._skip(",") and not self._is_mark(closing):
                raise _syntax_error(f"Expected , or {closing}")
        return items

    def _postfix(self, start: Node) -> Walk[Node, Node]:
        """Read the property reads and calls after an expression, as many as follow.

        Args:
            start: The expression.

        Returns:
            One chain, such as ``x.map(f).join(",")``.

        Raises:
            ExprError: If no name follows a dot, or a bracket never closes.

        """
        tree = start
        while True:
            is_optional = self._skip("?.")
            has_dot = is_optional or self._skip(".")
            # Only a `?.` can have a bracket after it.
            if has_dot and not is_optional and not isinstance(self.peek(), Name):
                raise _syntax_error("Expected a property name")
            if self._skip("("):
                arguments = yield from self._list(")")
                tree = Call(tree, arguments, is_optional)
            elif self._skip("["):
                key = yield self.expression()
                self._expect("]")
                tree = Member(tree, key, is_optional)
            elif has_dot:
                name = self._next()
                if not isinstance(name, Name):
                    raise _syntax_error("Expected a property name")
                tree = Member(tree, Literal(name.value), is_optional)
            else:
                return tree

    def _primary(self) -> Walk[Node, Node]:
        """Read the smallest whole expression: a literal, a name or a bracketed one.

        Returns:
            The tree.

        Raises:
            ExprError: If the next token starts no expression, or is a reserved word.

        """
        token = self._next()
        match token:
            case Number(value) | Text(value):
                return Literal(value)
            case Name(name):
                if name in _NAMED_VALUES:
                    return Literal(_NAMED_VALUES[name])
                if not can_name_value(name):
                    raise _syntax_error(f"Unexpected word {name}")
                return Identifier(name)
            case Template(texts, sources):
                values: list[Node] = []
                for source in sources:
                    values.append(
                        (yield _parse_source(source, self.budget, self.nesting))
                    )
                return TemplateLiteral(texts, values)
            case Mark("("):
                tree = yield self.expression()
                self._expect(")")
                if isinstance(tree, Binary):
                    self._in_parentheses.add(tree)
                if isinstance(tree, Member | Call) and _is_optional(tree):
                    return Group(tree)
                return tree
            case Mark("["):
                return ArrayLiteral((yield from self._list("]")))
            case Mark("{"):
                return (yield from self._object())
            case Mark(mark):
                raise _syntax_error(f"Unexpected {mark}")
            case End():
                raise _syntax_error("Unexpected end of expression")

    def _object(self) -> Walk[Node, Node]:
        """Read an object literal after its ``{``; ``{length}`` is ``{length: length}``.

        Only a name that can have a value may stand without one.

        Returns:
            The tree.

        Raises:
            ExprError: If a key is not a name, text or number, or has no value and needs
                one.

        """
        properties: list[tuple[str, Node]] = []
        while not self._skip("}"):
            key = self._next()
            match key:
                case Number(number):
                    name = number_to_text(number)
                case Name(value) | Text(value):
                    name = value
                case _:
                    raise _syntax_error("Bad object key")
            if self._skip(":"):
                properties.append((name, (yield self.expression())))
            elif isinstance(key, Name) and can_name_value(name):
                properties.append((name, Identifier(name)))
            else:
                raise _syntax_error("Expected :")
            if not self._skip(",") and not self._is_mark("}"):
                raise _syntax_error("Expected , or }")
        return ObjectLiteral(properties)
