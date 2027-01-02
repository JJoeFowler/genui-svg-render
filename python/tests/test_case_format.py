"""The checks on the shared case files, and how their results are compared.

A runner that skipped a case it could not read would pass while testing nothing, so
each way a file can break the format must stop the run. These are tests of the reader
itself, so they cannot be shared cases.
"""

import json
import math
from dataclasses import replace
from pathlib import Path

import pytest
from case_format import (
    CaseFormatError,
    Implementation,
    LoadedCase,
    Refusal,
    WithBudgetLeft,
    decode,
    expected_outcome,
    is_same,
    load_cases,
    run_case,
)

CASES_FOLDER = Path(__file__).parent.parent.parent / "cases"

# A case that is in order, to build broken ones from.
GOOD: dict[str, object] = {
    "name": "adds",
    "guards": "sums break",
    "expr": "1+1",
    "value": 2,
}

# Stands in for the library's own value for JavaScript's undefined.
UNDEFINED = object()


def write_files(folder: Path, files: dict[str, str]) -> None:
    """Write files under a folder, making the folders they need.

    Args:
        folder: The cases folder to fill.
        files: Each file's text, by its path relative to the folder.

    """
    for name, text in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="")


def lines(*cases: dict[str, object]) -> str:
    """Write cases as the text of a ``.jsonl`` file.

    Args:
        *cases: The cases, in order.

    Returns:
        One line of JSON for each.

    """
    return "".join(f"{json.dumps(case)}\n" for case in cases)


def only_case(folder: Path, files: dict[str, str]) -> LoadedCase:
    """Write files and load the one case they hold.

    Args:
        folder: The cases folder to fill.
        files: The files, as for ``write_files``.

    Returns:
        The case.

    """
    write_files(folder, files)
    [loaded] = load_cases(folder)
    return loaded


# Answers with what it was given, so a test can see what a case passed to it.
ECHO = Implementation(
    undefined=UNDEFINED,
    evaluate=lambda source, scope, budget: [source, scope, budget],
    expand=lambda markup, scope, budget: [markup, scope, budget],
    make_valid=lambda markup, options: [markup, options],
    draw=lambda markup, _scope, options: f"{markup} {options['ink']}",
    find_drawings=lambda answer, scope, options: [answer, scope, options],
)


def test_load_cases_with_a_case_in_order_returns_it(tmp_path: Path) -> None:
    """A good case is read, and the README beside it is not a case.

    The control for the tests below: what they break is otherwise accepted.
    """
    # Arrange: one good case, and beside it a README, which the real folder has too and
    # which must not be taken for a case or for a stray file.
    write_files(tmp_path, {"a.jsonl": lines(GOOD), "README.md": "x"})

    # Act: load the folder with every check on, the same way the real cases are loaded.
    cases = load_cases(tmp_path)

    # Assert: the one case, by its name. If this failed, the errors expected in the
    # tests below could come from anything.
    assert [loaded.name for loaded in cases] == ["adds"]


def test_load_cases_with_a_license_under_suites_leaves_it_out(tmp_path: Path) -> None:
    """The license of files from another project stays beside them, and is no case.

    Refusing it would push someone to delete it, and then the files would be here
    without the terms they came with.
    """
    # Arrange: a suite with one case and, in the suite's own folder, its license. A
    # license anywhere else is refused, which a test below checks.
    write_files(
        tmp_path,
        {"suites/s.jsonl": lines(GOOD), "suites/s/LICENSE-MIT": "text"},
    )

    # Act: load the folder, which refuses every kind of file it doesn't know.
    cases = load_cases(tmp_path)

    # Assert: the one case, and no error. Reading the license as a case, or refusing it,
    # would each stop the run.
    assert [loaded.file for loaded in cases] == ["suites/s.jsonl"]


# A line separator inside a string must not end the line; str.splitlines() would.
def test_load_cases_with_a_line_separator_in_a_string_reads_one_case(
    tmp_path: Path,
) -> None:
    """Only a line feed ends a case, as in the TypeScript reader.

    Python's own way of splitting lines breaks at more characters than that, so the two
    readers would disagree about the same file.
    """
    # Arrange: a case whose source holds U+2028 itself and not its JSON escape, since
    # the escape is plain ASCII and would never be split.
    case = {**GOOD, "expr": "'\u2028'"}
    text = json.dumps(case, ensure_ascii=False) + "\n"
    write_files(tmp_path, {"a.jsonl": text})

    # Act: load it, expecting exactly one case. Two halves of a line wouldn't be JSON.
    [loaded] = load_cases(tmp_path)

    # Assert: the character arrived. Dropping it would also give one case, but not the
    # one that was written.
    assert loaded.raw["expr"] == "'\u2028'"


# Each of these would otherwise leave a case, or part of one, silently untested.
@pytest.mark.parametrize(
    ("files", "message"),
    [
        pytest.param(
            {"a.jsonl": lines({**GOOD, "valeu": 3})},
            "unknown field valeu",
            id="unknown-field",
        ),
        pytest.param(
            {"a.jsonl": lines(GOOD, GOOD)}, "repeated name adds", id="repeated-name"
        ),
        pytest.param(
            {"a.jsonl": lines(GOOD), "b.jsonl": ""},
            "holds no cases",
            id="file-with-no-cases",
        ),
        pytest.param({"a.jsonl": "{\n"}, "a.jsonl:1: not JSON", id="not-json"),
        pytest.param(
            {"a.jsonl": lines({"name": "a", "guards": "g", "expr": "1"})},
            "exactly one expected result",
            id="no-expected-result",
        ),
        pytest.param(
            {"a.jsonl": lines(GOOD), "b.genui": "<svg/>"},
            "no case names it",
            id="drawing-no-case-names",
        ),
        pytest.param(
            {"a.jsonl": lines(GOOD), "b.json": "[]"},
            "not a kind of file",
            id="file-of-another-kind",
        ),
        pytest.param(
            {"a.jsonl": lines(GOOD), "LICENSE-MIT": "text"},
            "not a kind of file",
            id="license-outside-suites",
        ),
        pytest.param(
            {
                "a.jsonl": lines(
                    {
                        "name": "b",
                        "guards": "g",
                        "op": "drawing",
                        "markupFile": "b.genui",
                        "refuses": "syntax",
                    }
                )
            },
            "does not exist",
            id="named-file-that-is-missing",
        ),
        pytest.param(
            {
                "sub/a.jsonl": lines(
                    {
                        "name": "b",
                        "guards": "g",
                        "op": "drawing",
                        "markupFile": "../b.genui",
                        "refuses": "syntax",
                    }
                ),
                "b.genui": "<svg/>",
            },
            "outside its folder",
            id="named-file-outside-its-folder",
        ),
        pytest.param(
            {
                "a.jsonl": lines(
                    {
                        "name": "b",
                        "guards": "g",
                        "op": "drawing",
                        "markup": "<svg/>",
                        "options": {"maxSteps": "5"},
                        "refuses": "syntax",
                    }
                )
            },
            "bad option maxSteps",
            id="limit-on-steps-written-as-a-text",
        ),
        pytest.param(
            {
                "a.jsonl": lines(
                    {
                        "name": "b",
                        "guards": "g",
                        "op": "valid",
                        "markup": "<svg/>",
                        "options": {"maxSteps": 5},
                        "refuses": "syntax",
                    }
                )
            },
            "bad option maxSteps",
            id="limit-on-steps-for-literal-markup",
        ),
        pytest.param(
            {
                "a.jsonl": lines(
                    {"name": "c", "guards": "g", "expr": "1", "refuses": "no"}
                )
            },
            "unknown refusal code",
            id="unknown-refusal-code",
        ),
        pytest.param(
            {
                "a.jsonl": lines(
                    {
                        "name": "d",
                        "guards": "g",
                        "op": "drawing",
                        "markup": "<svg/>",
                        "svg": "<svg/>",
                        "budget": {"steps": 1},
                    }
                )
            },
            "budget is for expand only",
            id="budget-on-a-drawing",
        ),
        pytest.param(
            {
                "a.jsonl": lines(
                    {
                        "name": "d",
                        "guards": "g",
                        "op": "drawing",
                        "markup": "<svg/>",
                        "svg": "<svg/>",
                        "budgetLeft": {"steps": 1},
                    }
                )
            },
            "budgetLeft is for expand only",
            id="budget-left-of-a-drawing",
        ),
        pytest.param(
            {
                "a.jsonl": lines(
                    {
                        "name": "d",
                        "guards": "g",
                        "expr": "1",
                        "value": 1,
                        "budgetLeft": {},
                    }
                )
            },
            "budgetLeft is empty",
            id="budget-left-that-says-nothing",
        ),
        pytest.param(
            {
                "a.jsonl": lines(
                    {
                        "name": "d",
                        "guards": "g",
                        "expr": "1",
                        "value": 1,
                        "budgetLeft": {"depth": 1},
                    }
                )
            },
            "unknown budgetLeft field depth",
            id="budget-left-with-an-unknown-field",
        ),
        pytest.param(
            {
                "a.jsonl": lines(
                    {
                        "name": "e",
                        "guards": "g",
                        "op": "answer",
                        "markup": "<svg/>",
                        "svg": "<svg/>",
                    }
                )
            },
            "an answer, and nothing else, gives drawings",
            id="answer-that-expects-one-svg",
        ),
        pytest.param(
            {
                "a.jsonl": lines(
                    {
                        "name": "f",
                        "guards": "g",
                        "op": "answer",
                        "markup": "<svg/>",
                        "drawings": [{"start": 0, "end": 6}],
                    }
                )
            },
            "needs svg or refuses",
            id="drawing-of-an-answer-without-a-result",
        ),
        pytest.param(
            {
                "a.jsonl": lines(
                    {
                        "name": "i",
                        "guards": "g",
                        "op": "answer",
                        "markup": "<svg/>",
                        "drawings": [
                            {"start": 0, "end": 6, "svg": "<svg/>", "svgFile": "i.svg"}
                        ],
                    }
                ),
                "i.svg": "<svg/>",
            },
            "needs svg or refuses",
            id="drawing-of-an-answer-with-two-results",
        ),
        pytest.param(
            {
                "a.jsonl": lines(
                    {
                        "name": "j",
                        "guards": "g",
                        "op": "answer",
                        "markup": "<svg/>",
                        "drawings": [{"start": 0, "end": 6, "svgFile": "j.svg"}],
                    }
                )
            },
            "j.svg does not exist",
            id="drawing-of-an-answer-whose-file-is-missing",
        ),
        pytest.param(
            {
                "a.jsonl": lines(
                    {
                        "name": "h",
                        "guards": "g",
                        "op": "valid",
                        "markup": "<svg/>",
                        "scope": {"x": 1},
                        "svg": "<svg/>",
                    }
                )
            },
            "literal markup has no scope",
            id="scope-for-literal-markup",
        ),
        pytest.param({}, "No cases found", id="no-file-at-all"),
    ],
)
def test_load_cases_with_a_broken_file_raises(
    tmp_path: Path, files: dict[str, str], message: str
) -> None:
    """A folder that breaks the format stops the run and says why.

    A case that is skipped looks just like one that passed, so nobody would ever find
    out from the results.
    """
    # Arrange: a folder with this case's one mistake. Where a second file is needed,
    # it's a good one, so it can't be what is refused.
    write_files(tmp_path, files)

    # Act and Assert: loading raises the error made for this, with a message that names
    # the mistake. Another message would mean that the folder was refused for something
    # else.
    with pytest.raises(CaseFormatError, match=message):
        load_cases(tmp_path)


def test_load_cases_with_the_repository_cases_reads_them() -> None:
    """The real folder is in order for this reader too, not only for TypeScript's.

    A file that one reader accepts and the other refuses would let the two packages be
    tested against different cases.
    """
    # Arrange: the two kinds of case the folder is known to hold, written out here so
    # that losing a whole kind can't go unnoticed.
    kinds = {"expr", "op"}

    # Act: load the real folder. The reader raises an error for anything it can't use,
    # so finishing at all is most of the test.
    cases = load_cases(CASES_FOLDER)

    # Assert: there is at least one case of each kind. This doesn't count them, so
    # adding or removing a case needs no change here.
    assert {kind for kind in kinds for loaded in cases if kind in loaded.raw} == kinds


@pytest.mark.parametrize(
    "tagged",
    [
        # A misspelled tag read as a plain object would change what a case tests.
        pytest.param({"$undefned": True}, id="unknown-tag"),
        pytest.param({"$number": "1"}, id="ordinary-number"),
        pytest.param({"$fill": [0, -1]}, id="negative-count"),
        pytest.param({"$fill": [0, True]}, id="boolean-count"),
        pytest.param({"$repeat": [["x"]]}, id="piece-without-a-count"),
    ],
)
def test_decode_with_a_bad_tag_raises(tagged: dict[str, object]) -> None:
    """A tag the format does not have is refused rather than taken as data.

    The case would still run, only with a different input, and could pass without
    testing what it says.
    """
    # Arrange: the tag in the table above.

    # Act and Assert: decoding raises the error made for this. Returning anything would
    # let the case run with a value its author didn't mean.
    with pytest.raises(CaseFormatError):
        decode(tagged, undefined=UNDEFINED)


def test_run_case_with_an_answer_in_files_reads_its_markup_and_drawings(
    tmp_path: Path,
) -> None:
    """A whole answer and the drawings in it can be files of their own.

    Both are too long for one line of a case file.
    """
    # Arrange: an answer in a file, with a line break around it that isn't part of it,
    # and two drawings, of which only the first is in a file.
    loaded = only_case(
        tmp_path,
        {
            "a.jsonl": lines(
                {
                    "name": "a",
                    "guards": "g",
                    "op": "answer",
                    "markupFile": "a.genui",
                    "reviewed": True,
                    "drawings": [
                        {"start": 0, "end": 2, "svgFile": "a-1.svg"},
                        {"start": 2, "end": 4, "refuses": "syntax"},
                    ],
                }
            ),
            "a.genui": "\n<svg/>\n",
            "a-1.svg": "<svg/>",
        },
    )

    # Act: run it with the stand-in, which answers with what it was given, and read what
    # the case expects.
    output = run_case(tmp_path, loaded, ECHO)
    expected = expected_outcome(tmp_path, loaded, UNDEFINED)

    # Assert: the library gets the answer without the line breaks, and the first drawing
    # has the text of its file in place of the file's name. Loading it at all shows that
    # both files count as named by a case.
    assert output == ["<svg/>", {}, {}]
    assert expected == [
        {"start": 0, "end": 2, "svg": "<svg/>"},
        {"start": 2, "end": 4, "refuses": "syntax"},
    ]


def test_run_case_with_an_expression_passes_its_decoded_parts_on(
    tmp_path: Path,
) -> None:
    """The source, scope and budget all reach the library.

    One silently dropped would change what the case tests.
    """
    # Arrange: a case that uses each part in the form that needs work: a source written
    # as a repetition, a value with a tag, and a budget that sets only the size.
    loaded = only_case(
        tmp_path,
        {
            "a.jsonl": lines(
                {
                    "name": "a",
                    "guards": "g",
                    "expr": {"$repeat": [["x", 2]]},
                    "scope": {"x": {"$undefined": True}},
                    "budget": {"size": 5},
                    "value": 0,
                }
            )
        },
    )

    # Act: run it with the stand-in, which answers with what it was given. The real
    # library would show only a result, not what led to it.
    output = run_case(tmp_path, loaded, ECHO)

    # Assert: the source was written out, the tag became the library's own undefined,
    # and the budget has the case's size and the usual steps.
    assert output == ["xx", {"x": UNDEFINED}, {"steps": 8_000_000, "size": 5}]


@pytest.mark.parametrize(
    ("size_spent", "size_left"),
    [(2, 3), pytest.param(9, 0, id="more-than-there-was")],
)
def test_run_case_with_budget_left_gives_what_is_left(
    tmp_path: Path, size_spent: int, size_left: int
) -> None:
    """What is left is the only sign of work that one package pays for and one doesn't.

    A number below 0 only says that it ran out.
    """
    # Arrange: a case with a budget and what must be left of it, and a stand-in that
    # takes a fixed amount from the budget and then refuses.
    left = {"steps": 70, "size": size_left}
    loaded = only_case(
        tmp_path,
        {
            "a.jsonl": lines(
                {
                    "name": "a",
                    "guards": "g",
                    "expr": "x",
                    "budget": {"steps": 100, "size": 5},
                    "refuses": "syntax",
                    "budgetLeft": left,
                }
            )
        },
    )

    def spend_and_refuse(
        _source: str, _scope: dict[str, object], budget: dict[str, int]
    ) -> Refusal:
        """Take 30 steps and some size.

        Args:
            budget: The budget to take them from.

        Returns:
            A refusal.

        """
        budget["steps"] -= 30
        budget["size"] -= size_spent
        return Refusal("syntax")

    # Act: run it, and read what it expects.
    actual = run_case(tmp_path, loaded, replace(ECHO, evaluate=spend_and_refuse))
    expected = expected_outcome(tmp_path, loaded, UNDEFINED)

    # Assert: both say what is left beside the refusal, and another number is no match.
    assert actual == WithBudgetLeft(Refusal("syntax"), left)
    assert is_same(actual, expected)
    assert not is_same(actual, WithBudgetLeft(Refusal("syntax"), {**left, "steps": 1}))


def test_run_case_with_a_drawing_in_a_file_trims_it_and_passes_the_options(
    tmp_path: Path,
) -> None:
    """A renderer's input reaches it as a reply holds it, and its output is compared.

    The expected file is not trimmed: its bytes are the result.
    """
    # Arrange: a markup file with blank space around it, one of them a character that
    # only JavaScript calls whitespace, and an expected file ending in "\r\n".
    loaded = only_case(
        tmp_path,
        {
            "a.jsonl": lines(
                {
                    "name": "a",
                    "guards": "g",
                    "op": "drawing",
                    "markupFile": "a.genui",
                    "options": {"ink": "red", "maxSteps": 5},
                    "svgFile": "a.svg",
                }
            ),
            "a.genui": "\ufeff\n <svg/> \n",
            "a.svg": "<svg/> red\r\n",
        },
    )

    # Act: run it with the stand-in, whose output shows both the markup and the option,
    # and read the expected file separately.
    actual = run_case(tmp_path, loaded, ECHO)
    expected = expected_outcome(tmp_path, loaded, UNDEFINED)

    # Assert: the markup lost its blank space, the option arrived, and the expected text
    # still ends in "\r\n". Trimming that one too would hide a real difference in a
    # renderer's output.
    assert actual == "<svg/> red"
    assert expected == "<svg/> red\r\n"


def test_expected_outcome_with_a_refusal_names_its_reason(tmp_path: Path) -> None:
    """A case that must be refused is never mistaken for one with an output.

    The reason counts as well: a drawing refused for the wrong reason may be one that
    should have been drawn.
    """
    # Arrange: a case that expects a refusal and has no other result, so there is only
    # one right way to read it.
    loaded = only_case(
        tmp_path,
        {
            "a.jsonl": lines(
                {"name": "a", "guards": "g", "expr": "x", "refuses": "unknown-name"}
            )
        },
    )

    # Act: read what it expects, without running anything. A mistake here would make
    # every refusal case check the wrong thing.
    expected = expected_outcome(tmp_path, loaded, UNDEFINED)

    # Assert: a refusal with its code, and not the code as plain text, which a drawing
    # could also give as its output.
    assert expected == Refusal("unknown-name")


# Python's own == calls some of these equal, or unequal, where the cases do not.
@pytest.mark.parametrize(
    ("actual", "expected", "same"),
    [
        pytest.param(3.0, 3, True, id="whole-float-and-int"),
        pytest.param(math.nan, math.nan, True, id="nan-and-nan"),
        pytest.param(0.0, -0.0, False, id="zero-and-negative-zero"),
        pytest.param(True, 1, False, id="true-and-one"),
        pytest.param(1, True, False, id="one-and-true"),
        pytest.param([0.0], [-0.0], False, id="zeros-in-lists"),
        pytest.param([1], [1, 2], False, id="lists-of-other-lengths"),
        pytest.param({"a": 1, "b": 2}, {"b": 2, "a": 1}, True, id="other-key-order"),
        pytest.param({"a": None}, {}, False, id="extra-key"),
        pytest.param(None, UNDEFINED, False, id="null-and-undefined"),
        pytest.param("a", Refusal("a"), False, id="text-and-refusal"),
    ],
)
def test_is_same_with_values_python_confuses_tells_them_apart(
    actual: object, expected: object, same: bool
) -> None:
    """Results are compared as the format says, not as Python's ``==`` does.

    With ``==``, a library that returned 1 where JavaScript gives true would pass, and
    the right answer for a result that isn't a number would fail.
    """
    # Arrange: the two values in the table above.

    # Act: compare them with the function that decides whether every shared case passes.
    result = is_same(actual, expected)

    # Assert: the answer the format gives. It's compared with "is" so that a value that
    # only counts as true doesn't pass for True.
    assert result is same
