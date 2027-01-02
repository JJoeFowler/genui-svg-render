"""Reads the shared cases in ``cases/``, as ``cases/README.md`` describes them.

It loads and checks the files, decodes the values JSON cannot hold, runs a case and
compares the result. The counterpart of ``typescript/tests/case-format.ts``, with the
same rules for what a broken file is. It imports nothing from the library: what it needs
comes in as an :class:`Implementation`, so its own tests need no library either.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

COMMON_FIELDS = frozenset(
    {"name", "guards", "refuses", "budget", "budgetLeft", "scope"}
)
EXPRESSION_FIELDS = frozenset({"expr", "value"})
TEMPLATE_FIELDS = frozenset(
    {
        "op",
        "markup",
        "markupFile",
        "options",
        "svg",
        "svgFile",
        "reviewed",
        "drawings",
    }
)
# What the library can do with a template case.
OPERATIONS = frozenset({"expand", "valid", "drawing", "answer"})
# The fields that hold what a case expects.
OUTPUT_FIELDS = ("value", "svg", "svgFile", "drawings", "refuses")

# The refusal codes of docs/drawings/error-codes.md.
REFUSAL_CODES = frozenset(
    {
        "too-much-work",
        "too-large",
        "too-deep",
        "unknown-name",
        "blocked",
        "unsupported-property",
        "syntax",
        "bad-escape",
        "bad-type",
        "bad-template",
        "native-error",
    }
)

# What a drawing may spend when a case gives no budget of its own.
DEFAULT_BUDGET = {"steps": 8_000_000, "size": 4_000_000}

SPECIAL_NUMBERS = {
    "NaN": math.nan,
    "Infinity": math.inf,
    "-Infinity": -math.inf,
    "-0": -0.0,
}

CASE_NAME = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
# The licenses of the files taken from other projects; read by people, not by runners.
SUITE_LICENSE = re.compile(r"suites/.*/LICENSE-[\w-]+")
DATA_SUFFIXES = frozenset({".genui", ".svg"})

# JavaScript's own whitespace, which cases/README.md means by "whitespace"; the
# characters str.strip() removes by default are not quite the same.
JAVASCRIPT_WHITESPACE = (
    "\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008"
    "\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
)


class CaseFormatError(Exception):
    """A case file breaks the format; the message names the file and line."""


@dataclass(frozen=True)
class LoadedCase:
    """One checked case, with where it came from.

    Attributes:
        file: The ``.jsonl`` file's path, relative to the cases folder, with ``/``.
        line: The case's line number in that file, from 1.
        raw: The case's JSON object as written, tags not yet decoded.
        name: The case's unique name.
        guards: What goes wrong if the case fails.

    """

    file: str
    line: int
    raw: Mapping[str, object]
    name: str
    guards: str


@dataclass(frozen=True)
class Refusal:
    """The input was refused.

    Attributes:
        code: One of ``REFUSAL_CODES``.

    """

    code: str


@dataclass(frozen=True)
class WithBudgetLeft:
    """What a case with ``budgetLeft`` gave, and what it left of its budget.

    Attributes:
        outcome: The output, or a :class:`Refusal`.
        left: The ``steps``, the ``size`` or both, whichever the case names.

    """

    outcome: object
    left: dict[str, int]


@dataclass(frozen=True, kw_only=True)
class Implementation:
    """The library's functions, in the form a case needs them.

    Each takes a budget as ``{"steps": …, "size": …}``, in which it puts what is left of
    it afterwards, and options as
    ``{"ink": …, "font": …, "maxSteps": …}`` with only what the case gives. Each returns
    its output, or a :class:`Refusal` when the library refused; any other error is left
    to rise, because it is a bug.

    Attributes:
        undefined: The library's value for JavaScript's ``undefined``.
        evaluate: Runs an expression's source, with its scope and budget.
        expand: Runs a template's blocks and expressions, with its scope and budget.
        make_valid: Makes literal SVG standalone, with options.
        draw: Does both, with its scope and options.
        find_drawings: Converts the drawings of a whole answer, with its scope and
            options. Gives a list in the form a case writes it in ``drawings``.

    """

    undefined: object
    evaluate: Callable[[str, dict[str, object], dict[str, int]], object]
    expand: Callable[[str, dict[str, object], dict[str, int]], object]
    make_valid: Callable[[str, dict[str, Any]], object]
    draw: Callable[[str, dict[str, object], dict[str, Any]], object]
    find_drawings: Callable[[str, dict[str, object], dict[str, Any]], object]


def load_cases(folder: Path) -> list[LoadedCase]:
    """Load and check every case under a folder.

    Nothing is skipped silently. The top ``README.md`` and the ``LICENSE-*`` files under
    ``suites/`` are the only files left out.

    Args:
        folder: The cases folder.

    Returns:
        The cases, by file path and then line.

    Raises:
        CaseFormatError: For an unknown or malformed field, a repeated name, a
            ``.jsonl`` file with no cases, a ``.genui`` or ``.svg`` file no case names,
            a named file that is missing or outside its folder, any other kind of file,
            or no cases at all.

    """
    paths = sorted(path for path in folder.rglob("*") if path.is_file())
    # Collected first: a case file may sort before the files it names.
    data_files = {path.resolve() for path in paths if path.suffix in DATA_SUFFIXES}

    cases: list[LoadedCase] = []
    names: set[str] = set()
    named_files: set[Path] = set()
    for path in paths:
        file = path.relative_to(folder).as_posix()
        if file == "README.md" or path.suffix in DATA_SUFFIXES:
            continue
        if SUITE_LICENSE.fullmatch(file):
            continue
        if path.suffix != ".jsonl":
            raise CaseFormatError(f"{file}: not a kind of file cases may hold")

        for loaded in _read_case_file(path, file):
            if loaded.name in names:
                raise CaseFormatError(f"{file}: repeated name {loaded.name}")
            names.add(loaded.name)
            cases.append(loaded)
            for file_name in _named_files(loaded.raw):
                data_file = case_file_path(folder, loaded, file_name)
                if data_file not in data_files:
                    raise CaseFormatError(f"{file}: {file_name} does not exist")
                named_files.add(data_file)

    if not cases:
        raise CaseFormatError("No cases found")
    for unnamed in sorted(data_files - named_files):
        raise CaseFormatError(f"{unnamed.name}: no case names it")
    return cases


def _named_files(raw: Mapping[str, object]) -> list[str]:
    """List the files a case names, for its input and for what it expects.

    Args:
        raw: The case, checked before.

    Returns:
        Their names, as the case writes them.

    """
    names = [raw.get("markupFile"), *_expected_files(raw)]
    return [name for name in names if isinstance(name, str)]


def _expected_files(raw: Mapping[str, object]) -> list[str]:
    """List the files that hold what a case expects.

    Args:
        raw: The case.

    Returns:
        The ``svgFile`` of the case, or that of each drawing of an answer.

    """
    names = [raw.get("svgFile")]
    drawings = raw.get("drawings")
    if isinstance(drawings, list):
        names += [drawing.get("svgFile") for drawing in drawings]
    return [name for name in names if isinstance(name, str)]


def _read_case_file(path: Path, file: str) -> list[LoadedCase]:
    """Read one ``.jsonl`` file and check each of its cases.

    Args:
        path: The file.
        file: Its path as error messages and results give it.

    Returns:
        Its cases, in order; at least one.

    Raises:
        CaseFormatError: If a line is not JSON or not a case, or there are no lines.

    """
    # Split at "\n" only: splitlines() would also break a line at characters such as
    # U+2028, which a case may hold inside a string.
    lines = path.read_text(encoding="utf-8").split("\n")
    if lines[-1] == "":
        lines.pop()
    if not lines:
        raise CaseFormatError(f"{file}: holds no cases")

    cases: list[LoadedCase] = []
    for line, text in enumerate(lines, start=1):
        try:
            raw: object = json.loads(text)
        except json.JSONDecodeError as decode_error:
            raise CaseFormatError(f"{file}:{line}: not JSON") from decode_error
        cases.append(_check_case(raw, file, line))
    return cases


def _check_case(raw: object, file: str, line: int) -> LoadedCase:
    """Check the fields of one case.

    Args:
        raw: The line's JSON value.
        file: The case's file, for messages and the result.
        line: The case's line, from 1.

    Returns:
        The case.

    Raises:
        CaseFormatError: If anything about the fields is not as the format says.

    """
    where = f"{file}:{line}"
    if not isinstance(raw, dict):
        raise CaseFormatError(f"{where}: not a JSON object")
    is_expression = "expr" in raw
    if is_expression == ("op" in raw):
        raise CaseFormatError(f"{where}: needs exactly one of expr and op")
    allowed = COMMON_FIELDS | (EXPRESSION_FIELDS if is_expression else TEMPLATE_FIELDS)
    for field in raw:
        if field not in allowed:
            raise CaseFormatError(f"{where}: unknown field {field}")

    name = _text_field(raw, "name", where)
    guards = _text_field(raw, "guards", where)
    if not name or not CASE_NAME.fullmatch(name):
        raise CaseFormatError(f"{where}: needs a lowercase, hyphenated name")
    if not guards:
        raise CaseFormatError(f"{where}: needs a guards line")

    if "refuses" in raw and raw["refuses"] not in REFUSAL_CODES:
        raise CaseFormatError(f"{where}: unknown refusal code")
    for field in ("budget", "budgetLeft"):
        if field in raw:
            _check_budget(raw[field], field, where)
    if is_expression:
        if _text_field(raw, "expr", where) is None:
            raise CaseFormatError(f"{where}: needs an expr")
    else:
        _check_template_fields(raw, where)
    if "scope" in raw and not isinstance(raw["scope"], dict):
        raise CaseFormatError(f"{where}: scope must be an object")

    if sum(field in raw for field in OUTPUT_FIELDS) != 1:
        raise CaseFormatError(f"{where}: needs exactly one expected result")
    return LoadedCase(file=file, line=line, raw=raw, name=name, guards=guards)


def _check_budget(budget: object, field: str, where: str) -> None:
    """Check a case's ``budget`` or ``budgetLeft``.

    Args:
        budget: The field's value.
        field: Which of the two it is.
        where: The case's file and line, for messages.

    Raises:
        CaseFormatError: If it is not an object with a count for ``steps``, ``size`` or
            both. One without any would check nothing.

    """
    if not isinstance(budget, dict):
        raise CaseFormatError(f"{where}: {field} must be an object")
    if not budget:
        raise CaseFormatError(f"{where}: {field} is empty")
    for key, value in budget.items():
        if key not in DEFAULT_BUDGET:
            raise CaseFormatError(f"{where}: unknown {field} field {key}")
        _count(value)


def _check_template_fields(raw: Mapping[str, object], where: str) -> None:
    """Check the fields only a template case has.

    Everything is checked that the runner would otherwise pass over in silence: a budget
    on a case that has none, a scope for markup that isn't run, or an option nobody
    knows would each make a case test less than it says.

    Args:
        raw: The case.
        where: Its file and line, for messages.

    Raises:
        CaseFormatError: If one is missing, malformed or not allowed for its ``op``.

    """
    operation = raw["op"]
    if operation not in OPERATIONS:
        raise CaseFormatError(f"{where}: op must be expand, valid, drawing or answer")
    if (operation == "answer") != ("drawings" in raw):
        raise CaseFormatError(f"{where}: an answer, and nothing else, gives drawings")
    if "drawings" in raw:
        _check_drawings(raw["drawings"], where)
    if "scope" in raw and operation == "valid":
        raise CaseFormatError(f"{where}: literal markup has no scope")
    if ("markup" in raw) == ("markupFile" in raw):
        raise CaseFormatError(f"{where}: needs exactly one of markup and markupFile")
    for field in ("markup", "markupFile", "svg", "svgFile"):
        _text_field(raw, field, where)

    if "options" in raw:
        options = raw["options"]
        if operation == "expand" or not isinstance(options, dict):
            raise CaseFormatError(f"{where}: options are not for expand")
        for key, value in options.items():
            is_text = key in ("ink", "font") and isinstance(value, str)
            # Literal markup is not run, so there are no steps to limit. A wrong number
            # is the calling program's mistake, which no case is about.
            is_limit = (
                key == "maxSteps"
                and operation != "valid"
                and isinstance(value, int)
                and not isinstance(value, bool)
                and 0 < value < 2**53
            )
            if not is_text and not is_limit:
                raise CaseFormatError(f"{where}: bad option {key}")
    for field in ("budget", "budgetLeft"):
        if field in raw and operation != "expand":
            raise CaseFormatError(f"{where}: {field} is for expand only")
    if "reviewed" in raw and not (
        isinstance(raw["reviewed"], bool) and _expected_files(raw)
    ):
        raise CaseFormatError(f"{where}: reviewed is true or false, with svgFile")


def _check_drawings(drawings: object, where: str) -> None:
    """Check what a case about a whole answer expects.

    Args:
        drawings: The field's value.
        where: The case's file and line, for messages.

    Raises:
        CaseFormatError: If it is no list of places, each with an SVG or a refusal.

    """
    if not isinstance(drawings, list):
        raise CaseFormatError(f"{where}: drawings must be a list")
    for drawing in drawings:
        match drawing:
            case {"start": start, "end": end, "svg": str(), **others} | {
                "start": start,
                "end": end,
                "svgFile": str(),
                **others,
            }:
                is_known = not others
            case {"start": start, "end": end, "refuses": code, **others}:
                is_known = not others and code in REFUSAL_CODES
            case _:
                raise CaseFormatError(f"{where}: a drawing needs svg or refuses")
        if not is_known:
            raise CaseFormatError(f"{where}: a drawing needs svg or refuses")
        _count(start)
        _count(end)


def _text_field(raw: Mapping[str, object], field: str, where: str) -> str | None:
    """Read a field that must be text when it is there.

    Args:
        raw: The case.
        field: The field's name.
        where: The case's file and line, for messages.

    Returns:
        The decoded text, or None when the case has no such field.

    Raises:
        CaseFormatError: If the field stands for something other than text.

    """
    if field not in raw:
        return None
    value = decode(raw[field], undefined=None)
    if not isinstance(value, str):
        raise CaseFormatError(f"{where}: {field} must be a string")
    return value


def _count(value: object) -> int:
    """Check a count, such as how often a ``$repeat`` piece is repeated.

    Args:
        value: The JSON value.

    Returns:
        The count, zero or more.

    Raises:
        CaseFormatError: If it is not a whole number of at least zero. ``true`` is
            refused too, although Python counts it as an integer.

    """
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise CaseFormatError(f"Bad count {value!r}")
    return value


def decode(value: object, *, undefined: object) -> object:
    """Turn a piece of case JSON into the value it stands for.

    An object with one key starting with ``$`` is a tag; anything else is itself,
    decoded all the way down.

    Args:
        value: A value as ``json.loads`` returned it.
        undefined: What to give for ``{"$undefined": true}``.

    Returns:
        The value, with new lists and dictionaries.

    Raises:
        CaseFormatError: For an unknown tag or a malformed one.

    """
    if isinstance(value, list):
        return [decode(item, undefined=undefined) for item in value]
    if not isinstance(value, dict):
        return value
    tag = next(iter(value), "")
    if len(value) != 1 or not tag.startswith("$"):
        return {key: decode(item, undefined=undefined) for key, item in value.items()}

    match tag, value[tag]:
        case "$undefined", True:
            return undefined
        case "$number", str(name) if name in SPECIAL_NUMBERS:
            return SPECIAL_NUMBERS[name]
        case "$repeat", list(pairs):
            return "".join(_repeated(pair) for pair in pairs)
        case "$fill", [item, times]:
            return [decode(item, undefined=undefined) for _ in range(_count(times))]
    raise CaseFormatError(f"Bad tag {json.dumps(value)}")


def _repeated(pair: object) -> str:
    """Give the text of one piece of a ``$repeat``.

    Args:
        pair: The piece, ``[text, times]``.

    Returns:
        The text, repeated.

    Raises:
        CaseFormatError: If the piece is not such a pair.

    """
    match pair:
        case [str(text), times]:
            return text * _count(times)
    raise CaseFormatError("$repeat needs [text, times] pairs")


def case_file_path(folder: Path, loaded: LoadedCase, file_name: str) -> Path:
    """Find a file a case names.

    Args:
        folder: The cases folder.
        loaded: The case naming the file.
        file_name: Its ``markupFile`` or ``svgFile``.

    Returns:
        The file's full path, whether or not it exists.

    Raises:
        CaseFormatError: If the name leads outside the case file's own folder.

    """
    base = (folder / loaded.file).parent.resolve()
    path = (base / file_name).resolve()
    if not path.is_relative_to(base):
        raise CaseFormatError(f"{loaded.file}: {file_name} is outside its folder")
    return path


def _read_data_file(folder: Path, loaded: LoadedCase, field: str) -> str | None:
    """Read the file a case's field names, exactly as stored.

    Args:
        folder: The cases folder.
        loaded: The case.
        field: ``markupFile`` or ``svgFile``.

    Returns:
        The file's text, or None when the case has no such field.

    """
    file_name = loaded.raw.get(field)
    if not isinstance(file_name, str):
        return None
    # Decoded from bytes: read_text() would turn "\r\n" into "\n".
    return case_file_path(folder, loaded, file_name).read_bytes().decode("utf-8")


def run_case(folder: Path, loaded: LoadedCase, library: Implementation) -> object:
    """Run one case.

    What is left of a budget below 0 counts as 0. It means that more was asked for than
    there was, and how much more depends on how an implementation puts its charges
    together.

    Args:
        folder: The cases folder, for the files the case names.
        loaded: The case.
        library: The implementation to run it with.

    Returns:
        The output, or a :class:`Refusal`; for a case with ``budgetLeft`` a
        :class:`WithBudgetLeft` with that in it.

    """
    budget = dict(DEFAULT_BUDGET)
    case_budget = loaded.raw.get("budget")
    if isinstance(case_budget, dict):
        budget.update(case_budget)
    outcome = _run_with(folder, loaded, library, budget)
    asked = loaded.raw.get("budgetLeft")
    if not isinstance(asked, dict):
        return outcome
    return WithBudgetLeft(outcome, {key: max(0, budget[key]) for key in asked})


def _run_with(
    folder: Path, loaded: LoadedCase, library: Implementation, budget: dict[str, int]
) -> object:
    """Run one case with a budget.

    Args:
        folder: As in ``run_case``.
        loaded: The case.
        library: The implementation to run it with.
        budget: The budget, which holds what is left of it afterwards.

    Returns:
        The output, or a :class:`Refusal`.

    """
    raw = loaded.raw
    options = raw.get("options")
    options = dict(options) if isinstance(options, dict) else {}
    scope = decode(raw.get("scope", {}), undefined=library.undefined)
    assert isinstance(scope, dict)

    if "expr" in raw:
        source = decode(raw["expr"], undefined=library.undefined)
        assert isinstance(source, str)
        return library.evaluate(source, scope, budget)

    markup = _read_data_file(folder, loaded, "markupFile")
    if markup is None:
        decoded = decode(raw["markup"], undefined=library.undefined)
        assert isinstance(decoded, str)
        markup = decoded
    else:
        markup = markup.strip(JAVASCRIPT_WHITESPACE)
    match raw["op"]:
        case "expand":
            return library.expand(markup, scope, budget)
        case "valid":
            return library.make_valid(markup, options)
        case "drawing":
            return library.draw(markup, scope, options)
        case _:
            return library.find_drawings(markup, scope, options)


def expected_outcome(folder: Path, loaded: LoadedCase, undefined: object) -> object:
    """Say what running a case must give.

    Args:
        folder: The cases folder, for each ``svgFile``.
        loaded: The case.
        undefined: The library's value for ``undefined``.

    Returns:
        The same as ``run_case`` when the case is met.

    """
    outcome = _expected_output(folder, loaded, undefined)
    left = loaded.raw.get("budgetLeft")
    return WithBudgetLeft(outcome, left) if isinstance(left, dict) else outcome


def _expected_output(folder: Path, loaded: LoadedCase, undefined: object) -> object:
    """Say what a case must give, without what it must leave of its budget.

    Args:
        folder: As in ``expected_outcome``.
        loaded: The case.
        undefined: The library's value for ``undefined``.

    Returns:
        The output, or a :class:`Refusal`.

    """
    refuses = loaded.raw.get("refuses")
    if isinstance(refuses, str):
        return Refusal(refuses)
    svg = _read_data_file(folder, loaded, "svgFile")
    if svg is not None:
        return svg
    drawings = loaded.raw.get("drawings")
    if isinstance(drawings, list):
        return [
            _expected_drawing(folder, loaded, drawing, undefined)
            for drawing in drawings
        ]
    field = next(field for field in OUTPUT_FIELDS if field in loaded.raw)
    return decode(loaded.raw[field], undefined=undefined)


def _expected_drawing(
    folder: Path, loaded: LoadedCase, drawing: dict[str, object], undefined: object
) -> object:
    """Say what one drawing of an answer must be.

    Args:
        folder: The cases folder.
        loaded: The case.
        drawing: The drawing's entry in the case.
        undefined: The library's value for ``undefined``.

    Returns:
        The entry, with the text of its ``svgFile``, if it names one, as its ``svg``.

    """
    file_name = drawing.get("svgFile")
    if not isinstance(file_name, str):
        return decode(drawing, undefined=undefined)
    path = case_file_path(folder, loaded, file_name)
    place = {key: value for key, value in drawing.items() if key != "svgFile"}
    # Decoded from bytes, as in _read_data_file.
    return {**place, "svg": path.read_bytes().decode("utf-8")}


def is_same(actual: object, expected: object) -> bool:
    """Compare two results the way the cases define equality.

    Plain ``==`` is not enough: in Python ``True == 1`` and ``0.0 == -0.0``, and NaN is
    not equal to itself.

    Args:
        actual: What running the case gave.
        expected: What it must give.

    Returns:
        Whether they are the same: numbers by value and sign of zero, whether written
        as ``int`` or ``float``; arrays by their items; objects by their keys, in any
        order, and values; everything else by type and value.

    """
    if isinstance(expected, WithBudgetLeft) and isinstance(actual, WithBudgetLeft):
        return actual.left == expected.left and is_same(
            actual.outcome, expected.outcome
        )
    if isinstance(expected, bool) or isinstance(actual, bool):
        return actual is expected
    if isinstance(expected, int | float):
        if not isinstance(actual, int | float):
            return False
        if math.isnan(expected):
            return math.isnan(actual)
        signs = math.copysign(1, actual) == math.copysign(1, expected)
        return actual == expected and signs
    if isinstance(expected, list):
        return (
            isinstance(actual, list)
            and len(actual) == len(expected)
            and all(map(is_same, actual, expected))
        )
    if isinstance(expected, dict):
        return (
            isinstance(actual, dict)
            and actual.keys() == expected.keys()
            and all(is_same(actual[key], value) for key, value in expected.items())
        )
    return type(actual) is type(expected) and actual == expected
