"""The ``{@body const name = …}`` lines ChatGPT writes before a drawing or inside it.

Each is read once and worked out only when a drawing asks for one of its names: a line
that no drawing needs can neither cost anything nor cause a refusal, however broken it
is.
"""

from __future__ import annotations

import re
import sys
from bisect import bisect_left
from collections.abc import Callable, Iterable, Sequence
from contextlib import nullcontext
from dataclasses import dataclass, field

from genui_svg_render._budget import Budget, charge_names, drawing_budget, spend
from genui_svg_render._containers import Definition, Scope, Variable, share
from genui_svg_render._errors import ExprError, RefusalCode
from genui_svg_render._evaluator import (
    definitions_now,
    run_definition,
    use_definitions,
)
from genui_svg_render._instructions import MAX_CALL_DEPTH
from genui_svg_render._parser import parse_definition
from genui_svg_render._randomness import seeded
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

# How far apart the places are that keep what was looked up through them, in levels of
# blocks. A loop inside 60 blocks makes a new place in each round, and each would ask
# all 60 levels again, which no budget counts. With this it meets a place that knows the
# answer after a few. Were it kept at all levels, an answer with many names would fill
# the memory with 60 copies of each.
_LEVELS_APART = 8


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


@dataclass(eq=False)
class DefinitionList:
    """The definitions that stand beside each other, by name and place.

    They stand outside all blocks of an answer, in one of its blocks, in a drawing, or
    in a block of a drawing. This finds the one a place means at once.

    Attributes:
        placed: All of them, in order, each with its place. That only has to grow from
            one to the next: where the tag stands in an answer, or which node of a
            template it is.
        by_name: For each name those that give it, in order.
        set_up_count: What setting them up counts for, in names: one for each definition
            and one for each name it gives. A line that can't be read gives none, and a
            loop could hold thousands of those.
        is_repeated: Whether two give the same name, so that a name means something else
            at another place.

    """

    placed: list[tuple[int, WrittenDefinition]] = field(default_factory=list)
    by_name: dict[str, list[tuple[int, WrittenDefinition]]] = field(
        default_factory=dict
    )
    set_up_count: int = 0
    is_repeated: bool = False

    def add(self, start: int, written: WrittenDefinition) -> None:
        """Add a definition, which stands after those already there.

        Args:
            start: Its place.
            written: The definition.

        """
        self.placed.append((start, written))
        self.set_up_count += 1 + len(written.names)
        for name in written.names:
            same = self.by_name.setdefault(name, [])
            if same:
                self.is_repeated = True
            same.append((start, written))

    def add_all(self, later: DefinitionList) -> None:
        """Add the definitions of another list, which all stand after those here.

        It comes to the same as ``add`` for each. It copies whole lists, because blocks
        that turn out to be only text hand all they hold to the block around them, up to
        64 times over, and an answer can hold tens of thousands of definitions.

        Args:
            later: The other list, which stays as it is.

        """
        self.placed += later.placed
        self.set_up_count += later.set_up_count
        self.is_repeated |= later.is_repeated
        for name, placed in later.by_name.items():
            same = self.by_name.setdefault(name, [])
            if same:
                self.is_repeated = True
            same += placed


def last_before[Item](
    places: Sequence[tuple[int, Item]], place: int
) -> tuple[int, Item]:
    """Find the last of some places before another one, by halving the list again.

    An answer can define a name thousands of times and read it in thousands of drawings,
    and no budget counts this search.

    Args:
        places: Places in order, at least one, each with what stands there.
        place: The other place.

    Returns:
        The last one that starts before it, or the first of all when none does.

    """
    before = bisect_left(places, place, key=lambda placed: placed[0])
    return places[max(0, before - 1)]


class RunningDefinitions:
    """The definitions of one ``DefinitionList`` while a drawing runs.

    They are worked out at most once for it. This belongs to one budget, and for a block
    to one round of a loop.

    Attributes:
        definitions: The list.

    """

    def __init__(
        self,
        definitions: DefinitionList,
        scope: Scope,
        budget: Budget,
        seed: str | None = None,
    ) -> None:
        """Keep what every definition of the list needs.

        Args:
            definitions: The definitions.
            scope: The names they can see besides definitions.
            budget: The drawing's budget.
            seed: What decides their random numbers, together with the place of each;
                None to use those of the code that asks for them.

        """
        self.definitions = definitions
        self._scope = scope
        self._budget = budget
        self._seed = seed
        # Those a name was asked for so far.
        self._found: dict[WrittenDefinition, LazyDefinition] = {}

    def find(
        self, name: str, place: int, outside: DefinitionPlace | None
    ) -> LazyDefinition | None:
        """Find the definition that a name stands for at a place of the list.

        It sees the names at the place where it is written itself, not where it is used.
        One that was found before is the same object, so its line runs once.

        Args:
            name: The name.
            place: Where the name is read.
            outside: The place of the whole list among the definitions around it.

        Returns:
            The definition: the last one before the place, or the first of all when none
            stands before it. None when the list has none of that name.

        """
        every = self.definitions.by_name.get(name)
        if every is None:
            return None
        start, written = last_before(every, place)
        definition = self._found.get(written)
        if definition is None:
            definition = self._found[written] = LazyDefinition(
                written,
                self._scope,
                self._budget,
                DefinitionPlace(self, start, outside).find,
                None if self._seed is None else f"{self._seed}:{start}",
            )
        return definition


class DefinitionPlace:
    """A place among definitions, which decides what the names read there mean.

    Repeating a name is a mistake in JavaScript, but ChatGPT does it: an answer defines
    ``scale`` again for its next drawing. So the definitions are read from the top to
    the bottom, in an answer, in a block and in a drawing alike. A name means the last
    definition before the place where it is read, and the first one further down when
    there is none before. A definition is such a place, too. What it reads means the
    same wherever it is used, and a function that it makes keeps what it could see.

    The definitions of a block come before those around it. Of these it sees what the
    block itself does, since none of them stands inside the block.
    """

    def __init__(
        self, beside: RunningDefinitions, start: int, outside: DefinitionPlace | None
    ) -> None:
        """Keep where the place is.

        Args:
            beside: The definitions beside the place.
            start: Where it is among them.
            outside: The place of all of these among the definitions around them, or
                None.

        """
        self._beside = beside
        self._start = start
        self._outside = outside
        # How many places are around this one.
        self._level: int = 0 if outside is None else outside._level + 1
        # What the names read here stood for, for the next time they are read. None is
        # kept as well: most names are no definition.
        self._known: dict[str, LazyDefinition | None] = {}

    def find(self, name: str) -> LazyDefinition | None:
        """Find what a name means here.

        The places around it are gone through in a loop and not by one asking the next:
        blocks nest 63 deep in an answer and again in a drawing, which would take too
        much of the call stack.

        The loop stops at the first place that has the name or was asked for it before.
        What it found is kept here and at every eighth level it went through
        (``_LEVELS_APART``), since a name means the same at all of these.

        Args:
            name: The name.

        Returns:
            The definition, or None.

        """
        if name in self._known:
            return self._known[name]
        found = self._beside.find(name, self._start, self._outside)
        passed = [self]
        at = self._outside
        while at is not None and found is None:
            if name in at._known:
                found = at._known[name]
                break
            found = at._beside.find(name, at._start, at._outside)
            if at._level % _LEVELS_APART == 0:
                passed.append(at)
            at = at._outside

        for place in passed:
            place._known[name] = found
        return found

    def move_to(self, start: int) -> DefinitionPlace:
        """Give another place beside the same definitions.

        Args:
            start: Where it is.

        Returns:
            The place; the same one when no name is defined twice, since then all places
            see the same.

        """
        if not self._beside.definitions.is_repeated:
            return self
        return DefinitionPlace(self._beside, start, self._outside)


@dataclass(frozen=True, slots=True, eq=False)
class Surroundings:
    """What the code at some place of a drawing or an answer can see.

    Attributes:
        scope: The names that are no definitions.
        place: The place among the definitions, or None when there are none at all.

    """

    scope: Scope
    place: DefinitionPlace | None = None

    def use(self, budget: Budget) -> None:
        """Let the expressions that run next see the definitions of this place.

        Args:
            budget: The drawing's budget.

        """
        place = self.place
        use_definitions(budget, (lambda _name: None) if place is None else place.find)


def enter_definitions(
    definitions: DefinitionList,
    start: int,
    around: Surroundings,
    budget: Budget,
    seed: str | None = None,
) -> Surroundings:
    """Go in among the definitions of a block, a drawing or an answer.

    Nothing is worked out yet. The definitions are not put into the scope, which each
    function call copies, but are looked up after it. So the names they give again are
    taken out of the scope, where they would hide the definitions.

    Args:
        definitions: The definitions, charged for each and for its names.
        start: Where among them the code stands.
        around: What the code around the block can see.
        budget: The drawing's budget.
        seed: What decides the random numbers of the definitions, as for
            ``RunningDefinitions``.

    Returns:
        What can be seen there; the same as around it when nothing is defined.

    Raises:
        ExprError: If the budget runs out.

    """
    if definitions.set_up_count == 0:
        return around
    charge_names(budget, definitions.set_up_count)
    scope = without_names(definitions.by_name, around.scope, budget)
    running = RunningDefinitions(definitions, scope, budget, seed)
    return Surroundings(scope, DefinitionPlace(running, start, around.place))


def without_names(names: Iterable[str], scope: Scope, budget: Budget) -> Scope:
    """Leave out of a scope the names that definitions inside it give again.

    Those are looked up last, and would be hidden by the names from further out.

    Args:
        names: The names the definitions give.
        scope: The names from further out.
        budget: The drawing's budget, charged for a copy.

    Returns:
        A new scope, or the same one when no name is in both.

    """
    hidden = {name for name in names if name in scope}
    if not hidden:
        return scope
    charge_names(budget, len(scope))
    return {name: value for name, value in scope.items() if name not in hidden}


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
        find: Callable[[str], Definition | None],
        seed: str | None,
    ) -> None:
        """Keep what is needed to work it out later.

        Args:
            written: The line.
            scope: The names it can see that are no definitions.
            budget: The drawing's budget, which pays for it.
            find: Finds the definitions it can see.
            seed: What decides its random numbers, so that it comes to the same value
                for each drawing; None to use those of the code that asks for it.

        """
        self._written = written
        self._scope = scope
        self._budget = budget
        self._find = find
        self._seed = seed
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

        With a seed, ``Math.random()`` gives the numbers of a sequence that starts anew
        here (``_randomness``). Another definition that it needs has its own, so it
        doesn't matter which of them a drawing asks for first. A function that it makes
        and that a drawing calls later is the drawing's code by then, and gets other
        numbers with each call, as in JavaScript.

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
            with nullcontext() if self._seed is None else seeded(self._seed):
                made = run_definition(written.parsed, self._scope, budget)
            for name in written.names:
                share(made[name])
        finally:
            use_definitions(budget, find_before)
            self._is_running = False
            budget.depth -= 1
        return made
