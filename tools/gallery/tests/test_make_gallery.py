"""Checks the picture gallery: its pages, its links, and the script that writes them.

The first tests look at the gallery as it is in the repository. The others build a small
repository of their own, to try what the real one doesn't have yet, such as a moving
picture that stands for several still ones.
"""

import importlib.util
import json
import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Final

import pytest

# Loaded from its file, the same way it runs, because the tools aren't a package.
TOOL_PATH: Final = Path(__file__).resolve().parents[1] / "make_gallery.py"
_SPECIFICATION = importlib.util.spec_from_file_location("make_gallery", TOOL_PATH)
if _SPECIFICATION is None or _SPECIFICATION.loader is None:
    raise ImportError(name=TOOL_PATH.stem, path=str(TOOL_PATH))
if TYPE_CHECKING:
    # mypy checks the tests against the script itself.
    import make_gallery
else:
    make_gallery = importlib.util.module_from_spec(_SPECIFICATION)
    sys.modules["make_gallery"] = make_gallery
    _SPECIFICATION.loader.exec_module(make_gallery)

from make_gallery import (  # noqa: E402  The script must be loaded from its file first.
    CHANGED,
    CODE,
    DARK,
    END,
    LENGTHS,
    LIST,
    RAW,
    START,
    GalleryError,
    find_strays,
    main,
    make_files,
)

ROOT = Path(__file__).resolve().parents[3]
CASES = ROOT / "cases"

#: The pages that show pictures.
PAGES = (
    *("README.md", "docs/gallery.md", "python/README.md", "typescript/README.md"),
    LENGTHS,
    *(f"docs/gallery/{path.name}" for path in (ROOT / "docs/gallery").glob("*.md")),
)

#: A link with a full address: to a file as GitHub gives it out by itself, which shows a
#: picture full size, or to its code.
FULL_LINK = re.compile(rf"""(?:{re.escape(RAW)}|{re.escape(CODE)})([^\s")]+)""")

#: A link to a file of the cases, with a full address or from a page in docs/gallery/.
CASE_LINK = re.compile(
    rf"""(?:\]\(|href=")(?:\.\./\.\./|{re.escape(RAW)}|{re.escape(CODE)})"""
    r"""(cases/[^")]+\.(?:svg|genui))"""
)

#: A small picture with the root the library writes, and its color once more inside.
PICTURE = (
    '<svg viewBox="0 0 20 10" xmlns="http://www.w3.org/2000/svg" color="#1f2937">'
    '<text color="#1f2937">A</text></svg>'
)


#: What stands beside the koi pond if we changed it. ChatGPT drew it in two pictures.
CHANGED_BY_US = "**ChatGPT drew the original pictures. This is our changed version.**"


def make_repository(root: Path, pond: dict[str, object]) -> None:
    """Write a small repository with two drawings of one subject.

    Args:
        root: An empty folder.
        pond: Fields for the first drawing, a koi pond in two pictures, in place of the
            usual ones or beside them.
    """
    pond_line: dict[str, object] = {
        "name": "koi-pond",
        "title": "Koi pond",
        "shows": "Three koi.",
        "subject": "life",
        "columns": 2,
        **pond,
    }
    sun_line = {
        "name": "sun",
        "title": "The sun",
        "shows": "A sun.",
        "subject": "life",
    }
    subject = {"id": "life", "title": "Life", "about": "Koi.", "preview": ["koi-pond"]}
    files = {
        LIST: json.dumps(
            {
                "frontPage": [["koi-pond", "sun"]],
                "subjects": [subject],
                "drawings": [pond_line, sun_line],
            }
        ),
        "README.md": f"before\n{START}\nold\n{END}\nafter\n",
        "cases/gallery/koi-pond.genui": "<svg/>",
        "cases/gallery/koi-pond-1.svg": PICTURE,
        "cases/gallery/koi-pond-2.svg": PICTURE,
        "cases/gallery/sun.genui": "<svg/>",
        "cases/gallery/sun.svg": PICTURE,
    }
    for path, text in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text, encoding="utf-8")


def add_changed_pond(root: Path) -> None:
    """Add a version of the koi pond that we changed, in a single picture."""
    (root / CHANGED).mkdir(parents=True)
    (root / CHANGED / "koi-pond.genui").write_text("<svg/>", encoding="utf-8")
    (root / CHANGED / "koi-pond.svg").write_text(PICTURE, encoding="utf-8")


def test_the_pages_match_the_list() -> None:
    """Guards against a list or a drawing that changed without running the script."""
    # Act: work out every file again from the list.
    files = make_files(ROOT)

    # Assert: each one is on disk, byte for byte, and none is left from before. Only the
    # names are compared, because a whole page would make the message unreadable.
    outdated = [
        path
        for path, text in files.items()
        if not (ROOT / path).is_file()
        or (ROOT / path).read_bytes() != text.encode("utf-8")
    ]
    assert outdated == []
    assert find_strays(ROOT, files) == []


def test_a_page_left_from_before_stops_the_run_before_it_writes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Guards against a failed run that has already changed half of the pages."""
    # Arrange: the page of a subject that is no longer in the list.
    make_repository(tmp_path, {})
    (tmp_path / "docs/gallery").mkdir(parents=True, exist_ok=True)
    stray = tmp_path / "docs/gallery/fish.md"
    stray.write_text("# Fish\n", encoding="utf-8")
    front_page = (tmp_path / "README.md").read_bytes()

    # Act
    status = main(tmp_path)

    # Assert: the page is named, and nothing was written.
    assert status == 1
    assert "docs/gallery/fish.md" in capsys.readouterr().err
    assert (tmp_path / "README.md").read_bytes() == front_page
    assert not (tmp_path / "docs/gallery.md").exists()

    # Act again, without the page: now everything is written.
    stray.unlink()
    assert main(tmp_path) == 0
    assert (tmp_path / "docs/gallery.md").exists()


def test_the_gallery_has_every_drawing_and_no_other() -> None:
    """Guards against a drawing that is tested but that nobody gets to see."""
    # Arrange: all the gallery could show. The original files of the suite, and their
    # versions as a template, are left out, because their result stands for them.
    folders = (CASES / "drawings", CASES / "gallery")
    drawings = {p for folder in folders for p in folder.glob("*.*")}
    drawings = {path for path in drawings if path.suffix in (".svg", ".genui")}
    results = set((CASES / "suites" / "resvg-expected").rglob("*.svg"))
    expected = {path.relative_to(ROOT).as_posix() for path in drawings | results}

    # Act: read which files the pages of the gallery link to.
    shown = {
        link
        for page in (ROOT / "docs/gallery").glob("*.md")
        for link in CASE_LINK.findall(page.read_text(encoding="utf-8"))
    }

    # Assert: there are drawings at all, and the pages have exactly those. One they lack
    # would never be looked at, and one that is gone would be a broken picture.
    assert expected
    assert shown == expected


def test_every_link_with_a_full_address_is_a_file_of_the_repository() -> None:
    """Guards against a picture or its code that opens an error when it's clicked."""
    # Arrange: the check of the Markdown looks at links inside the repository only, and
    # these have a full address.
    links = [
        (page, link)
        for page in PAGES
        for link in FULL_LINK.findall((ROOT / page).read_text(encoding="utf-8"))
    ]

    # Act: look for each file.
    missing = [(page, link) for page, link in links if not (ROOT / link).is_file()]

    # Assert: the front page, the packages' pages and the gallery's have such links, and
    # each one names a file that is there. The gallery's first page has none, and
    # neither has the one about lengths, which only leads to places in the gallery.
    assert {page for page, _ in links} == {*PAGES} - {"docs/gallery.md", LENGTHS}
    assert missing == []


def test_one_moving_picture_instead_of_several_still_ones(tmp_path: Path) -> None:
    """Guards against a moving version shown once for each picture it stands for."""
    # Arrange: ChatGPT drew two pictures, and ours shows both, one after the other.
    make_repository(tmp_path, {"changed": {"show": "instead", "moves": True}})
    add_changed_pond(tmp_path)

    # Act: work out the pages.
    files = make_files(tmp_path)

    # Assert: ours is there once on each page, and ChatGPT's two are links only. The
    # page of the subject says who did what.
    page = files["docs/gallery/life.md"]
    assert page.count(f'<img src="../../{CHANGED}/koi-pond.svg"') == 1
    assert '<img src="../../cases/gallery/koi-pond' not in page
    assert CHANGED_BY_US + " We added the movement." in page
    for number in (1, 2):
        assert f"[{number}]({RAW}cases/gallery/koi-pond-{number}.svg)" in page
    assert files["README.md"].count(f'<img src="{CHANGED}/koi-pond.svg"') == 1
    assert "**One of the drawings moves by itself.**" in files["docs/gallery.md"]


def test_a_moving_picture_beside_the_still_ones(tmp_path: Path) -> None:
    """Guards against a version beside ChatGPT's that takes its place after all."""
    # Arrange: the same two pictures, and ours is only shown with them.
    make_repository(tmp_path, {"changed": {"show": "beside", "moves": True}})
    add_changed_pond(tmp_path)

    # Act: work out the pages.
    files = make_files(tmp_path)

    # Assert: the gallery has all three, and the front page ChatGPT's two.
    page = files["docs/gallery/life.md"]
    assert page.count('<img src="../../cases/gallery/koi-pond-') == 2
    assert page.count(f'<img src="../../{CHANGED}/koi-pond.svg"') == 1
    assert files["README.md"].count('<img src="cases/gallery/koi-pond-') == 2
    assert CHANGED not in files["README.md"]


def test_the_front_page_keeps_the_text_around_the_pictures(tmp_path: Path) -> None:
    """Guards against a run that loses a part of README.md, or grows it each time."""
    # Arrange: a repository, with its README.md written once.
    make_repository(tmp_path, {})
    first = make_files(tmp_path)["README.md"]
    (tmp_path / "README.md").write_bytes(first.encode("utf-8"))

    # Act: work it out again from the result.
    second = make_files(tmp_path)["README.md"]

    # Assert: only what stood between the comments was replaced, and nothing was added.
    assert first.startswith(f"before\n{START}\n")
    assert first.endswith(f"\n{END}\nafter\n")
    assert "old" not in first
    assert second == first


def test_a_drawing_alone_in_its_row_takes_the_full_width(tmp_path: Path) -> None:
    """Guards against a comic on the front page whose text is too small to read."""
    # Arrange: the sun has a row of its own, and the koi pond shares the next one.
    make_repository(tmp_path, {"changed": {"show": "instead", "moves": True}})
    add_changed_pond(tmp_path)
    gallery = json.loads((tmp_path / LIST).read_text(encoding="utf-8"))
    gallery["frontPage"] = [["sun"], ["koi-pond", "sun"]]
    (tmp_path / LIST).write_text(json.dumps(gallery), encoding="utf-8")

    # Act: work out the front page.
    page = make_files(tmp_path)["README.md"]

    # Assert: one cell across both columns with a large picture, then two halves.
    wide, halves = page.split("</tr>")[:2]
    assert wide.count("<td ") == 1
    assert 'colspan="2"' in wide
    assert 'width="800"' in wide
    assert halves.count('<td width="50%"') == 2
    assert halves.count('width="390"') == 2


def test_the_drawings_that_move_come_first(tmp_path: Path) -> None:
    """Guards against a moving drawing that nobody finds between the still ones."""
    # Arrange: the list begins with the still koi pond, and the sun moves.
    make_repository(tmp_path, {})
    gallery = json.loads((tmp_path / LIST).read_text(encoding="utf-8"))
    gallery["drawings"][1]["moves"] = True
    (tmp_path / LIST).write_text(json.dumps(gallery), encoding="utf-8")

    # Act: work out the page of the subject.
    page = make_files(tmp_path)["docs/gallery/life.md"]

    # Assert: the contents and the page have a heading for each kind, moving first.
    order = [
        *("**Drawings that move**", "- [The sun]"),
        *("**Still drawings**", "- [Koi pond]"),
        *("## Drawings that move", "### The sun"),
        *("## Still drawings", "### Koi pond"),
    ]
    places = [page.index(text) for text in order]
    assert places == sorted(places)


def test_the_gallery_says_whose_movement_it_is(tmp_path: Path) -> None:
    """Guards against giving ChatGPT the credit for what we added, or the reverse."""
    # Arrange: the sun moves as ChatGPT wrote it, and we made the pond move.
    make_repository(
        tmp_path, {"changed": {"show": "instead", "moves": True, "what": "It ripples."}}
    )
    add_changed_pond(tmp_path)
    gallery = json.loads((tmp_path / LIST).read_text(encoding="utf-8"))
    gallery["drawings"][1]["moves"] = True
    (tmp_path / LIST).write_text(json.dumps(gallery), encoding="utf-8")

    # Act: work out the gallery's first page.
    page = make_files(tmp_path)["docs/gallery.md"]

    # Assert: the sun is named as ChatGPT's own. The pond is counted as ours, and stands
    # with those made of several pictures, because ChatGPT drew it in two.
    by_chatgpt = page.partition("Only one moved from the start, as ChatGPT wrote it: ")[
        2
    ]
    assert by_chatgpt.startswith("[The sun]")
    assert "We added the movement to 1 that" in page
    several = page.partition("**Several pictures became one.**")[2].partition("\n")[0]
    assert several.endswith(": [Koi pond](gallery/life.md#koi-pond).")


def test_every_drawing_we_set_in_motion_is_listed_once_with_how() -> None:
    """Guards against a moving drawing whose movement nobody explains."""
    # Arrange: the drawings of the real list that we made move.
    drawings = json.loads((ROOT / LIST).read_text(encoding="utf-8"))["drawings"]
    ours = [d["title"] for d in drawings if d.get("changed", {}).get("moves")]

    # Act: read the three lists on the gallery's first page.
    page = (ROOT / "docs/gallery.md").read_text(encoding="utf-8")
    ways = re.findall(r"^- \*\*[^*]+\*\* [^\[\n]+: (\[.*)\.$", page, re.M)

    # Assert: each list has some, and together they name every drawing once.
    assert len(ways) == 3
    titles = [title for way in ways for title in re.findall(r"\[([^\]]+)\]\(", way)]
    assert sorted(titles) == sorted(ours)


def test_the_gallery_says_when_a_template_was_changed(tmp_path: Path) -> None:
    """Guards against a page that gives our words for ChatGPT's own."""
    # Arrange: of the two drawings, one has a template that we changed.
    make_repository(tmp_path, {"edited": "We put another pond in it."})

    # Act
    page = make_files(tmp_path)["docs/gallery/life.md"]

    # Assert: it says so, and only the other drawing's template is called ChatGPT's.
    pond, _, sun = page.partition("### The sun")
    assert CHANGED_BY_US + " We put another pond in it." in pond
    assert "[the changed template](../../cases/gallery/koi-pond.genui)" in pond
    assert "what ChatGPT wrote" not in pond
    assert "[what ChatGPT wrote](../../cases/gallery/sun.genui)" in sun


def test_a_changed_drawing_leads_to_the_pictures_from_before(tmp_path: Path) -> None:
    """Guards against a reader who wonders why ChatGPT's pictures differ from ours."""
    # Arrange: a pond in two pictures, and our version that is shown instead of them.
    what = "We put both pictures into one."
    make_repository(tmp_path, {"changed": {"show": "instead", "what": what}})
    add_changed_pond(tmp_path)

    # Act
    page = make_files(tmp_path)["docs/gallery/life.md"]

    # Assert: what we did, and then both pictures, named as those from before.
    first, second = (f"{RAW}cases/gallery/koi-pond-{number}.svg" for number in (1, 2))
    assert (
        f"{CHANGED_BY_US} {what} See ChatGPT's own pictures, before we changed them: "
        f"[1]({first}), [2]({second})."
    ) in page


def test_the_lengths_are_counted_and_sorted(tmp_path: Path) -> None:
    """Guards against a wrong number, or a drawing in the wrong place of the table."""
    # Arrange: the pond has two pictures, so the two count together. The sun's template
    # is as long as its picture, so the sun doesn't grow at all.
    make_repository(tmp_path, {})
    (tmp_path / "cases/gallery/sun.genui").write_text(PICTURE, encoding="utf-8")
    size = len(PICTURE)

    # Act
    page = make_files(tmp_path)[LENGTHS]

    # Assert: the pond comes first where growth counts, and has both pictures' length.
    grown = page.partition("grow the most")[2].partition("</table>")[0]
    assert grown.index("Koi pond") < grown.index("The sun")
    times = f"{2 * size / 6:.0f}"
    assert f"gallery/life.md#koi-pond) | 6 | {2 * size:,} | {times} |" in page
    assert f"gallery/life.md#the-sun) | {size:,} | {size:,} | 1.0 |" in page


def test_the_order_by_growth_has_every_drawing_once() -> None:
    """Guards against a gap or a repeat where the closed table goes on from the top."""
    # Arrange: the real page, from the first table to the lists in other orders.
    page = (ROOT / LENGTHS).read_text(encoding="utf-8")
    both = page.partition("grow the most")[2].partition("in another order")[0]
    drawings = json.loads((ROOT / LIST).read_text(encoding="utf-8"))["drawings"]

    # Act: read the places, the links, and how many times longer each drawing is.
    rows = re.findall(
        r'<tr><td align="right">(\d+)</td><td><a href="([^"]+)".*<b>([\d.]+)</b>', both
    )

    # Assert
    assert [int(place) for place, _, _ in rows] == [*range(1, len(drawings) + 1)]
    assert len({link for _, link, _ in rows}) == len(drawings)
    times = [float(number) for _, _, number in rows]
    assert times == sorted(times, reverse=True)


def test_every_picture_beside_the_lengths_is_there() -> None:
    """Guards against a missing copy for the dark theme.

    The page shows ChatGPT's own pictures. Two of them had no dark copy, because the
    gallery shows only our changed version of them, and looked broken in the dark theme.
    """
    # Arrange
    page = (ROOT / LENGTHS).read_text(encoding="utf-8")

    # Act: the pictures for the light theme, and the copies for the dark one.
    paths = re.findall(r'src(?:set)?="\.\./([^"]+)"', page)

    # Assert
    assert paths
    assert [path for path in paths if not (ROOT / path).is_file()] == []


def test_the_order_by_name_leaves_out_a_leading_article() -> None:
    """Guards against "A year of steps" under A, and "The unit circle" under T."""
    # Arrange
    page = (ROOT / LENGTHS).read_text(encoding="utf-8")

    # Act: read the titles of the last list, which is the one by name.
    titles = re.findall(r"^\| \[([^\]]+)\]", page.partition("Sorted by name")[2], re.M)

    # Assert: an article doesn't count, but a word that only begins with an A does.
    assert titles.index("Woven gold band") < titles.index("A year of steps")
    assert titles.index("The Mandelbrot set") < titles.index("Penrose tiling")
    assert titles.index("Autumn tree") < titles.index("Badge for a mountain club")


def test_the_numbers_on_the_front_page_are_right() -> None:
    """Guards against a number in README.md, which is written by hand, going stale."""
    # Arrange: the lines of its table, each with a link to a drawing and three numbers.
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    lines = re.findall(r"\| \[([^\]]+)\]\(docs/gallery/\S+\)[^|]*(\|.*\d \|)", readme)
    page = (ROOT / LENGTHS).read_text(encoding="utf-8")

    # Act: find the same drawings on the page that the script counts.
    counted = [
        found[1]
        for title, _ in lines
        if (found := re.search(rf"\| \[{re.escape(title)}\]\(\S+\) (\|.*\|)", page))
    ]

    # Assert: both say the same, but the front page leaves out a decimal.
    assert len(lines) == 3
    assert [re.sub(r"\.\d \|$", " |", row) for row in counted] == [
        numbers for _, numbers in lines
    ]


def test_a_page_where_nothing_moves_speaks_of_no_movement(tmp_path: Path) -> None:
    """Guards against a heading for moving drawings with nothing below it."""
    # Arrange: two still drawings.
    make_repository(tmp_path, {})

    # Act: work out the page of the subject.
    page = make_files(tmp_path)["docs/gallery/life.md"]

    # Assert: there is only the plain heading.
    assert "## The drawings" in page
    assert "Drawings that move" not in page
    assert "Still drawings" not in page


def test_a_click_opens_the_moving_picture_full_size(tmp_path: Path) -> None:
    """Guards against a click on a moving picture that leads to the still one."""
    # Arrange: our moving koi pond takes the place of ChatGPT's.
    make_repository(tmp_path, {"changed": {"show": "instead", "moves": True}})
    add_changed_pond(tmp_path)

    # Act: work out the page of the subject and the front page.
    files = make_files(tmp_path)

    # Assert: on both, the picture is inside a link to that same moving picture.
    opens = f'<a href="{RAW}{CHANGED}/koi-pond.svg"><img src="'
    assert f'{opens}../../{CHANGED}/koi-pond.svg"' in files["docs/gallery/life.md"]
    assert f'{opens}{CHANGED}/koi-pond.svg"' in files["README.md"]


def test_a_row_of_the_front_page_with_three_drawings_is_named(tmp_path: Path) -> None:
    """Guards against a table on the front page that is wider than the page."""
    # Arrange: a row with one drawing too many.
    make_repository(tmp_path, {})
    gallery = json.loads((tmp_path / LIST).read_text(encoding="utf-8"))
    gallery["frontPage"] = [["sun", "sun", "koi-pond"]]
    (tmp_path / LIST).write_text(json.dumps(gallery), encoding="utf-8")

    # Act and assert: the error says which row.
    with pytest.raises(GalleryError, match="a row has 1 to 2 drawings"):
        make_files(tmp_path)


def test_a_dark_copy_changes_only_the_color_of_the_root(tmp_path: Path) -> None:
    """Guards against a copy for the dark theme that changes the drawing itself."""
    # Arrange: both pictures of the pond need a copy, and the same color is used inside.
    make_repository(tmp_path, {"dark": True})

    # Act: work out the files.
    files = make_files(tmp_path)

    # Assert: only the first of the two colors is another one, and the page offers the
    # copy to readers with a dark theme.
    copy = files[f"{DARK}/koi-pond-1.svg"]
    assert copy == PICTURE.replace('color="#1f2937"', 'color="#e6edf3"', 1)
    page = files["docs/gallery/life.md"]
    assert f'dark)" srcset="../../{DARK}/koi-pond-1.svg">' in page


@pytest.mark.parametrize(
    ("fields", "problem"),
    [
        ({"colour": "red"}, "koi-pond: unknown field colour"),
        ({"title": "The sun"}, "listed twice: The sun"),
        ({"subject": "art"}, "koi-pond: no subject is called art"),
        ({"captions": ["One"]}, "koi-pond: there must be a caption for each picture"),
        ({"columns": 9}, "koi-pond: columns must be a number from 1 to 4"),
        (
            {"changed": {"show": "instead"}},
            "koi-pond: changed.what must say what we changed",
        ),
        (
            {"changed": {"show": "instead", "moves": True}},
            f"koi-pond: no file {CHANGED}/koi-pond.svg",
        ),
        ({"name": "pond"}, "not in the list: cases/gallery/koi-pond-1.svg"),
    ],
)
def test_a_wrong_line_in_the_list_is_named(
    tmp_path: Path, fields: dict[str, object], problem: str
) -> None:
    """Guards against a mistake in the list that gives a wrong page without a word."""
    # Arrange: a repository whose first line has one mistake.
    make_repository(tmp_path, fields)

    # Act: try to work out the pages.
    with pytest.raises(GalleryError) as raised:
        make_files(tmp_path)

    # Assert: the message says which line is wrong, and how.
    assert problem in str(raised.value).split("\n")
