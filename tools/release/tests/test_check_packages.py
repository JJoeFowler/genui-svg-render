"""Tests for the check of the finished packages.

Each test takes three packages that are right and breaks one thing, because a wrong
"yes" publishes a file that can never be replaced.
"""

from __future__ import annotations

import gzip
import importlib.util
import io
import json
import sys
import tarfile
import zipfile
from pathlib import Path
from typing import Final

import pytest

# Loaded from its file, the same way it runs, as in test_check_release.py.
TOOL_PATH: Final = Path(__file__).resolve().parents[1] / "check_packages.py"
_SPECIFICATION = importlib.util.spec_from_file_location("check_packages", TOOL_PATH)
if _SPECIFICATION is None or _SPECIFICATION.loader is None:
    raise ImportError(name=TOOL_PATH.stem, path=str(TOOL_PATH))
check_packages = importlib.util.module_from_spec(_SPECIFICATION)
sys.modules["check_packages"] = check_packages
_SPECIFICATION.loader.exec_module(check_packages)

MANIFEST: Final = {
    "name": "genui-svg-render",
    "version": "1.2.3",
    "repository": {
        "type": "git",
        "url": "git+https://github.com/JJoeFowler/genui-svg-render.git",
    },
}
# What a tampered package would want npm to read.
OTHER_MANIFEST: Final = MANIFEST | {
    "publishConfig": {"registry": "https://example.com"}
}
METADATA: Final = (
    "Metadata-Version: 2.4\nName: genui-svg-render\nVersion: 1.2.3\n\nHi\n"
)

NPM_PACKAGE: Final = "npm/genui-svg-render-1.2.3.tgz"
WHEEL: Final = "pypi/genui_svg_render-1.2.3-py3-none-any.whl"
SOURCE: Final = "pypi/genui_svg_render-1.2.3.tar.gz"

WHEEL_METADATA: Final = "genui_svg_render-1.2.3.dist-info/METADATA"
SOURCE_METADATA: Final = "genui_svg_render-1.2.3/PKG-INFO"


def write_tar(path: Path, *files: tuple[str, str]) -> None:
    """Write a plain tar archive, as Python's build tools do.

    Args:
        path: The archive to write.
        *files: The name and the text of each file in it; a name may come twice.

    """
    with tarfile.open(path, "w:gz", format=tarfile.USTAR_FORMAT) as tar:
        for name, text in files:
            member = tarfile.TarInfo(name)
            member.size = len(text.encode())
            tar.addfile(member, io.BytesIO(text.encode()))


def with_checksum(entry: bytes, form: bytes = b"%06o \0") -> bytes:
    """Give a tar entry the checksum that belongs to its header.

    Args:
        entry: The entry, which starts with its header.
        form: How the checksum is written. The first is npm's way.

    Returns:
        The same entry, with the right checksum.

    """
    total = sum(entry[:148] + b" " * 8 + entry[156:512])
    return entry[:148] + form % total + entry[156:]


def npm_entry(name: str, content: bytes) -> bytes:
    """Make one entry of a tar archive the way npm does: its header and the file.

    Args:
        name: The file's path in the archive.
        content: What the file holds.

    Returns:
        The entry, filled up to whole blocks.

    """
    header = b"".join(
        (
            name.encode().ljust(100, b"\0"),
            b"000644 \0" + bytes(16),
            b"%010o \0" % len(content),
            b"3560116604 \0",
            bytes(8),
            b"0" + bytes(100),
            b"ustar\x0000" + bytes(64),
            b"000000 \x00000000 \0" + bytes(167),
        )
    )
    return with_checksum(header) + content + bytes(-len(content) % 512)


def write_npm(path: Path, *entries: bytes) -> None:
    """Write an npm package from entries that are already made.

    Args:
        path: The package to write.
        *entries: Each file's entry, in order.

    """
    path.write_bytes(gzip.compress(b"".join(entries) + bytes(1024)))


def write_wheel(path: Path, metadata: str) -> None:
    """Write a wheel with only its metadata.

    Args:
        path: The wheel to write.
        metadata: The text of its METADATA file.

    """
    with zipfile.ZipFile(path, "w") as wheel:
        wheel.writestr(WHEEL_METADATA, metadata)


@pytest.fixture
def packages(tmp_path: Path) -> Path:
    """Write the three packages of a release 1.2.3 that is right.

    Args:
        tmp_path: pytest's folder for this test.

    Returns:
        The folder the check is given.

    """
    (tmp_path / "npm").mkdir()
    (tmp_path / "pypi").mkdir()
    write_npm(tmp_path / NPM_PACKAGE, GOOD)
    write_wheel(tmp_path / WHEEL, METADATA)
    write_tar(tmp_path / SOURCE, (SOURCE_METADATA, METADATA))
    return tmp_path


def test_package_problems_with_the_right_packages_finds_none(packages: Path) -> None:
    """The packages every other test breaks are ones the check accepts."""
    # Act and Assert: without this, a check that always complains would pass the
    # tests below.
    assert check_packages.package_problems(packages, "v1.2.3") == []


@pytest.mark.parametrize(
    "name",
    [
        pytest.param(NPM_PACKAGE, id="the-npm-package"),
        pytest.param(WHEEL, id="the-wheel"),
        pytest.param(SOURCE, id="the-source-distribution"),
    ],
)
def test_package_problems_with_a_missing_package_names_it(
    packages: Path, name: str
) -> None:
    """PyPI would accept a release with only one of its two files."""
    # Arrange: the build left one file out.
    (packages / name).unlink()

    # Act and Assert: it's reported by name, and nothing else is.
    problems = check_packages.package_problems(packages, "v1.2.3")
    assert problems == [f"{name} is missing"]


@pytest.mark.parametrize(
    "name",
    [
        pytest.param("npm/other-1.2.3.tgz", id="another-npm-package"),
        pytest.param("pypi/genui_svg_render-1.2.2.tar.gz", id="an-older-version"),
        pytest.param("note.txt", id="a-file-that-is-no-package"),
    ],
)
def test_package_problems_with_an_extra_file_names_it(
    packages: Path, name: str
) -> None:
    """The publishing jobs upload whatever lies in their folder."""
    # Arrange: one file more than a release has.
    (packages / name).write_text("", encoding="utf-8")

    # Act and Assert: it's reported by name, and nothing else is.
    problems = check_packages.package_problems(packages, "v1.2.3")
    assert problems == [f"{name} doesn't belong here"]


@pytest.mark.parametrize(
    "change",
    [
        pytest.param({"name": "another-name"}, id="another-name"),
        pytest.param({"version": "1.2.4"}, id="another-version"),
        pytest.param(
            {"publishConfig": {"registry": "https://example.com/"}},
            id="another-registry",
        ),
        pytest.param({"publishConfig": {}}, id="empty-upload-settings"),
        pytest.param({"repository": None}, id="no-repository"),
        pytest.param(
            {
                "repository": {
                    "url": "git+https://github.com/jjoefowler/genui-svg-render"
                }
            },
            id="another-spelling-of-the-repository",
        ),
    ],
)
def test_package_problems_with_a_wrong_npm_manifest_finds_it(
    packages: Path, change: dict[str, object]
) -> None:
    """The file's name can be right while npm would publish something else."""
    # Arrange: the same file name, with one thing changed inside.
    content = json.dumps(MANIFEST | change).encode()
    write_npm(packages / NPM_PACKAGE, npm_entry("package/package.json", content))

    # Act and Assert: one problem, with the package it's in.
    problems = check_packages.package_problems(packages, "v1.2.3")
    assert len(problems) == 1
    assert problems[0].startswith(NPM_PACKAGE)


@pytest.mark.parametrize(
    "names",
    [
        pytest.param(("genui_svg_render-1.2.3/setup.py",), id="no-metadata"),
        pytest.param((SOURCE_METADATA, SOURCE_METADATA), id="twice"),
        pytest.param((SOURCE_METADATA, "other/PKG-INFO"), id="in-another-folder"),
        pytest.param(
            (SOURCE_METADATA, "genui_svg_render-1.2.3/./PKG-INFO"), id="with-a-dot"
        ),
    ],
)
def test_package_problems_with_unclear_python_metadata_refuses_it(
    packages: Path, names: tuple[str, ...]
) -> None:
    """A second file could take the first one's place when the archive is unpacked."""
    # Arrange: every file holds metadata that is right, so only its place is wrong.
    write_tar(packages / SOURCE, *((name, METADATA) for name in names))

    # Act and Assert: refused, though each file alone would pass.
    problems = check_packages.package_problems(packages, "v1.2.3")
    assert len(problems) == 1
    assert problems[0].startswith(SOURCE)


def with_kind(entry: bytes, kind: bytes) -> bytes:
    """Make a tar entry one of another kind.

    Args:
        entry: The entry, which starts with its header.
        kind: The kind, as the format writes it: b"5" is a folder, for example.

    Returns:
        The same entry, with the other kind.

    """
    return with_checksum(entry[:156] + kind + entry[157:])


GOOD: Final = npm_entry("package/package.json", json.dumps(MANIFEST).encode())
OTHER_TEXT: Final = json.dumps(OTHER_MANIFEST).encode()
OTHER: Final = npm_entry("package/package.json", OTHER_TEXT)
CODE: Final = npm_entry("package/a.js", b"1")
# Renames every later file for Python. npm ignores the new name there.
RENAME_ALL: Final = with_kind(npm_entry("package/x", b"23 path=package/x.json\n"), b"g")


@pytest.mark.parametrize(
    "entries",
    [
        # Python stops at the first empty block. npm reads on, and takes the last file.
        pytest.param((GOOD, bytes(512), OTHER), id="after-an-empty-block"),
        pytest.param((GOOD, RENAME_ALL, OTHER), id="renamed-for-all"),
        # Python stops at a header with a wrong checksum. npm skips that header only, so
        # it finds the file that seems to be the content of another one.
        pytest.param(
            (GOOD, npm_entry("package/x", OTHER).replace(b" \x000\0", b"0\x000\0", 1)),
            id="behind-a-damaged-checksum",
        ),
        # The sum is right in these two, but written so that only one can read it.
        pytest.param(
            (GOOD, with_checksum(npm_entry("package/x", OTHER), b"\0%06o ")),
            id="behind-a-checksum-after-a-null",
        ),
        pytest.param(
            (GOOD, with_checksum(npm_entry("package/x", OTHER), b"  %06o")),
            id="behind-a-checksum-after-spaces",
        ),
        # Both ignore a folder's size, and read what seems to be its content as files.
        pytest.param(
            (GOOD, with_kind(npm_entry("package/d", RENAME_ALL + OTHER), b"5")),
            id="in-a-folder-with-a-size",
        ),
        # Python stops at a number it can't read. npm doesn't mind, and drops "x".
        pytest.param(
            (
                GOOD,
                with_checksum(
                    npm_entry("package/b.js", OTHER_TEXT).replace(
                        b"000644 ", b"zzzzzz ", 1
                    )
                ),
            ),
            id="behind-a-damaged-number",
        ),
        pytest.param((GOOD, npm_entry("x/package.json", OTHER_TEXT)), id="outside"),
        pytest.param(
            (GOOD, npm_entry("package/./package.json", OTHER_TEXT)), id="with-a-dot"
        ),
        pytest.param((npm_entry("package/a/../package.json", b"{}"), GOOD), id="up"),
        # A header for one file, which both follow. It isn't needed, so it's refused.
        pytest.param(
            (
                with_kind(npm_entry("package/x", b"25 path=package/README.md\n"), b"x"),
                CODE,
                GOOD,
            ),
            id="renamed-once",
        ),
        pytest.param((GOOD, OTHER), id="twice"),
        pytest.param((GOOD, CODE, CODE), id="another-file-twice"),
        # The same file on Windows and macOS.
        pytest.param(
            (GOOD, npm_entry("package/Package.json", OTHER_TEXT)), id="other-capitals"
        ),
        # The size is far too large, so the archive ends before the file does.
        pytest.param(
            (GOOD, with_checksum(CODE[:124] + b"7777777777 \0" + CODE[136:])),
            id="cut-off",
        ),
        pytest.param((GOOD, bytes(512)), id="another-empty-block"),
        pytest.param((GOOD, with_kind(CODE, b"2")), id="a-symbolic-link"),
        # From here on, one field each that npm writes in another way.
        pytest.param(
            (GOOD, CODE[:148] + b"000000 \0" + CODE[156:]), id="a-wrong-checksum"
        ),
        pytest.param(
            (GOOD, with_checksum(CODE[:108] + b"0001750\0" + CODE[116:])), id="an-owner"
        ),
        pytest.param(
            (GOOD, with_checksum(CODE[:124] + b"%011o\0" % 1 + CODE[136:])),
            id="a-longer-size",
        ),
        pytest.param(
            (GOOD, with_checksum(CODE[:136] + b"zzzzzzzzzz \0" + CODE[148:])),
            id="a-damaged-time",
        ),
        pytest.param(
            (GOOD, with_checksum(CODE[:345] + b"package" + CODE[352:])),
            id="a-path-in-two-parts",
        ),
        # Windows leaves out a dot at the end of a name.
        pytest.param(
            (GOOD, npm_entry("package/package.json.", OTHER_TEXT)),
            id="a-dot-at-the-end",
        ),
    ],
)
def test_package_problems_with_an_archive_unlike_npms_refuses_it(
    packages: Path, entries: tuple[bytes, ...]
) -> None:
    """What this check reads must be what npm publishes.

    In several of these archives, Python finds a manifest that is right, while npm finds
    one that sends the package to another registry. Tried with npm 11.21.3.
    """
    # Arrange: an archive that isn't as npm writes them.
    write_npm(packages / NPM_PACKAGE, *entries)

    # Act and Assert: one problem, for this reason. Python's reader refuses some of
    # these too, but the check mustn't depend on that.
    problems = check_packages.package_problems(packages, "v1.2.3")
    assert len(problems) == 1
    assert problems[0].startswith(
        f"{NPM_PACKAGE}: it isn't written the way npm does it"
    )


def test_package_problems_without_an_npm_manifest_finds_it(packages: Path) -> None:
    """An archive can be just as npm writes them and still lack its description."""
    # Arrange: a package with only a file of code.
    write_npm(packages / NPM_PACKAGE, CODE)

    # Act and Assert: one problem, which names the missing file.
    problems = check_packages.package_problems(packages, "v1.2.3")
    assert len(problems) == 1
    assert problems[0].startswith(f"{NPM_PACKAGE}: it must hold package/package.json")


def test_package_problems_with_a_usual_npm_package_finds_none(packages: Path) -> None:
    """Refusing something npm does write would stop every release."""
    # Arrange: names of the kinds the real package has, and a file that can be run.
    runnable = with_checksum(
        npm_entry("package/bin/run_1.js", b"1").replace(b"000644 ", b"000755 ", 1)
    )
    full = npm_entry(f"package/{'a' * 92}", b"")  # Fills the name's 100 bytes.
    others = (npm_entry("package/dist/a-b.d.ts", bytes(512)), runnable, full)
    write_npm(packages / NPM_PACKAGE, npm_entry("package/LICENSE", b"L"), GOOD, *others)

    # Act and Assert: accepted.
    assert check_packages.package_problems(packages, "v1.2.3") == []


@pytest.mark.parametrize(
    "after",
    [
        pytest.param(b"more", id="text"),
        pytest.param(bytes(16), id="zeros"),
        pytest.param(gzip.compress(CODE + bytes(1024)), id="another-archive"),
    ],
)
def test_package_problems_with_more_after_the_compression_refuses_it(
    packages: Path, after: bytes
) -> None:
    """Python would read a second compressed part, and npm stops after the first."""
    # Arrange: a package that is right, with more bytes behind it.
    with (packages / NPM_PACKAGE).open("ab") as package:
        package.write(after)

    # Act and Assert: one problem, with the package it's in.
    problems = check_packages.package_problems(packages, "v1.2.3")
    assert len(problems) == 1
    assert problems[0].startswith(NPM_PACKAGE)


def test_package_problems_with_a_package_that_is_cut_off_refuses_it(
    packages: Path,
) -> None:
    """The last bytes of the compression say whether the rest arrived whole."""
    # Arrange: a package that is right, without its last byte.
    package = packages / NPM_PACKAGE
    package.write_bytes(package.read_bytes()[:-1])

    # Act and Assert: one problem, with the package it's in.
    problems = check_packages.package_problems(packages, "v1.2.3")
    assert len(problems) == 1
    assert problems[0].startswith(NPM_PACKAGE)


@pytest.mark.parametrize("name", [WHEEL, SOURCE])
@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("Name: genui-svg-render", "Name: another-name"),
        ("Version: 1.2.3", "Version: 1.2.4"),
        ("Version: 1.2.3", "Version: 1.2.3\nVersion: 1.2.4"),
        ("Version: 1.2.3\n", ""),
    ],
)
def test_package_problems_with_wrong_python_metadata_finds_it(
    packages: Path, name: str, before: str, after: str
) -> None:
    """Both Python files are checked, each by what it says inside."""
    # Arrange: change one line of the metadata in one of the two files.
    assert METADATA.count(before) == 1
    text = METADATA.replace(before, after)
    if name == WHEEL:
        write_wheel(packages / name, text)
    else:
        write_tar(packages / name, (SOURCE_METADATA, text))

    # Act and Assert: one problem, with the package it's in.
    problems = check_packages.package_problems(packages, "v1.2.3")
    assert len(problems) == 1
    assert problems[0].startswith(name)


@pytest.mark.parametrize(
    "name",
    [
        pytest.param(NPM_PACKAGE, id="the-npm-package"),
        pytest.param(WHEEL, id="the-wheel"),
        pytest.param(SOURCE, id="the-source-distribution"),
    ],
)
def test_package_problems_with_a_damaged_package_refuses_it(
    packages: Path, name: str
) -> None:
    """A file that isn't an archive is reported, not passed over."""
    # Arrange: the right name, but no archive.
    (packages / name).write_text("not an archive", encoding="utf-8")

    # Act and Assert: one problem, with the package it's in.
    problems = check_packages.package_problems(packages, "v1.2.3")
    assert len(problems) == 1
    assert problems[0].startswith(name)


@pytest.mark.parametrize(("tag", "status"), [("v1.2.3", 0), ("v1.2.4", 1)])
def test_main_exits_with_what_it_found(packages: Path, tag: str, status: int) -> None:
    """The workflow goes by the exit status alone."""
    # Act and Assert: the packages are 1.2.3, so only that tag may give 0.
    assert check_packages.main(["--tag", tag, str(packages)]) == status
