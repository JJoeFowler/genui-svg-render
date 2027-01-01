"""The ``{@body const name = …}`` lines ChatGPT writes before a drawing or inside it.

Each is read once and worked out only when a drawing asks for one of its names: a line
that no drawing needs can neither cost anything nor cause a refusal, however broken it
is.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Callable
from dataclasses import dataclass

from genui_svg_render._budget import Budget, drawing_budget, spend
from genui_svg_render._containers import Definition, Scope, Variable, share
from genui_svg_render._errors import ExprError, RefusalCode
from genui_svg_render._evaluator import (
    definitions_now,
    run_definition,
    use_definitions,
)
from genui_svg_render._instructions import MAX_CALL_DEPTH
from genui_svg_render._parser import parse_definition
from genui_svg_render._text import WHITESPACE, WHITESPACE_CLASS
from genui_svg_render._tree import Block
from genui_svg_render._values import UNDEFINED, Value

_NAME = r"[A-Za-z_$][A-Za-z0-9_$]*"

# The first name or names a line gives a value to, for one that can't be read as a
# whole.
_FIRST_NAMES = re.compile(
    rf"(?:const|let|function)[{WHITESPACE_CLASS}]*"
    rf"(\[[^\]=]*\]|\{{[^}}=]*\}}|{_NAME})"
)
_ANY_NAME = re.compile(r"[A-Za-z0-9_$]+")


@dataclass(frozen=True, eq=False)
class WrittenDefinition:
    """One such line, read but not worked out.

    Attributes:
        source: What follows the word ``@body``.
        names: The names it defines.
        parsed: Its statements, or why it could not be read.

    """

    source: str
    names: list[str]
    parsed: Block | ExprError


def read_definition(source: str) -> WrittenDefinition:
    """Read a definition.

    The line is parsed once here and run later, once for each drawing that needs it. A
    line that can't be parsed must still be known by its names: a drawing that uses one
    is then told why the line was refused, not that the name is unknown. Those names are
    found with a simple pattern, the first name or the names in the first brackets.

    Args:
        source: What follows the word ``@body``, as UTF-16 units.

    Returns:
        The definition. One that is refused keeps its refusal, for whoever uses a name
        of it.

    """
    try:
        block = parse_definition(source, drawing_budget())
    except ExprError as refusal:
        found = _FIRST_NAMES.match(source.strip(WHITESPACE))
        names = [
            sys.intern(name)
            for name in _ANY_NAME.findall(found[1] if found else "")
            if not name[0].isdigit()
        ]
        return WrittenDefinition(source, names, refusal)
    return WrittenDefinition(source, [name.name for name in block.names], block)


class LazyDefinition(Definition):
    """A definition for one drawing, worked out the first time it is read.

    It sees the names where it is written, not where it is used: a drawing with a
    ``scale`` of its own changes nothing for a line before the drawing that uses the
    answer's ``scale``.
    """

    def __init__(
        self,
        written: WrittenDefinition,
        scope: Scope,
        budget: Budget,
        find: Callable[[str], Definition | None] | None = None,
    ) -> None:
        """Keep what is needed to work it out later.

        Args:
            written: The line.
            scope: The names it can see. More may be added until it is read.
            budget: The drawing's budget, which pays for it.
            find: Finds the definitions around it that are in no scope; those the code
                that runs now can see, when left out.

        """
        self._written = written
        self._scope = scope
        self._budget = budget
        self._find = definitions_now(budget) if find is None else find
        # The names with their values, once they are worked out.
        self._made: Scope | None = None
        self._is_running = False

    def read(self, name: str) -> Value:
        """Give the value of one of its names.

        A refusal is not kept. It ends the drawing, and the next drawing that reads the
        same definition, through a function that a loop around both made, may have more
        work left for it.

        Args:
            name: The name.

        Returns:
            The value.

        Raises:
            ExprError: When the line is refused, or needs its own value.

        """
        if self._made is None:
            self._made = self._work_out()
        variable = self._made.get(name)
        return variable.value if isinstance(variable, Variable) else UNDEFINED

    def _work_out(self) -> Scope:
        """Run the line. What it made can't be changed by anything afterwards.

        What the names of the line mean is set for the time it runs and put back
        afterwards, also after a refusal, because it runs in the middle of an expression
        of the drawing. A definition that needs itself would never end, so one that is
        asked for while it runs is refused. Each one inside another counts as a call
        does, since a chain of thousands would fill the stack.

        Returns:
            The names with their values.

        Raises:
            ExprError: As ``read`` does.

        """
        written, budget = self._written, self._budget
        if isinstance(written.parsed, ExprError):
            # A new one each time: a raised error keeps the frames it went through.
            raise ExprError(str(written.parsed), written.parsed.code)
        if self._is_running:
            raise ExprError(
                f"{', '.join(written.names)} is defined by itself",
                RefusalCode.UNKNOWN_NAME,
            )
        if budget.depth >= MAX_CALL_DEPTH:
            raise ExprError("Definitions nested too deeply", RefusalCode.TOO_DEEP)
        find_before = definitions_now(budget)
        budget.depth += 1
        self._is_running = True
        use_definitions(budget, self._find)
        try:
            spend(budget, len(written.source))
            made = run_definition(written.parsed, self._scope, budget)
            for name in written.names:
                share(made[name])
        finally:
            use_definitions(budget, find_before)
            self._is_running = False
            budget.depth -= 1
        return made
