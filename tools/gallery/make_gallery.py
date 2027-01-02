"""Writes the pages of the picture gallery, and the pictures on the front page.

The gallery shows every drawing in the shared cases that ChatGPT made. This script
reads the list ``docs/gallery/drawings.json`` and writes:

- ``docs/gallery.md``, the first page, with a few small pictures of each subject;
- ``docs/gallery/<subject>.md``, one page for each subject, with all its drawings;
- ``docs/how-much-longer.md``, which compares the length of what ChatGPT wrote with that
  of the finished SVG, for every drawing;
- the pictures in ``README.md``, between the two comments that mark their place. The
  text around them is written by hand; and
- ``docs/images/gallery-dark/``, a copy for GitHub's dark theme of each drawing that
  has no background of its own. Only the color of its text and lines is different.

``docs/gallery/library-tests.md``, the page with the library's own test pictures, is
written by hand.

**To add a drawing:** put its files into ``cases/gallery/`` with a case that names them,
add a line to the list, and run this script. A drawing called ``koi-pond`` has the
files ``koi-pond.genui`` and ``koi-pond.svg``, or ``koi-pond-1.svg``, ``koi-pond-2.svg``
and so on when ChatGPT answered with several pictures. The fields of a line are
described at :class:`Drawing`.

**To show a version that we changed,** such as one with added movement: put its template
and its picture into ``docs/images/gallery-changed/``, as ``koi-pond.genui`` and
``koi-pond.svg``, and give the line of the drawing one more field::

    "changed": {"show": "instead", "moves": true}

It is always a single picture, and can stand for a drawing of several, such as one
moving picture for the ten steps of a paper crane. With ``instead`` it takes the place
of ChatGPT's own picture on every page, and the gallery links to the original. With
``beside`` the gallery shows it below the original, and the front page keeps the
original. The page says that ChatGPT drew it and we added the movement; a field
``what`` says something else, and is required when ``moves`` is left out.

**To add a drawing that isn't exactly what ChatGPT wrote,** such as one that shows
another place: give its line the field ``edited``, with whole sentences that say what
we changed. The page shows them, and doesn't call the template ChatGPT's own. Use this
when there is no original to link to, and ``changed`` when there is one.

**Drawings that move come first** on the page of their subject, under a heading of their
own. That goes for the ones that ChatGPT made that way and for the ones we changed. A
click on one opens the moving picture by itself, full size.

**The front page** is the field ``frontPage`` of the list: one inner list for each row,
with one drawing, which then takes the full width, or two.

The script writes nothing when something is wrong, such as a case without a line in the
list, and says what it is. A test runs it too, so a page that is out of date fails.

Usage, from the repository root::

    uv run --locked --project tools python tools/gallery/make_gallery.py

The exit status is 0 when the pages were written, and 1 when something is wrong.
"""

import html
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Final

#: Where GitHub gives out a file by itself, which opens a picture full size.
RAW: Final = "https://raw.githubusercontent.com/JJoeFowler/genui-svg-render/main/"

#: GitHub's line-by-line view. Its ordinary page about an SVG file opens the picture,
#: and has no address that opens the code.
CODE: Final = "https://github.com/JJoeFowler/genui-svg-render/blame/main/"

LIST: Final = "docs/gallery/drawings.json"
DARK: Final = "docs/images/gallery-dark"
CHANGED: Final = "docs/images/gallery-changed"

#: The comments in README.md that the front page's pictures stand between.
START: Final = "<!-- The pictures are written by tools/gallery/make_gallery.py. -->"
END: Final = "<!-- The end of the pictures. -->"

#: The color the library gives to a drawing that doesn't choose its own, and the one
#: that takes its place in a copy for the dark theme.
LIGHT_INK: Final = 'color="#1f2937"'
DARK_INK: Final = 'color="#e6edf3"'

#: How wide a picture is, in pixels, by the number of pictures in a row. The text on a
#: page on GitHub is about 830 pixels wide.
WIDTHS: Final = {1: 800, 2: 390, 3: 255, 4: 190}

#: How wide the small pictures on the gallery's first page are, in pixels. Four of them
#: fit beside each other on a computer, and two on a phone.
PREVIEW_WIDTH: Final = "160"

#: The most bytes of pictures on one page. More would make it slow to open.
MAXIMUM_PAGE_BYTES: Final = 4_000_000

#: A picture whose height is more than this share of its width is shown narrower,
#: because it would be higher than a screen.
TALL: Final = 0.95

#: The page that compares the lengths, and how many drawings its first table has.
LENGTHS: Final = "docs/how-much-longer.md"
MOST_GROWN: Final = 20

#: How wide the small pictures in that table are, in pixels.
LENGTHS_PICTURE_WIDTH: Final = "110"

#: The columns of that table: the heading, the side it stands on, and the width in
#: pixels, without the space around the text. The widths are fixed, because the table is
#: in two parts, and a browser would otherwise fit the columns of each part to its own
#: content. GitHub adds 27 pixels to each column, and together they stay below the 830
#: pixels of the page: a browser narrows a wider table, differently for each part.
LENGTHS_COLUMNS: Final = (
    ("", "right", 27),
    ("", "left", 110),
    ("Drawing", "left", 230),
    ("ChatGPT wrote", "right", 106),
    ("Finished SVG", "right", 96),
    ("Times longer", "right", 96),
)

#: The most bytes of pictures on that page, which shows one of every drawing. GitHub
#: sends them compressed, and then all 165 together are less than 1.5 million bytes.
LENGTHS_PAGE_BYTES: Final = 8_000_000

#: The drawing that the page explains its numbers with.
LENGTHS_EXAMPLE: Final = "pomeranian-engineering"

#: The most drawings in a row of the front page.
FRONT_PAGE_COLUMNS: Final = 2


class GalleryError(Exception):
    """The list and the files don't fit together. The message names every problem."""


@dataclass(frozen=True, kw_only=True)
class Drawing:
    """One drawing of the gallery: a line of the list, and the files that go with it.

    Attributes:
        name: The name of its files, without the ending.
        title: Its heading, which no other drawing has.
        shows: A sentence or two about what can be seen. Also the picture's alternative
            text, for people who can't see it.
        subject: The ``id`` of the subject whose page it is on.
        source: The path of its template, as ChatGPT wrote it.
        pictures: The paths of its finished pictures, in ChatGPT's order.
        captions: A caption for each picture, or nothing.
        columns: How many pictures stand side by side, as in ChatGPT's answer.
        you_can: What can be changed on ChatGPT's own page, to follow "you can", or "".
        moves: Whether the drawing moves as ChatGPT made it.
        dark: Whether it needs a copy for the dark theme, because it has no background.
        changed: "instead" or "beside" when there is a version that we changed, or "".
        changed_moves: Whether the movement in that version is ours.
        what: Whole sentences saying what we changed, or "".
        edited: Whole sentences saying what we changed in the template itself, when
            ChatGPT's own isn't in the repository, or "".
    """

    name: str
    title: str
    shows: str
    subject: str
    source: str
    pictures: tuple[str, ...]
    captions: tuple[str, ...]
    columns: int
    you_can: str
    moves: bool
    dark: bool
    changed: str
    changed_moves: bool
    what: str
    edited: str

    @property
    def changed_picture(self) -> str:
        """The path of the version that we changed, whether there is one or not."""
        return f"{CHANGED}/{self.name}.svg"

    @property
    def shown(self) -> tuple[str, ...]:
        """The pictures to show first: ours when it replaces ChatGPT's."""
        return (self.changed_picture,) if self.changed == "instead" else self.pictures

    @property
    def shown_moving(self) -> bool:
        """Whether a picture that moves stands for it, by ChatGPT or changed by us.

        One that only stands ``beside`` doesn't count: the still picture is shown first
        then, and the drawing stays among the still ones.
        """
        return self.moves or (self.changed == "instead" and self.changed_moves)

    @property
    def all_shown(self) -> tuple[str, ...]:
        """Every picture on the subject's page, with one that stands beside."""
        ours = (self.changed_picture,) if self.changed == "beside" else ()
        return self.shown + ours


@dataclass(frozen=True, kw_only=True)
class Subject:
    """One subject, which has a page of its own.

    Attributes:
        id: The name of its page's file, without the ending.
        title: Its heading.
        about: One sentence about what is on the page.
        preview: The names of the drawings shown small on the gallery's first page.
        drawings: All its drawings. The ones that move come first, and otherwise they
            are in the order of the list.
    """

    id: str
    title: str
    about: str
    preview: tuple[str, ...]
    drawings: tuple[Drawing, ...]


@dataclass(frozen=True, kw_only=True)
class Gallery:
    """The whole list, after it was compared with the files.

    Attributes:
        front_page: The rows of the front page, each with its drawings.
        subjects: The subjects, in their order.
        by_name: Every drawing by its name, in the order of the list.
    """

    front_page: tuple[tuple[Drawing, ...], ...]
    subjects: tuple[Subject, ...]
    by_name: dict[str, Drawing]


def read_gallery(root: Path) -> Gallery:
    """Read the list and compare it with the files.

    Args:
        root: The repository's root folder.

    Returns:
        The list. Every file it speaks of exists.

    Raises:
        GalleryError: If a real drawing of the cases is missing from the list, something
            is listed twice, a name or file doesn't exist, or a field is wrong.
    """
    data = json.loads((root / LIST).read_text(encoding="utf-8"))
    problems: list[str] = []
    drawings = [_drawing(root, line, problems) for line in data["drawings"]]
    by_name = {drawing.name: drawing for drawing in drawings}

    # Two headings with the same text would also share the address that links to them.
    for texts in ([d.name for d in drawings], [d.title for d in drawings]):
        twice = [text for text, times in Counter(texts).items() if times > 1]
        problems += [f"listed twice: {text}" for text in twice]

    # Every real drawing in the cases must be in the list, and so must every version
    # that we changed. Otherwise nobody would ever see it.
    listed = {path for d in drawings for path in (d.source, *d.pictures)}
    listed |= {path for d in drawings if d.changed for path in _changed_files(d)}
    for pattern in ("cases/gallery/*", "cases/drawings/chat-*", f"{CHANGED}/*"):
        for file in sorted(root.glob(pattern)):
            path = file.relative_to(root).as_posix()
            if file.suffix in (".genui", ".svg") and path not in listed:
                problems.append(f"not in the list: {path}")

    known = {line["id"] for line in data["subjects"]}
    problems += [
        f"{d.name}: no subject is called {d.subject}"
        for d in drawings
        if d.subject not in known
    ]
    previews = [name for line in data["subjects"] for name in line["preview"]]
    rows = data["frontPage"]
    problems += [
        f"frontPage: a row has 1 to {FRONT_PAGE_COLUMNS} drawings, not {row}"
        for row in rows
        if not isinstance(row, list) or not 1 <= len(row) <= FRONT_PAGE_COLUMNS
    ]
    problems += [
        f"no drawing is called {name}"
        for name in [*(name for row in rows for name in row), *previews]
        if name not in by_name
    ]
    if problems:
        raise GalleryError("\n".join(problems))

    subjects = tuple(
        Subject(
            id=line["id"],
            title=line["title"],
            about=line["about"],
            preview=tuple(line["preview"]),
            drawings=_moving_first([d for d in drawings if d.subject == line["id"]]),
        )
        for line in data["subjects"]
    )
    front_page = tuple(tuple(by_name[name] for name in row) for row in rows)
    return Gallery(front_page=front_page, subjects=subjects, by_name=by_name)


def _moving_first(drawings: list[Drawing]) -> tuple[Drawing, ...]:
    """The drawings with the moving ones first, and otherwise in the order given.

    Sorting keeps the order of what compares as equal, and False comes before True.
    """
    return tuple(sorted(drawings, key=lambda drawing: not drawing.shown_moving))


def _changed_files(drawing: Drawing) -> tuple[str, str]:
    """The template and the picture of the version that we changed."""
    return f"{CHANGED}/{drawing.name}.genui", drawing.changed_picture


def _drawing(root: Path, line: dict[str, object], problems: list[str]) -> Drawing:
    """Turn one line of the list into a drawing, and find its files.

    Args:
        root: The repository's root folder.
        line: The line, as read from the list.
        problems: What is wrong, to which this adds.

    Returns:
        The drawing. It is complete even when something is wrong, so that one run finds
        every problem.
    """
    name = str(line.get("name", ""))
    known = {
        *("name", "title", "shows", "subject", "captions", "columns"),
        *("onChatGPTYouCan", "moves", "dark", "changed", "edited"),
    }
    problems += [f"{name}: unknown field {field}" for field in sorted({*line} - known)]
    problems += [
        f"{name}: the field {field} is missing"
        for field in ("title", "shows", "subject")
        if not line.get(field)
    ]

    folder = "cases/drawings" if name.startswith("chat-") else "cases/gallery"
    source = f"{folder}/{name}.genui"
    pictures = [f"{folder}/{name}.svg"]
    if not (root / pictures[0]).is_file():
        pictures = []
        while (root / f"{folder}/{name}-{len(pictures) + 1}.svg").is_file():
            pictures.append(f"{folder}/{name}-{len(pictures) + 1}.svg")
    if not pictures or not (root / source).is_file():
        problems.append(f"{name}: its files aren't in {folder}")

    captions = line.get("captions", [])
    if not isinstance(captions, list) or len(captions) not in (0, len(pictures)):
        problems.append(f"{name}: there must be a caption for each picture")
        captions = []
    columns = line.get("columns", 1)
    if not isinstance(columns, int) or columns not in WIDTHS:
        problems.append(f"{name}: columns must be a number from 1 to {max(WIDTHS)}")
        columns = 1

    changed = line.get("changed", {})
    if not isinstance(changed, dict) or {*changed} - {"show", "moves", "what"}:
        problems.append(f"{name}: changed can hold show, moves and what")
        changed = {}
    show = str(changed.get("show", ""))
    what = str(changed.get("what", ""))
    if changed and show not in ("instead", "beside"):
        problems.append(f"{name}: changed.show must be instead or beside")
    if changed and not what:
        if not changed.get("moves"):
            problems.append(f"{name}: changed.what must say what we changed")
        what = "We added the movement."

    drawing = Drawing(
        name=name,
        title=str(line.get("title", "")),
        shows=str(line.get("shows", "")),
        subject=str(line.get("subject", "")),
        source=source,
        pictures=tuple(pictures),
        captions=tuple(str(caption) for caption in captions),
        columns=columns,
        you_can=str(line.get("onChatGPTYouCan", "")),
        moves=line.get("moves") is True,
        dark=line.get("dark") is True,
        changed=show,
        changed_moves=changed.get("moves") is True,
        what=what,
        edited=str(line.get("edited", "")),
    )
    if changed:
        problems += [
            f"{name}: no file {path}"
            for path in _changed_files(drawing)
            if not (root / path).is_file()
        ]
    return drawing


def make_files(root: Path) -> dict[str, str]:
    """Work out every file this script writes, without writing any.

    Args:
        root: The repository's root folder.

    Returns:
        The text of each file, by its path from the root.

    Raises:
        GalleryError: If the list and the files don't fit together, a page would load
            too much, or README.md lacks the two comments.
    """
    gallery = read_gallery(root)
    front_page, front_page_pictures = _front_page(gallery)
    entrance, entrance_pictures = _entrance(root, gallery)
    files = {"docs/gallery.md": entrance}
    pictures = {"README.md": front_page_pictures, "docs/gallery.md": entrance_pictures}
    for number, subject in enumerate(gallery.subjects):
        page = f"docs/gallery/{subject.id}.md"
        files[page] = _subject_page(root, gallery, number)
        pictures[page] = [p for d in subject.drawings for p in d.all_shown]

    files[LENGTHS], pictures[LENGTHS] = _lengths_page(root, gallery)

    problems = []
    for page, paths in pictures.items():
        size = sum((root / path).stat().st_size for path in paths)
        most = LENGTHS_PAGE_BYTES if page == LENGTHS else MAXIMUM_PAGE_BYTES
        if size > most:
            problems.append(f"{page}: {size:,} bytes of pictures are too many")

    readme = (root / "README.md").read_text(encoding="utf-8")
    before, start, rest = readme.partition(START)
    _, end, after = rest.partition(END)
    if not start or not end:
        problems.append("README.md: the comments around the pictures are missing")
    files["README.md"] = f"{before}{START}\n\n{front_page}\n\n{END}{after}"

    for drawing in gallery.by_name.values():
        # The page about lengths shows ChatGPT's own picture, also where the gallery has
        # only ours. Most drawings have the same one in both, and need it once.
        needed = dict.fromkeys((*drawing.all_shown, drawing.pictures[0]))
        for path in needed if drawing.dark else ():
            # Only the first tag is changed, so a color inside the drawing stays. Bytes
            # are read, because reading text would turn "\r\n" into "\n".
            picture = (root / path).read_bytes().decode("utf-8")
            tag, bracket, inside = picture.partition(">")
            if LIGHT_INK not in tag:
                problems.append(f"{path}: its root has no {LIGHT_INK} to change")
            dark = tag.replace(LIGHT_INK, DARK_INK)
            files[_dark_path(path)] = f"{dark}{bracket}{inside}"
    if problems:
        raise GalleryError("\n".join(problems))
    return files


def _dark_path(path: str) -> str:
    """Where the copy of a picture for the dark theme is.

    A version that we changed has the same file name as the original, so the copies of
    those are in a folder of their own.
    """
    name = path.rpartition("/")[2]
    return f"{DARK}/changed/{name}" if path.startswith(CHANGED) else f"{DARK}/{name}"


def _anchor(heading: str) -> str:
    """The last part of a link to a heading, as GitHub makes it from its text."""
    return re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-")


def _image(drawing: Drawing, path: str, up: str, width: str) -> str:
    """One picture as HTML, with its copy for the dark theme if it has one.

    Args:
        drawing: The drawing the picture belongs to.
        path: The picture, from the repository's root.
        up: What leads from the page's folder to the root, such as ``../``.
        width: The width, in pixels or as a share such as ``47%``.

    Returns:
        An ``img`` element, inside a ``picture`` element if there is a dark copy.
    """
    alternative = drawing.shows
    if path in drawing.pictures and len(drawing.pictures) > 1:
        number = drawing.pictures.index(path)
        captions = drawing.captions
        part = captions[number] if captions else f"picture {number + 1}"
        alternative = f"{drawing.title}: {part}"
    text = html.escape(alternative)
    image = f'<img src="{up}{path}" alt="{text}" width="{width}">'
    if not drawing.dark:
        return image
    dark = f'media="(prefers-color-scheme: dark)" srcset="{up}{_dark_path(path)}"'
    return f"<picture><source {dark}>{image}</picture>"


def _full_size(path: str, image: str) -> str:
    """An image that opens the picture by itself when it is clicked."""
    return f'<a href="{RAW}{path}">{image}</a>'


def _table(cells: list[str], columns: int) -> str:
    """An HTML table, which is how pictures stand side by side on GitHub."""
    lines = ["<table>"]
    for start in range(0, len(cells), columns):
        cell_tag = f'<td width="{100 // columns}%" align="center" valign="top">'
        row = [f"{cell_tag}{cell}</td>" for cell in cells[start : start + columns]]
        lines += ["<tr>", *row, "</tr>"]
    return "\n".join([*lines, "</table>"])


def _shape(root: Path, path: str) -> float:
    """How high a picture is for its width, or three quarters if it doesn't say."""
    head = (root / path).read_text(encoding="utf-8")[:2000]
    # The third and fourth number of the viewBox are the width and the height.
    box = re.search(r'viewBox="\s*[-\d.]+[ ,]+[-\d.]+[ ,]+([\d.]+)[ ,]+([\d.]+)', head)
    return float(box[2]) / float(box[1]) if box else 0.75


def _pictures(root: Path, drawing: Drawing, paths: tuple[str, ...], up: str) -> str:
    """Pictures of one drawing on its subject's page, laid out as ChatGPT did."""
    if len(paths) == 1:
        width = "70%" if _shape(root, paths[0]) > TALL else "100%"
        return _full_size(paths[0], _image(drawing, paths[0], up, width))
    captions = drawing.captions or ("",) * len(paths)
    width = str(WIDTHS[drawing.columns])
    cells = []
    for path, caption in zip(paths, captions, strict=True):
        picture = _full_size(path, _image(drawing, path, up, width))
        cells.append(f"{picture}<br>{html.escape(caption)}" if caption else picture)
    if drawing.columns == 1 and not drawing.captions:
        return "<br>\n".join(cells)
    return _table(cells, drawing.columns)


def _numbered(paths: tuple[str, ...], word: str, address: str) -> str:
    """Links to one file or to several, such as ``the finished SVGs: 1, 2, 3``."""
    if len(paths) == 1:
        return f"[{word}]({address}{paths[0]})"
    numbers = [f"[{i}]({address}{path})" for i, path in enumerate(paths, start=1)]
    return f"{word}s: {', '.join(numbers)}"


def _changed_by_us(drawing: Drawing) -> str:
    """Says whose drawing it is, before the sentences that say what we changed.

    The picture beside it is our version. So "ChatGPT drew this" alone would be wrong.
    """
    original = "original" if len(drawing.pictures) == 1 else "original pictures"
    return f"**ChatGPT drew the {original}. This is our changed version.**"


def _before_our_changes(drawing: Drawing) -> str:
    """Leads from a drawing we changed to the pictures as ChatGPT made them.

    The sentence says that those are from before our changes. Somebody who opens one and
    finds other words in it than in ours would otherwise wonder which of them is right.
    """
    paths = drawing.pictures
    if len(paths) == 1:
        return f"See [ChatGPT's own picture]({RAW}{paths[0]}), before we changed it."
    links = ", ".join(f"[{i}]({RAW}{path})" for i, path in enumerate(paths, start=1))
    return f"See ChatGPT's own pictures, before we changed them: {links}."


def _entry(root: Path, drawing: Drawing) -> str:
    """One drawing on its subject's page: heading, text, links and pictures."""
    up = "../../"
    replaced = drawing.changed == "instead"
    text = [drawing.shows]
    if drawing.moves:
        text.append("It moves by itself.")
    if drawing.you_can:
        text.append(f"On ChatGPT's page you can {drawing.you_can}.")
        if not (replaced and drawing.changed_moves):
            text.append(
                "The library makes a still picture, as the page first shows it."
            )
    paragraphs = [f"### {drawing.title}", " ".join(text)]
    if drawing.edited:
        paragraphs.append(f"{_changed_by_us(drawing)} {drawing.edited}")
    if replaced:
        paragraphs.append(
            f"{_changed_by_us(drawing)} {drawing.what} {_before_our_changes(drawing)}"
        )

    shown = drawing.shown
    links = ["Click a picture to open it full size"]
    if len(shown) == 1:
        links = [f"[Open it full size]({RAW}{shown[0]})"]
    wrote = "the changed template" if drawing.edited else "what ChatGPT wrote"
    links.append(f"[{wrote}]({up}{drawing.source})")
    if replaced:
        links.append(f"[what we made of it]({up}{_changed_files(drawing)[0]})")
    links.append(_numbered(shown, "the finished SVG", CODE))
    paragraphs += [" · ".join(links), _pictures(root, drawing, shown, up)]

    if drawing.changed == "beside":
        template, picture = _changed_files(drawing)
        paragraphs += [
            f"{_changed_by_us(drawing)} {drawing.what} "
            f"[Open it full size]({RAW}{picture})"
            f" · [what we made of it]({up}{template})"
            f" · [the finished SVG]({CODE}{picture})",
            _pictures(root, drawing, (picture,), up),
        ]
    return "\n\n".join(paragraphs)


def _subject_page(root: Path, gallery: Gallery, number: int) -> str:
    """The page of one subject, given its place among the subjects."""
    subject = gallery.subjects[number]
    way = ["[All subjects](../gallery.md)"]
    if number > 0:
        before = gallery.subjects[number - 1]
        way.insert(0, f"Previous: [{before.title}]({before.id}.md)")
    if number + 1 < len(gallery.subjects):
        after = gallery.subjects[number + 1]
        way.append(f"Next: [{after.title}]({after.id}.md)")
    else:
        way.append("Next: [The library's own test pictures](library-tests.md)")
    groups = _groups(subject)

    # With both kinds on the page, the contents say which is which as well.
    contents = []
    for heading, drawings in groups:
        links = "\n".join(f"- [{d.title}](#{_anchor(d.title)})" for d in drawings)
        contents += [f"**{heading}**", links] if len(groups) > 1 else [links]

    entries = []
    for heading, drawings in groups:
        entries += [f"## {heading}", *(_entry(root, drawing) for drawing in drawings)]

    blocks = [
        f"# {subject.title}",
        " · ".join(way),
        subject.about,
        "## Contents",
        *contents,
        *entries,
        "---",
        " · ".join(way),
    ]
    return "\n\n".join(blocks) + "\n"


def _groups(subject: Subject) -> list[tuple[str, tuple[Drawing, ...]]]:
    """The drawings of a page under their headings, with the moving ones first.

    A page on which nothing moves has a single heading, which doesn't speak of movement.
    """
    moving = tuple(d for d in subject.drawings if d.shown_moving)
    still = tuple(d for d in subject.drawings if not d.shown_moving)
    if not moving:
        return [("The drawings", still)]
    groups = [("Drawings that move", moving), ("Still drawings", still)]
    return [(heading, drawings) for heading, drawings in groups if drawings]


def _link(drawing: Drawing) -> str:
    """The address of a drawing's place in the gallery, from the first page."""
    return f"gallery/{drawing.subject}.md#{_anchor(drawing.title)}"


def _entrance(root: Path, gallery: Gallery) -> tuple[str, list[str]]:
    """The first page of the gallery, and the pictures it loads."""
    drawings = gallery.by_name.values()
    sizes = {
        drawing.name: max(
            len((root / path).read_text(encoding="utf-8")) for path in drawing.pictures
        )
        for drawing in drawings
    }
    largest = max(drawings, key=lambda drawing: sizes[drawing.name])
    rounded = sizes[largest.name] // 10_000 * 10_000
    written = len((root / largest.source).read_text(encoding="utf-8"))
    moving = [d for d in drawings if d.moves or d.changed_moves]
    subjects = [
        f"- [{s.title}](gallery/{s.id}.md): {len(s.drawings)} drawings"
        for s in gallery.subjects
    ]
    blocks = [
        "# Picture gallery",
        f"Here are {len(drawings)} drawings that ChatGPT made in real chats, as this "
        f"library turns them into SVG pictures. They're sorted into {len(subjects)} "
        "subjects. A few are made of several pictures, so there are "
        f"{sum(len(d.pictures) for d in drawings)} pictures in all. Choose a subject "
        "below, or click a picture to go to it.",
        "## Subjects",
        "\n".join(subjects),
        "There is also a page with [the library's own test pictures]"
        "(gallery/library-tests.md), small drawings that each check one thing.",
    ]
    blocks += _about_movement(moving)

    pictures: list[str] = []
    for subject in gallery.subjects:
        images = []
        links = []
        for drawing in (gallery.by_name[name] for name in subject.preview):
            path = drawing.shown[0]
            pictures.append(path)
            image = _image(drawing, path, "../", PREVIEW_WIDTH)
            images.append(f'<a href="{_link(drawing)}">{image}</a>')
            links.append(f"[{drawing.title}]({_link(drawing)})")
        see_all = f"[See all {len(subject.drawings)}](gallery/{subject.id}.md)"
        blocks += [f"## {subject.title}", f"{subject.about} {see_all}"]
        if images:
            # Not a table: these move to the next line on a phone, where four cells
            # beside each other would be too narrow to see anything.
            blocks += ["<p>\n" + "\n".join(images) + "\n</p>", " · ".join(links)]

    blocks += [
        "## About the drawings",
        "**Each drawing has links to its code.** One shows what ChatGPT wrote, and one "
        "the finished SVG. Open both, and you see how much work ChatGPT's way of "
        f"writing saves: [{largest.title}]({_link(largest)}) is {written:,} characters "
        f"as ChatGPT wrote it, and more than {rounded:,} as SVG. "
        "[How much longer the finished SVGs are](how-much-longer.md) compares all of "
        "them. A third link opens the picture by itself, where you can zoom in as far "
        "as you like without it getting blurry.",
        '**"What ChatGPT wrote" is a part of its answer:** the drawing, with the '
        "definitions and loops it needs. We left out the text around it.",
        "**Some drawings have a slider or a menu on ChatGPT's page,** and change when "
        "you move it. The library makes a still picture, as the page first shows it. "
        "The text beside such a drawing says so.",
        "**The drawings are as ChatGPT made them.** Where we changed one, the text "
        "beside it says so. We haven't checked the facts and numbers in them, and many "
        "are made up as examples.",
        "**They are also tests.** Every drawing here that ChatGPT made is a case in "
        "the library's [conformance suite](../cases/README.md), the examples that both "
        "packages must turn into exactly the same result.",
    ]
    return "\n\n".join(blocks) + "\n", pictures


def _about_movement(moving: list[Drawing]) -> list[str]:
    """What the gallery says about its moving drawings.

    Some move because ChatGPT wrote them that way, and to others we added the
    movement. A reader should know which is which, and what was there before. So the
    first kind is named, and the others are listed by how we made them move:

    - One that had a control on ChatGPT's page, which now moves by itself.
    - One that was several pictures, which are now one.
    - Any other, where we set parts of a still picture in motion.

    Args:
        moving: The drawings that move, in the order of the gallery.

    Returns:
        The heading, the paragraphs and the list, or nothing if no drawing moves.
    """
    if not moving:
        return []

    def names(drawings: list[Drawing]) -> str:
        return ", ".join(f"[{d.title}]({_link(d)})" for d in drawings)

    count = len(moving)
    some = "One of the drawings moves by itself"
    if count > 1:
        some = f"{count} of the drawings move by themselves"
    blocks = ["## Drawings that move"]
    added = [d for d in moving if not d.moves]
    if not added:
        return [*blocks, f"**{some},** as ChatGPT wrote them: {names(moving)}."]

    sentences = [f"**{some}.**"]
    if by_chatgpt := [d for d in moving if d.moves]:
        number = "one" if len(by_chatgpt) == 1 else len(by_chatgpt)
        sentences.append(
            f"Only {number} moved from the start, as ChatGPT wrote it: "
            f"{names(by_chatgpt)}."
        )
    sentences.append(
        f"We added the movement to {len(added)} that were still pictures, to show what "
        "an SVG can do. We did it in one of these ways:"
    )
    ways: dict[str, list[Drawing]] = {
        "**A control now moves by itself.** On ChatGPT's page, you change the drawing "
        "yourself, for example with a slider": [],
        "**Several pictures became one.** ChatGPT drew each step or scene as a picture "
        "of its own. We put them together, and let things happen one after another": [],
        "**Parts of the picture move.** We chose what should move, and how": [],
    }
    control, several, parts = ways.values()
    for drawing in added:
        if drawing.you_can:
            control.append(drawing)
        elif len(drawing.pictures) > 1:
            several.append(drawing)
        else:
            parts.append(drawing)
    return [
        *blocks,
        " ".join(sentences),
        "\n".join(f"- {way}: {names(made)}." for way, made in ways.items() if made),
        "The text beside each of them says what we did, and has a link to ChatGPT's "
        "own picture.",
    ]


@dataclass(frozen=True, kw_only=True)
class Length:
    """How long a drawing is before and after, in characters with spaces.

    Attributes:
        drawing: The drawing.
        written: The length of its template.
        finished: The length of its finished pictures together.
    """

    drawing: Drawing
    written: int
    finished: int

    @property
    def times(self) -> float:
        """How many times longer the finished pictures are."""
        return self.finished / self.written


def _sorting_name(title: str) -> str:
    """The title as a library's catalog would sort it: without a leading "A" or "The".

    Nobody looks for "A year of steps" under the letter A. The word that is left out has
    to have a space behind it, so "Autumn tree" keeps its A.
    """
    return re.sub(r"^(a|an|the) ", "", title.casefold())


def _times(length: Length) -> str:
    """How many times longer, to the whole number, or to one decimal below 10."""
    return f"{length.times:.0f}" if length.times >= 10 else f"{length.times:.1f}"


def _lengths_page(root: Path, gallery: Gallery) -> tuple[str, list[str]]:
    """The page that compares the lengths, and the pictures it loads.

    GitHub can't sort a table when it is clicked, so the page has the same list in three
    orders. The first, by how much the drawings grow, has small pictures. It is in two
    parts that look like one table, because GitHub can't close only some of the rows.
    Every number is counted from the files the tests compare, always from ChatGPT's own
    drawing and not from a version that we changed.

    Args:
        root: The repository's root folder.
        gallery: The list.

    Returns:
        The page, and the paths of the pictures on it.
    """

    def count(path: str) -> int:
        # Bytes are read, because reading text would turn "\r\n" into "\n".
        return len((root / path).read_bytes().decode("utf-8"))

    lengths = [
        Length(
            drawing=drawing,
            written=count(drawing.source),
            finished=sum(count(path) for path in drawing.pictures),
        )
        for drawing in gallery.by_name.values()
    ]
    by_times = sorted(lengths, key=lambda length: -length.times)
    grown, others = by_times[:MOST_GROWN], by_times[MOST_GROWN:]
    written = sum(length.written for length in lengths)
    finished = sum(length.finished for length in lengths)
    ten_times = sum(1 for length in lengths if length.times >= 10)

    blocks = [
        "# How much longer the finished SVGs are",
        "ChatGPT writes short instructions for making a picture, and an SVG file "
        "spells the whole picture out. Here is how much of a difference that makes, "
        f"for every one of the {len(lengths)} drawings in our [gallery](gallery.md).",
        f"- **All together,** ChatGPT wrote about {_rounded(written)} characters. The "
        f"finished SVGs have about {_rounded(finished)}, which is "
        f"{finished / written:.0f} times as many.\n"
        f"- **{ten_times} of the {len(lengths)}** become at least 10 times longer.\n"
        f"- **The record** is [{grown[0].drawing.title}]({_link(grown[0].drawing)}), "
        f"which becomes {_times(grown[0])} times longer.",
        "That is most likely why ChatGPT writes its drawings this way: a language "
        "model writes its answer piece by piece, so a shorter drawing is done sooner. "
        "[How ChatGPT's drawings differ from SVG](how-the-drawings-differ.md) "
        "says more.",
        *_lengths_example(gallery, lengths),
        f"## The {len(grown)} that grow the most",
        "Click a picture or a name to see the drawing in the gallery.",
        _grown_table(grown, first=1),
        # A small gallery, such as those in the tests, can have no others.
        *(
            [
                f"<details><summary><b>Show the other {len(others)}</b></summary>",
                _grown_table(others, first=len(grown) + 1),
                "</details>",
            ]
            if others
            else []
        ),
        f"## All {len(lengths)} in another order",
        "Click a line to open its list.",
        _all_lengths(
            "Sorted by the finished SVG, longest first",
            sorted(lengths, key=lambda length: -length.finished),
        ),
        _all_lengths(
            "Sorted by name",
            sorted(lengths, key=lambda length: _sorting_name(length.drawing.title)),
        ),
        "## How we counted",
        "- **Characters, with spaces and line breaks.** ChatGPT counts in tokens, "
        "which are pieces of words, so this isn't exactly its own measure.\n"
        '- **"ChatGPT wrote"** is the drawing with the definitions and loops it needs, '
        "without the text of the answer around it.\n"
        '- **"Finished SVG"** is what this library makes of it. When an answer has '
        "several pictures, they count together.\n"
        "- **Drawings that we changed count as ChatGPT wrote them,** without the "
        "movement we added. In the few where we changed the place they show, it's "
        "the changed text that counts.",
    ]
    return "\n\n".join(blocks) + "\n", [x.drawing.pictures[0] for x in lengths]


def _rounded(number: int) -> str:
    """A large number for a sentence, such as ``514,000`` or ``7.9 million``."""
    if number >= 1_000_000:
        return f"{number / 1_000_000:.1f} million"
    return f"{round(number, -3):,}"


def _lengths_example(gallery: Gallery, lengths: list[Length]) -> list[str]:
    """Explains the numbers with one drawing in which the reason can be seen.

    What it says about the drawing is written for that one. So a gallery without it,
    such as the small ones in the tests, has no example.
    """
    example = gallery.by_name.get(LENGTHS_EXAMPLE)
    if example is None:
        return []
    length = next(x for x in lengths if x.drawing is example)
    return [
        "## Where the length comes from",
        f"The comic [{example.title}]({_link(example)}) shows it well. ChatGPT wrote "
        f"{length.written:,} characters, and its {len(example.pictures)} finished "
        f"pictures have {length.finished:,} together, {_times(length)} times as many:",
        "- **The scene is written once.** The dogs, their machine and the floor stand "
        "in a loop that goes through the four pictures. Each finished picture is a "
        "file of its own, so it has to hold all of that again.\n"
        "- **The spilled treats are one short loop.** In the third picture, 40 of them "
        "lie on the floor. ChatGPT wrote one treat and a formula for the places, and "
        "the SVG has all 40, each with its own place and angle.",
        "Most drawings at the top of the table below go further with the same idea: a "
        "few lines that are repeated hundreds or thousands of times.",
    ]


def _grown_table(lengths: list[Length], *, first: int) -> str:
    """One part of the table by growth, with a small picture of each drawing.

    Args:
        lengths: The drawings of this part, in their order.
        first: The place of the first of them in the whole list.

    Returns:
        The table, as HTML, because Markdown can't set the width of a column.
    """
    headings = "".join(
        f'<th align="{side}" width="{width}">{heading}</th>'
        for heading, side, width in LENGTHS_COLUMNS
    )
    lines = ["<table>", f"<tr>{headings}</tr>"]
    for place, length in enumerate(lengths, start=first):
        drawing = length.drawing
        link = _link(drawing)
        picture = _image(drawing, drawing.pictures[0], "../", LENGTHS_PICTURE_WIDTH)
        title = html.escape(drawing.title)
        lines.append(
            f'<tr><td align="right">{place}</td>'
            f'<td><a href="{link}">{picture}</a></td>'
            f'<td><a href="{link}">{title}</a></td>'
            f'<td align="right">{length.written:,}</td>'
            f'<td align="right">{length.finished:,}</td>'
            f'<td align="right"><b>{_times(length)}</b></td></tr>'
        )
    return "\n".join([*lines, "</table>"])


def _all_lengths(heading: str, lengths: list[Length]) -> str:
    """Every drawing in one order, without pictures. The list opens with a click."""
    rows = [
        f"| [{x.drawing.title}]({_link(x.drawing)}) | {x.written:,} | {x.finished:,} "
        f"| {_times(x)} |"
        for x in lengths
    ]
    return "\n".join(
        [
            f"<details><summary><b>{heading}</b></summary>",
            "",
            "| Drawing | ChatGPT wrote | Finished SVG | Times longer |",
            "| --- | ---: | ---: | ---: |",
            *rows,
            "",
            "</details>",
        ]
    )


def _front_page(gallery: Gallery) -> tuple[str, list[str]]:
    """The table of pictures on the front page, and the pictures it loads.

    A drawing with a row of its own takes the full width, for one with text in it that
    would be too small otherwise. The text before the table is written by hand, because
    it says why these drawings were chosen.
    """
    lines = ["<table>"]
    pictures: list[str] = []
    for row in gallery.front_page:
        lines.append("<tr>")
        for drawing in row:
            pictures += drawing.shown
            place = _place(drawing, WIDTHS[len(row)])
            # A single cell spans the row. Without that, GitHub would make it as
            # narrow as the cells below it.
            size = 'width="50%"' if len(row) > 1 else f'colspan="{FRONT_PAGE_COLUMNS}"'
            title = f"<b>{html.escape(drawing.title)}</b>"
            cell_tag = f'<td {size} align="center" valign="top">'
            lines.append(f"{cell_tag}{place}<br>{title}</td>")
        lines.append("</tr>")
    return "\n".join([*lines, "</table>"]), pictures


def _place(drawing: Drawing, width: int) -> str:
    """A drawing in a cell of the front page that is ``width`` pixels wide."""
    if len(drawing.shown) == 1:
        path = drawing.shown[0]
        return _full_size(path, _image(drawing, path, "", str(width)))

    # Several pictures share one place. Each is a little narrower than an even share of
    # it, so that they stay side by side on a phone too.
    columns = max(drawing.columns, 2)
    images = [
        _full_size(path, _image(drawing, path, "", f"{94 // columns}%"))
        for path in drawing.shown
    ]
    return "<br>".join(
        "\n".join(images[start : start + columns])
        for start in range(0, len(images), columns)
    )


def find_strays(root: Path, files: dict[str, str]) -> list[str]:
    """Find what an earlier run wrote and this one doesn't.

    Args:
        root: The repository's root folder.
        files: What :func:`make_files` returned.

    Returns:
        The paths of pages and dark copies that belong to nothing in the list any more.
    """
    found = [*root.glob("docs/gallery/*.md"), *root.glob(f"{DARK}/**/*.svg")]
    paths = {path.relative_to(root).as_posix() for path in found}
    return sorted(paths - {*files, "docs/gallery/library-tests.md"})


#: The repository this script is in.
ROOT = Path(__file__).resolve().parents[2]


def main(root: Path = ROOT) -> int:
    """Write the pages, or say what is wrong and write nothing.

    Args:
        root: The repository's root folder; the tests give a small one of their own.

    Returns:
        The exit status: 0 when everything was written, 1 when something is wrong.
    """
    try:
        files = make_files(root)
    except GalleryError as gallery_error:
        print(gallery_error, file=sys.stderr)
        return 1
    # This comes before the writing, so that a run that fails leaves everything as it
    # was.
    strays = find_strays(root, files)
    if strays:
        for path in strays:
            print(f"{path} belongs to nothing in the list; delete it", file=sys.stderr)
        return 1
    for path, text in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        # Bytes are written, so that Windows doesn't change the line endings.
        (root / path).write_bytes(text.encode("utf-8"))
    print(f"{len(files)} files written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
