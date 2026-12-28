"""Checks the expected SVG in the shared cases with a parser that is not the library's.

The expected files were written by the library itself, so comparing the library with
them only shows that nothing changed. These tests ask whether they are right: each must
be well-formed XML, and one made from an outside SVG file must still hold the same
elements, attributes, and text as that file.
"""

import json
import re
from pathlib import Path
from xml.etree import ElementTree

import pytest

CASES = Path(__file__).resolve().parents[3] / "cases"
ORIGINALS = CASES / "suites" / "resvg"
EXPECTED = CASES / "suites" / "resvg-expected"

#: What the library puts on the root when the file does not set it.
ADDED_TO_ROOT = {"color", "font-family"}

#: A width or height the library takes off the root.
PERCENTAGE = re.compile(r"[\d.]*%")

ALL_EXPECTED = sorted(
    path for path in CASES.rglob("*.svg") if not path.is_relative_to(ORIGINALS)
)
SUITE_EXPECTED = sorted(EXPECTED.rglob("*.svg"))

#: The cases that Python's parser can't read. In the first, a comment never closes, and
#: the library can't make good XML of that. The second is good XML, but its names have a
#: letter that XML allows only since the edition of 2008, and this parser follows an
#: older one.
NOT_READ = {
    "reads-on-after-a-comment-that-never-closes",
    "keeps-a-name-past-the-basic-plane",
}

#: The finished SVG that is written in the case itself, by the case's name. An `expand`
#: case is left out, since its result is a piece of a drawing and not yet an SVG file.
INLINE_EXPECTED = {
    case["name"]: case["svg"]
    for path in sorted(CASES.rglob("*.jsonl"))
    # Split at "\n" only: splitlines() would also break at characters inside a text.
    for case in map(json.loads, path.read_text(encoding="utf-8").strip().split("\n"))
    if "svg" in case and case["op"] != "expand" and case["name"] not in NOT_READ
}


def parse(path: Path) -> ElementTree.Element:
    """Parse one of this repository's own SVG files.

    Args:
        path: The file, which is part of the repository.

    Returns:
        The root element, with entities replaced and comments left out.
    """
    # S314 is about XML from strangers; these files are reviewed and fixed.
    return ElementTree.fromstring(path.read_bytes().strip())  # noqa: S314


def meaning(
    element: ElementTree.Element,
) -> tuple[str, dict[str, str], str, str, list[object]]:
    """Reduce an element to what it means, for comparison.

    Args:
        element: The element to reduce, with everything in it.

    Returns:
        Its name, attributes, text, the text after it, and its children's meanings.
    """
    return (
        element.tag,
        dict(element.attrib),
        element.text or "",
        element.tail or "",
        [meaning(child) for child in element],
    )


def test_expected_svg_is_found() -> None:
    """An empty list would make the checks below pass without checking anything.

    A folder that was renamed would do that, and nothing else would show it.
    """
    # Arrange: the number of files in the suite, written out so that one that disappears
    # is noticed. Only the suite has a fixed number, since drawings are added from time
    # to time.
    suite_size = 115

    # Act: count what the lists for the checks below found.
    suite_found = len(SUITE_EXPECTED)
    all_found = len(ALL_EXPECTED)

    # Assert: the whole suite, and drawings besides.
    assert suite_found == suite_size
    assert all_found > suite_found


@pytest.mark.parametrize(
    "path", ALL_EXPECTED, ids=lambda path: path.relative_to(CASES).as_posix()
)
def test_expected_svg_is_well_formed(path: Path) -> None:
    """A result that is not XML does not open anywhere as a picture.

    The library wrote these files itself, so comparing its output with them can't show
    such a mistake.
    """
    # Arrange: the name a root has when it's in SVG's namespace. Without the namespace
    # it's still good XML, but no program shows it as a picture.
    svg_root = "{http://www.w3.org/2000/svg}svg"

    # Act: parse the file with Python's own XML parser. It's stricter than a browser
    # showing a page, and a mistake raises an error here.
    root = parse(path)

    # Assert: the root has that name, so the file is a picture and not only XML.
    assert root.tag == svg_root


@pytest.mark.parametrize("name", INLINE_EXPECTED)
def test_expected_svg_written_in_a_case_is_well_formed(name: str) -> None:
    """The small cases hold the odd inputs, where broken XML is most likely.

    Such a result was once recorded as right, because nothing read these cases as XML.
    """
    # Arrange: the result as bytes, as a program opening the file would get it, so half
    # of an emoji fails here too.
    content = INLINE_EXPECTED[name].encode()

    # Act: parse it. Broken XML raises an error here.
    root = ElementTree.fromstring(content)  # noqa: S314

    # Assert: it's an element with a name. Some of these cases have no svg element on
    # purpose, so what the root is can't be asked.
    assert root.tag


@pytest.mark.parametrize(
    "path", SUITE_EXPECTED, ids=lambda path: path.relative_to(EXPECTED).as_posix()
)
def test_expected_svg_keeps_the_meaning_of_the_original(path: Path) -> None:
    """Only the changes the library makes on purpose, all on the root, may differ.

    Anything else would be the library changing someone's picture.
    """
    # Arrange: the original and the result, with the library's own changes to the root
    # undone: the color and fonts it adds, and a size in percent it takes off.
    original = parse(ORIGINALS / path.relative_to(EXPECTED))
    result = parse(path)
    for name in ADDED_TO_ROOT - original.attrib.keys():
        del result.attrib[name]
    for name in ("width", "height"):
        if PERCENTAGE.fullmatch(original.get(name, "")):
            del original.attrib[name]

    # Act and Assert: the same elements, attributes, and text, all the way down.
    # Comparing the files as text would report every quote and space, and comparing only
    # the root would miss everything inside it.
    assert meaning(result) == meaning(original)
