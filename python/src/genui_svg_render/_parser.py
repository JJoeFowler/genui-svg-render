"""Builds the syntax tree of an expression from its tokens.

It is a recursive descent parser: each method reads one level of JavaScript's grammar
and asks the next tighter level for its operands. Where a method can come back to itself
it is a walk (see ``_walk``), so how deeply an expression may be nested depends only on
the limit here and not on Python's call stack.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from itertools import chain
from typing import cast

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
    Tokens,
    can_name_value,
    tokenize,
)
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
    Parameters,
    Pattern,
    Return,
    Spread,
    Statement,
    Step,
    TemplateLiteral,
    Unary,
    has_fallback,
    is_optional_chain,
    names_in,
)
from genui_svg_render._walk import Walk, run_walk

# Operators by how tightly they bind, as in JavaScript: 1 + 2 * 3 is 1 + (2 * 3). The
# gap is where JavaScript has the shifts, which drawings do not use.
_PRECEDENCE = {
    "??": 1,
    "||": 2,
    "&&": 3,
    "|": 4,
    "^": 5,
    "&": 6,
    "==": 7,
    "!=": 7,
    "===": 7,
    "!==": 7,
    "<": 8,
    ">": 8,
    "<=": 8,
    ">=": 8,
    "+": 10,
    "-": 10,
    "*": 11,
    "/": 11,
    "%": 11,
    "**": 12,
}

# The signs that give a variable a value, each with its operator, if any.
_ASSIGNMENTS = {
    "=": "",
    "+=": "+",
    "-=": "-",
    "*=": "*",
    "/=": "/",
    "%=": "%",
    "**=": "**",
}

# What shows that an expression in a template literal has a function in it.
_HAS_FUNCTION = re.compile("=>|function")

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


def _syntax_error(message: str) -> ExprError:
    """Make the error for a source that is not in the supported language.

    Args:
        message: What is wrong.

    Returns:
        The error, to be raised.

    """
    return ExprError(message, RefusalCode.SYNTAX)


def _property_name(token: Token) -> str:
    """Give the name of a property in an object literal or pattern.

    Args:
        token: Its key.

    Returns:
        The name, a number written as JavaScript writes it.

    Raises:
        ExprError: If the key is not a name, text or number.

    """
    match token:
        case Number(number):
            return number_to_text(number)
        case Name(value) | Text(value):
            return value
        case _:
            raise _syntax_error("Expected a property name")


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
    return run_walk(_parse_source(source, budget, _Nesting(), is_in_body=False))


def parse_definition(source: str, budget: Budget) -> Block:
    """Read a ``{@body}`` line: ``const``, ``let`` or function declarations.

    Args:
        source: What follows the word ``@body``, as UTF-16 units.
        budget: What reading it is charged to.

    Returns:
        A block that defines the names.

    Raises:
        ExprError: As ``parse`` does, or if there is any other statement, or none.

    """
    parser = _start(source, budget, _Nesting())
    block = _run(parser.block_until_end())
    parser.require_end()
    if not block.names or not all(
        isinstance(statement, Declaration) for statement in block.body
    ):
        raise _syntax_error("Expected a const and its value")
    return block


def parse_pattern(source: str, budget: Budget) -> Pattern:
    """Read what a loop of the template gives each item to.

    Args:
        source: A name, or a pattern such as ``{x, y}``, as UTF-16 units.
        budget: What reading it is charged to.

    Returns:
        The pattern.

    Raises:
        ExprError: As ``parse`` does.

    """
    parser = _start(source, budget, _Nesting())
    pattern = _run(parser.pattern())
    parser.require_end()
    return pattern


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


@dataclass
class _Changes:
    """Which variables the source read so far changes, by ``=``, ``+=`` and the like.

    An arrow function asks it whether its body changed one of its parameters: it
    remembers the count before the body, and looks whether the name was changed after
    that. So the answer takes one look for each parameter, however long the body is and
    however many functions are inside each other.

    Attributes:
        count: How many changes were read.
        last: For each name, which of those was the last one of it, from 1.

    """

    count: int = 0
    last: dict[str, int] = field(default_factory=dict)

    def note(self, name: str) -> None:
        """Note a change.

        Args:
            name: The variable's name.

        """
        self.count += 1
        self.last[name] = self.count

    def has_any(self, names: Iterable[str], before: int) -> bool:
        """Say whether one of some names was changed since a moment.

        Args:
            names: The names.
            before: What ``count`` was at that moment.

        Returns:
            Whether one was.

        """
        return any(self.last.get(name, 0) > before for name in names)


def _run[Result](walk: Walk[Node, Result]) -> Result:
    """Run a walk that ends with something other than a node.

    Args:
        walk: The walk.

    Returns:
        What it ends with.

    """
    # What run_walk returns comes from this walk; only the ones inside give nodes.
    return cast(Result, run_walk(cast(Walk[Node, Node], walk)))


def _apart[Result](walk: Walk[Node, Result]) -> Walk[Node, Result]:
    """Let ``run_walk`` run a walk on its own, so that nesting adds no Python calls.

    A walk may hand over only walks that end with a node, and one for a statement or a
    pattern ends with something else.

    Args:
        walk: The walk.

    Returns:
        What it ends with.

    """
    # The result comes straight back here, and nothing else sees it.
    return cast(Result, (yield cast(Walk[Node, Node], walk)))


def _start(
    source: str, budget: Budget, nesting: _Nesting, changes: _Changes | None = None
) -> _Parser:
    """Make the parser of one source.

    Args:
        source: The source.
        budget: The drawing's budget, charged for its length.
        nesting: How deep it is, shared by the sources inside each other. It goes one
            level deeper.
        changes: Where to note the variables it changes, when a source around it has
            one.

    Returns:
        The parser.

    Raises:
        ExprError: As ``parse`` does.

    """
    spend(budget, len(source))
    nesting.enter()
    return _Parser(tokenize(source), budget, nesting, changes or _Changes())


def _parse_source(
    source: str,
    budget: Budget,
    nesting: _Nesting,
    *,
    is_in_body: bool,
    changes: _Changes | None = None,
) -> Walk[Node, Node]:
    """Parse one expression, a whole source or that of a ``${…}``.

    Args:
        source: The source.
        budget: The drawing's budget.
        nesting: How deep it is.
        is_in_body: Whether it stands in the braces of a function.
        changes: As for ``_start``. Only the ``${…}`` of a template literal is given
            one.

    Returns:
        The tree.

    Raises:
        ExprError: As ``parse`` does.

    """
    parser = _start(source, budget, nesting, changes)
    parser.is_in_body = is_in_body
    tree = yield parser.expression()
    parser.require_end()
    nesting.leave()
    return tree


def _distinct(names: list[Declared], taken: Iterable[str] = ()) -> list[Declared]:
    """Refuse names that are defined twice, as JavaScript does.

    Args:
        names: What a block or loop defines.
        taken: Names it may not define either.

    Returns:
        The same names.

    Raises:
        ExprError: If one is there twice.

    """
    seen = set(taken)
    for declared in names:
        if declared.name in seen:
            raise _syntax_error(f"{declared.name} is defined twice")
        seen.add(declared.name)
    return names


@dataclass
class _Parser:
    """Reads the tokens of one source.

    Attributes:
        tokens: The tokens.
        budget: The drawing's budget.
        nesting: How deep the source is.
        changes: The variables it changes, shared with the template literals in it.
        is_in_body: Whether what is read stands in the braces of a function. Only there
            may it change something: a picture's own expressions have no order to rely
            on.

    """

    tokens: Tokens
    budget: Budget
    nesting: _Nesting
    changes: _Changes
    is_in_body: bool = field(default=False, init=False)
    _position: int = field(default=0, init=False)
    # The operations written in parentheses.
    _in_parentheses: set[Binary] = field(default_factory=set, init=False)
    # Where each bracket closes, by where it opens; None until it is needed.
    _closings: dict[int, int] | None = field(default=None, init=False)
    # How many loops of the function being read are around the statement.
    _loops: int = field(default=0, init=False)
    # How many functions have been read so far.
    _function_count: int = field(default=0, init=False)
    # What the block being read defines, and the functions among that.
    _declared: list[Declared] = field(default_factory=list, init=False)
    _functions: list[tuple[str, Function]] = field(default_factory=list, init=False)

    def require_end(self) -> None:
        """Check that everything was read, so that ``a b`` is not read as ``a``.

        Raises:
            ExprError: If something is left.

        """
        if not self._is_at_end():
            raise _syntax_error("Unexpected text after the expression")

    def _is_at_end(self) -> bool:
        """Say whether every token has been read.

        Returns:
            Whether the next one is the ``End``.

        """
        return isinstance(self.peek(), End)

    def peek(self, offset: int = 0) -> Token:
        """Look at a token without reading it.

        Args:
            offset: How many places ahead.

        Returns:
            The token; past the last one, ``End``.

        """
        position = self._position + offset
        items = self.tokens.items
        return items[position] if position < len(items) else End()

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

    def _is_word(self, word: str) -> bool:
        """Say whether the next token is this word.

        Args:
            word: A word of the language, such as ``const``.

        Returns:
            Whether it is; false for a text that says the same.

        """
        token = self.peek()
        return isinstance(token, Name) and token.value == word

    def _starts_line(self) -> bool:
        """Say whether a line ended before the next token.

        Returns:
            Whether one did.

        """
        return self._position in self.tokens.line_starts

    def expression(self) -> Walk[Node, Node]:
        """Read any expression: an arrow function, or a ternary and all below it.

        Inside a function's braces it can be an assignment as well.

        Returns:
            The tree of the longest expression that starts at the next token.

        Raises:
            ExprError: If no expression starts there, it is nested too deeply, or it has
                a part that is not supported.

        """
        self.nesting.enter()
        tree: Node
        if self._is_arrow():
            tree = yield from self._arrow()
        else:
            tree = yield from self._ternary()
            token = self.peek()
            if (
                self.is_in_body
                and isinstance(token, Mark)
                and token.value in _ASSIGNMENTS
            ):
                self._position += 1
                target = self._changeable(tree)
                operator = _ASSIGNMENTS[token.value]
                tree = Assign(operator, target, (yield self.expression()))
        self.nesting.leave()
        return tree

    def _changeable(self, node: Node) -> Identifier | Member:
        """Check the left side of an assignment.

        A variable is noted in ``changes``, whoever it belongs to: a name that means
        another variable there costs an arrow function around it a little time and
        changes nothing else.

        Args:
            node: What was read there.

        Returns:
            The same node.

        Raises:
            ExprError: If it is nothing that can be changed.

        """
        if isinstance(node, Identifier):
            self.changes.note(node.name)
            return node
        if isinstance(node, Member) and not is_optional_chain(node):
            return node
        raise _syntax_error("This cannot be assigned to")

    def _is_arrow(self) -> bool:
        """Say whether ``x =>`` or ``(a, b) =>`` comes next.

        Returns:
            Whether a ``=>`` follows the name or the parentheses.

        """
        if isinstance(self.peek(), Name):
            return self._is_mark("=>", 1)
        if not self._is_mark("("):
            return False
        if self._closings is None:
            self._closings = self._find_closings()
        closing = self._closings.get(self._position, self._position)
        return self._is_mark("=>", closing + 1 - self._position)

    def _find_closings(self) -> dict[int, int]:
        """Find where each bracket closes, in one pass over all tokens.

        Looking ahead from every ``(`` would go over a long source once per level.

        Returns:
            The position of each closing bracket, by that of the opening one.

        """
        closings: dict[int, int] = {}
        opened: list[int] = []
        for position, token in enumerate(self.tokens.items):
            if isinstance(token, Mark):
                if token.value in ("(", "[", "{"):
                    opened.append(position)
                elif token.value in (")", "]", "}") and opened:
                    closings[opened.pop()] = position
        return closings

    def _arrow(self) -> Walk[Node, Function]:
        """Read an arrow function.

        Whether one comes next was already found out by looking for the ``=>`` after its
        brackets. Braces after the arrow are always a body, never an object, as in
        JavaScript.

        A body without braces can still change a parameter, in a function with
        statements inside it, as in ``x => list.map(() => { return x++ })``, or when the
        arrow itself stands in such a function. Whether it does is noted for the
        evaluator, which then makes the parameters variables. It doesn't do that for
        every arrow function, because most run once for each item and a plain value is
        faster.

        Returns:
            The function.

        Raises:
            ExprError: If it has a parameter this does not support.

        """
        if self._is_mark("("):
            parameters = yield from self._parameters()
        else:
            name = self._new_name()
            parameters = Parameters([Element(name, None)], None, [name])
        self._expect("=>")
        self._function_count += 1
        if self._is_mark("{"):
            return Function(
                None, parameters, (yield from self._function_body(parameters))
            )
        before = self.changes.count
        body = yield self.expression()
        changes_parameters = self.changes.has_any(parameters.names, before)
        return Function(None, parameters, body, changes_parameters)

    def _keyword_function(self) -> Walk[Node, Function]:
        """Read ``function (a) {…}`` after its first word.

        Returns:
            The function, with its name when it has one.

        """
        name = None if self._is_mark("(") else self._new_name()
        parameters = yield from self._parameters()
        self._function_count += 1
        body = yield from self._function_body(parameters)
        return Function(name, parameters, body)

    def _parameters(self) -> Walk[Node, Parameters]:
        """Read the parentheses of a function.

        They are read as the places of a list pattern, which has the same form. Two
        things are noted for the evaluator: whether a fallback is among them, and
        whether a fallback holds a function. Only then does a call need variables or a
        second scope, which cost time.

        Returns:
            The parameters. When a name is there twice, the last one counts.

        Raises:
            ExprError: If one is missing between two commas.

        """
        self._expect("(")
        functions_before = self._function_count
        pattern = yield from self._elements(")")
        items = [item for item in pattern.items if item is not None]
        if len(items) < len(pattern.items):
            raise _syntax_error("Expected a parameter")
        has_functions = self._function_count > functions_before
        return Parameters(
            items,
            pattern.rest,
            names_in(pattern),
            has_fallback(pattern),
            has_functions,
        )

    def _elements(self, closing: str) -> Walk[Node, ListPattern]:
        """Read the places of a list pattern or the parameters of a function.

        Nothing between two commas is a hole, which skips an item. A ``...rest`` must be
        the last place.

        Args:
            closing: The bracket that ends them, which is read too.

        Returns:
            Them.

        Raises:
            ExprError: If something other than a comma or ``closing`` follows one.

        """
        items: list[Element | None] = []
        while not self._skip(closing):
            if self._skip("..."):
                rest = yield from _apart(self.pattern())
                # Nothing may come after it, not even a comma.
                self._expect(closing)
                return ListPattern(items, rest)
            items.append(None if self._is_mark(",") else (yield from self._element()))
            if not self._skip(",") and not self._is_mark(closing):
                raise _syntax_error(f"Expected , or {closing}")
        return ListPattern(items, None)

    def _element(self) -> Walk[Node, Element]:
        """Read one place of a pattern, perhaps with a ``= value``.

        Returns:
            The place.

        """
        target = yield from _apart(self.pattern())
        return Element(target, (yield from self._fallback()))

    def _fallback(self) -> Walk[Node, Node | None]:
        """Read ``= value`` when it comes next.

        Returns:
            The value, or None.

        """
        return (yield self.expression()) if self._skip("=") else None

    def pattern(self) -> Walk[Node, Pattern]:
        """Read a name, or a pattern in brackets or braces.

        A pattern can hold others, so each counts as a level of nesting.

        Returns:
            The pattern.

        Raises:
            ExprError: If there is none.

        """
        self.nesting.enter()
        pattern: Pattern
        if self._skip("["):
            pattern = yield from self._elements("]")
        elif self._skip("{"):
            pattern = yield from self._object_pattern()
        else:
            pattern = self._new_name()
        self.nesting.leave()
        return pattern

    def _object_pattern(self) -> Walk[Node, ObjectPattern]:
        """Read an object pattern after its ``{``.

        A property is written ``key: target`` or, when the target has the same name,
        just ``key``. Either can have a fallback. A ``...rest`` in it is refused.

        Returns:
            The pattern.

        Raises:
            ExprError: If a property has no name, or something other than a comma or a
                ``}`` follows one.

        """
        properties: list[tuple[str, Element]] = []
        while not self._skip("}"):
            key = self._next()
            name = _property_name(key)
            if self._skip(":"):
                element = yield from self._element()
            elif isinstance(key, Name) and can_name_value(name):
                element = Element(name, (yield from self._fallback()))
            else:
                raise _syntax_error("Expected :")
            properties.append((name, element))
            if not self._skip(",") and not self._is_mark("}"):
                raise _syntax_error("Expected , or }")
        return ObjectPattern(properties)

    def _new_name(self) -> str:
        """Read a name that is given a value.

        Returns:
            The name.

        Raises:
            ExprError: If something else comes next, or a word JavaScript keeps for
                itself.

        """
        token = self._next()
        if not isinstance(token, Name) or not can_name_value(token.value):
            raise _syntax_error("Expected a name for a value")
        return token.value

    # ---------- statements ----------

    def _function_body(self, parameters: Parameters) -> Walk[Node, Block]:
        """Read the statements of a function, with their braces.

        Args:
            parameters: Its parameters, whose names the body may not define again.

        Returns:
            The block.

        """
        outside = self.is_in_body, self._loops
        self.is_in_body = True
        self._loops = 0
        body = yield from self._block(parameters.names)
        self.is_in_body, self._loops = outside
        return body

    def _block(self, taken: Iterable[str] = ()) -> Walk[Node, Block]:
        """Read statements in braces.

        Args:
            taken: Names that may not be defined in them.

        Returns:
            The block.

        """
        self.nesting.enter()
        self._expect("{")
        block = yield from self._block_until(lambda: self._skip("}"), taken)
        self.nesting.leave()
        return block

    def block_until_end(self) -> Walk[Node, Block]:
        """Read statements up to the end of the source.

        Returns:
            Them, as a block.

        Raises:
            ExprError: If one is not supported.

        """
        return (yield from self._block_until(self._is_at_end))

    def _block_until(
        self, is_at_end: Callable[[], bool], taken: Iterable[str] = ()
    ) -> Walk[Node, Block]:
        """Read statements up to an end.

        A block has its own list of names and functions. The lists of the block around
        it are put aside while it is read, and come back at its end.

        Args:
            is_at_end: Says whether the end comes next, and reads it.
            taken: Names that may not be defined in them.

        Returns:
            The block.

        Raises:
            ExprError: If a name is defined twice or a statement is not supported.

        """
        outside = self._declared, self._functions
        self._declared, self._functions = [], []
        body: list[Statement] = []
        while not is_at_end():
            statement = yield from _apart(self._statement())
            if statement is not None:
                body.append(statement)
        block = Block(_distinct(self._declared, taken), self._functions, body)
        self._declared, self._functions = outside
        return block

    def _statement(self) -> Walk[Node, Statement | None]:
        """Read one statement.

        The first word or mark decides which kind it is, and anything else is a list of
        expressions. ``break`` and ``continue`` need a loop around them in the same
        function, and a function here needs a name.

        Returns:
            The statement, or None for one that does nothing where it stands: an empty
            one, or a function, which the block remembers.

        Raises:
            ExprError: If it is not supported.

        """
        self.nesting.enter()
        statement: Statement | None
        if self._skip(";"):
            statement = None
        elif self._is_mark("{"):
            statement = yield from self._block()
        elif self._skip_word("function"):
            yield from self._declare_function()
            statement = None
        elif self._starts_declaration():
            statement, names = yield from self._declaration()
            self._declared += names
            self._end_statement()
        elif self._skip_word("if"):
            statement = yield from self._if()
        elif self._is_word("for") or self._is_word("while"):
            statement = yield from self._loop()
        elif self._skip_word("return"):
            has_value = not (self._can_end() or self._is_mark(";"))
            statement = Return((yield self.expression()) if has_value else None)
            self._end_statement()
        elif self._is_word("break") or self._is_word("continue"):
            if self._loops == 0:
                raise _syntax_error("There is no loop here")
            statement = LeaveRound(is_break=self._is_word("break"))
            self._position += 1
            self._end_statement()
        else:
            statement = Do((yield from self._expressions()))
            self._end_statement()
        self.nesting.leave()
        return statement

    def _skip_word(self, word: str) -> bool:
        """Read this word if it comes next, and say whether it did.

        Args:
            word: The word.

        Returns:
            Whether it came next.

        """
        is_next = self._is_word(word)
        if is_next:
            self._position += 1
        return is_next

    def _can_end(self) -> bool:
        """Say whether a statement may end here without a ``;``.

        Returns:
            Whether JavaScript needs none.

        """
        return self._is_mark("}") or self._is_at_end() or self._starts_line()

    def _end_statement(self) -> None:
        """Read the end of a statement.

        Raises:
            ExprError: If the statement goes on.

        """
        if not self._skip(";") and not self._can_end():
            raise _syntax_error("Expected ;")

    def _declare_function(self) -> Walk[Node, None]:
        """Read a function declaration after its first word, for the block to remember.

        Raises:
            ExprError: If it has no name.

        """
        function = yield from self._keyword_function()
        name = function.name
        if name is None:
            raise _syntax_error("A function here needs a name")
        self._declared.append(Declared(name, is_constant=False))
        self._functions.append(
            (name, Function(None, function.parameters, function.body))
        )

    def _if(self) -> Walk[Node, If]:
        """Read an ``if`` after its first word.

        Returns:
            The statement.

        """
        self._expect("(")
        condition = yield self.expression()
        self._expect(")")
        if_true = yield from self._single()
        has_other = self._skip_word("else")
        return If(
            condition, if_true, (yield from self._single()) if has_other else None
        )

    def _expressions(self) -> Walk[Node, list[Node]]:
        """Read expressions with commas between them, run one after another.

        Returns:
            At least one.

        """
        expressions = [(yield self.expression())]
        while self._skip(","):
            expressions.append((yield self.expression()))
        return expressions

    def _single(self) -> Walk[Node, Statement]:
        """Read the one statement an ``if`` or a loop governs.

        Returns:
            The statement; an empty block for an empty one.

        Raises:
            ExprError: If it is a declaration, which only a block may hold.

        """
        if self._starts_declaration() or self._is_word("function"):
            raise _syntax_error("A declaration here needs braces")
        return (yield from _apart(self._statement())) or Block([], [], [])

    def _starts_declaration(self) -> bool:
        """Say whether a ``const`` or ``let`` comes next.

        Returns:
            Whether it does.

        """
        return self._is_word("const") or self._is_word("let")

    def _declaration(self) -> Walk[Node, tuple[Declaration, list[Declared]]]:
        """Read ``const a = 1, [b, c] = d``, without the ``;``.

        A pattern and a ``const`` need a value; a plain ``let`` starts as undefined
        without one.

        Returns:
            The statement and the names it defines.

        Raises:
            ExprError: If a ``const`` or a pattern has no value.

        """
        is_constant = self._is_word("const")
        self._position += 1
        parts: list[tuple[Pattern, Node | None]] = []
        while not parts or self._skip(","):
            target = yield from _apart(self.pattern())
            value = yield from self._fallback()
            if value is None and (is_constant or not isinstance(target, str)):
                raise _syntax_error("A constant needs a value")
            parts.append((target, value))
        names = chain.from_iterable(names_in(target) for target, _ in parts)
        return Declaration(parts), [Declared(name, is_constant) for name in names]

    def _loop(self) -> Walk[Node, Statement]:
        """Read a ``for`` or ``while`` loop.

        What stands in the parentheses decides between two kinds. A ``const`` or ``let``
        followed by ``of`` goes over a list; when no ``of`` follows, reading starts
        again from the declaration, for the kind with two ``;``. Expressions in place of
        a declaration run once before the loop, so they become a statement of their own
        in front of it.

        Whether the loop holds a function is noted, since only then does each round need
        variables of its own.

        Returns:
            The statement. A ``while`` is a ``for`` with only a test.

        Raises:
            ExprError: If it is ``for (… in …)``, or goes over a list and declares
                nothing.

        """
        functions_before = self._function_count
        is_while = self._is_word("while")
        self._position += 1
        self._expect("(")
        if is_while:
            test: Node | None = yield self.expression()
            self._expect(")")
            body = yield from self._loop_body()
            return For([], None, test, [], body, has_functions=False)

        if self._starts_declaration():
            before = self._position
            is_constant = self._is_word("const")
            self._position += 1
            target = yield from _apart(self.pattern())
            if self._skip_word("of"):
                names = _distinct(
                    [Declared(name, is_constant) for name in names_in(target)]
                )
                items = yield self.expression()
                self._expect(")")
                body = yield from self._loop_body()
                return ForOf(names, target, items, body)
            self._position = before
        start: Declaration | None = None
        names = []
        first: list[Node] = []
        if self._starts_declaration():
            start, names = yield from self._declaration()
        elif not self._is_mark(";"):
            first = yield from self._expressions()
        _distinct(names)
        self._expect(";")
        test = None if self._is_mark(";") else (yield self.expression())
        self._expect(";")
        update = [] if self._is_mark(")") else (yield from self._expressions())
        self._expect(")")
        body = yield from self._loop_body()
        has_functions = self._function_count > functions_before
        loop = For(names, start, test, update, body, has_functions)
        return Block([], [], [Do(first), loop]) if first else loop

    def _loop_body(self) -> Walk[Node, Statement]:
        """Read what a loop repeats.

        The count of loops is one higher meanwhile, which is what allows a ``break`` or
        ``continue`` in it.

        Returns:
            The statement.

        """
        self._loops += 1
        body = yield from self._single()
        self._loops -= 1
        return body

    # ---------- the parts of an expression ----------

    def _ternary(self) -> Walk[Node, Node]:
        """Read ``a ? b : c``, or just ``a``.

        Each branch may be any expression, another one of these included, so a chain of
        them groups from the right.

        Returns:
            The tree.

        """
        condition = yield self._binary(0)
        if not self._skip("?"):
            return condition
        if_true = yield self.expression()
        self._expect(":")
        return Conditional(condition, if_true, (yield self.expression()))

    def _binary(self, loosest: int, *, is_exponent: bool = False) -> Walk[Node, Node]:
        """Read a chain of binary operators by precedence climbing.

        An operator that binds at least as tight as ``loosest`` is taken here, with what
        stands after it read the same way for the next tighter one. A ``**`` groups from
        the right, all others from the left.

        A minus right before a power applies to its result, so ``-a ** b`` is ``-(a **
        b)``, as in mathematics. JavaScript refuses it. Two signs, any other sign, and a
        sign in an exponent that has a ``**`` of its own are still refused.

        Args:
            loosest: The precedence of the loosest operator to take here; a looser one
                is left for a caller further out.
            is_exponent: Whether this is what stands after a ``**``.

        Returns:
            The tree.

        Raises:
            ExprError: If it has ``!a ** b`` or ``a ?? b || c``, which JavaScript
                refuses without parentheses.

        """
        starts_with_sign = _is_unary_operator(self.peek())
        is_plain_minus = self._is_mark("-") and not _is_unary_operator(self.peek(1))
        left = yield self._unary()
        while True:
            token = self.peek()
            precedence = (
                _PRECEDENCE.get(token.value, -1) if isinstance(token, Mark) else -1
            )
            if not isinstance(token, Mark) or precedence < max(loosest, 1):
                return left
            # JavaScript can't tell which of `(-a) ** b` and `-(a ** b)` is meant. For
            # one minus we take the second, as mathematics does: ChatGPT writes
            # `Math.exp(-x ** 2)` for a bell curve.
            if token.value == "**" and starts_with_sign and isinstance(left, Unary):
                if not is_plain_minus or is_exponent:
                    raise _syntax_error("A sign before ** needs parentheses")
                self._position += 1
                power = yield self._binary(precedence, is_exponent=True)
                left = Unary("-", Binary("**", left.operand, power))
                continue
            self._position += 1
            # a ** b ** c is a ** (b ** c); the others group from the left.
            is_right_first = token.value == "**"
            right = yield self._binary(
                precedence + (0 if is_right_first else 1), is_exponent=is_right_first
            )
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
        """Read ``-a``, ``typeof a``, ``a++`` or the like, or an expression without.

        Signs, ``!`` and ``typeof`` take the expression after them, which may start with
        another one. ``++``, ``--`` and ``delete`` change something, so they are read
        only in the body of a function; what they stand before or after must be a
        variable or a property. A ``++`` on a new line belongs to the next statement, as
        in JavaScript.

        Returns:
            The tree.

        """
        self.nesting.enter()
        token = self.peek()
        tree: Node
        if isinstance(token, Mark | Name) and _is_unary_operator(token):
            self._position += 1
            tree = Unary(token.value, (yield self._unary()))
        elif self.is_in_body and (self._is_mark("++") or self._is_mark("--")):
            by = 1.0 if self._is_mark("++") else -1.0
            self._position += 1
            target = self._changeable((yield self._unary()))
            tree = Step(by, is_prefix=True, target=target)
        elif self.is_in_body and self._skip_word("delete"):
            target = self._changeable((yield self._unary()))
            if not isinstance(target, Member):
                raise _syntax_error("Only a property can be deleted")
            tree = Delete(target)
        else:
            start = yield from self._primary()
            tree = yield from self._postfix(start)
            is_step = self._is_mark("++") or self._is_mark("--")
            if self.is_in_body and is_step and not self._starts_line():
                by = 1.0 if self._is_mark("++") else -1.0
                self._position += 1
                tree = Step(by, is_prefix=False, target=self._changeable(tree))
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

        What was in parentheses is remembered where it matters: ``(a ?? b) || c`` is
        allowed and ``a ?? b || c`` is not, and ``(a?.b).c`` doesn't skip the ``.c``
        when ``a`` is missing. The expressions of a template literal are read with the
        same count of nesting, so they can't be used to nest deeper.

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
                if name == "function":
                    return (yield from self._keyword_function())
                if name == "new":
                    return (yield from self._new_set())
                if not can_name_value(name):
                    raise _syntax_error(f"Unexpected word {name}")
                return Identifier(name)
            case Template(texts, sources):
                values: list[Node] = []
                for source in sources:
                    # A function in it is read by another parser, which doesn't count
                    # here.
                    if _HAS_FUNCTION.search(source):
                        self._function_count += 1
                    values.append(
                        (
                            yield _parse_source(
                                source,
                                self.budget,
                                self.nesting,
                                is_in_body=self.is_in_body,
                                changes=self.changes,
                            )
                        )
                    )
                return TemplateLiteral(texts, values)
            case Mark("("):
                tree = yield self.expression()
                self._expect(")")
                if isinstance(tree, Binary):
                    self._in_parentheses.add(tree)
                if isinstance(tree, Member | Call) and is_optional_chain(tree):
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
        properties: list[tuple[str | None, Node]] = []
        while not self._skip("}"):
            if self._skip("..."):
                properties.append((None, (yield self.expression())))
            else:
                key = self._next()
                name = _property_name(key)
                if self._skip(":"):
                    properties.append((name, (yield self.expression())))
                elif isinstance(key, Name) and can_name_value(name):
                    properties.append((name, Identifier(name)))
                else:
                    raise _syntax_error("Expected :")
            if not self._skip(",") and not self._is_mark("}"):
                raise _syntax_error("Expected , or }")
        return ObjectLiteral(properties)

    def _new_set(self) -> Walk[Node, Node]:
        """Read ``new Set(…)`` after the ``new``. Nothing else can be constructed.

        Returns:
            The tree.

        Raises:
            ExprError: If it is another class, or the set is given more than one list.

        """
        if not self._is_word("Set") or not self._is_mark("(", 1):
            raise _syntax_error("Only a Set can be made with new")
        self._position += 2
        arguments = yield from self._list(")")
        if len(arguments) > 1 or (arguments and isinstance(arguments[0], Spread)):
            raise _syntax_error("A Set takes one list")
        return NewSet(arguments[0] if arguments else None)
