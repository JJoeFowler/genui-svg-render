"""Tests for the check of the finished packages.

Each test takes three packages that are right and breaks one thing, because a wrong
"yes" publishes a file that can never be replaced.
"""

from __future__ import annotations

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

MANIFEST: Final = {"name": "genui-svg-render", "version": "1.2.3"}
METADATA: Final = (
    "Metadata-Version: 2.4\nName: genui-svg-render\nVersion: 1.2.3\n\nHi\n"
)

NPM_PACKAGE: Final = "npm/genui-svg-render-1.2.3.tgz"
WHEEL: Final = "pypi/genui_svg_render-1.2.3-py3-none-any.whl"
SOURCE: Final = "pypi/genui_svg_render-1.2.3.tar.gz"

WHEEL_METADATA: Final = "genui_svg_render-1.2.3.dist-info/METADATA"
SOURCE_METADATA: Final = "genui_svg_render-1.2.3/PKG-INFO"


def write_tar(path: Path, *files: tuple[str, str]) -> None:
    """Write a tar archive.

    Args:
        path: The archive to write.
        *files: The name and the text of each file in it; a name may come twice.

    """
    with tarfile.open(path, "w:gz") as tar:
        for name, text in files:
            member = tarfile.TarInfo(name)
            member.size = len(text.encode())
            tar.addfile(member, io.BytesIO(text.encode()))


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
    write_tar(tmp_path / NPM_PACKAGE, ("package/package.json", json.dumps(MANIFEST)))
    write_wheel(tmp_path / WHEEL, METADATA)
    write_tar(tmp_path / SOURCE, (SOURCE_METADATA, METADATA))
    return tmp_path


def test_package_problems_with_the_right_packages_finds_none(packages: Path) -> None:
    """The packages every other test breaks are ones the check accepts."""
    # Act and Assert: without this, a check that always complains would pass the
    # tests below.
    assert check_packages.package_problems(packages, "v1.2.3") == []


@pytest.mark.parametrize("name", [NPM_PACKAGE, WHEEL, SOURCE])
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
    "name", ["npm/other-1.2.3.tgz", "pypi/genui_svg_render-1.2.2.tar.gz", "note.txt"]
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
        {"name": "another-name"},
        {"version": "1.2.4"},
        {"publishConfig": {"registry": "https://example.com/"}},
        {"publishConfig": {}},
    ],
)
def test_package_problems_with_a_wrong_npm_manifest_finds_it(
    packages: Path, change: dict[str, object]
) -> None:
    """The file's name can be right while npm would publish something else."""
    # Arrange: the same file name, with one thing changed inside.
    text = json.dumps(MANIFEST | change)
    write_tar(packages / NPM_PACKAGE, ("package/package.json", text))

    # Act and Assert: one problem, with the package it's in.
    problems = check_packages.package_problems(packages, "v1.2.3")
    assert len(problems) == 1
    assert problems[0].startswith(NPM_PACKAGE)


@pytest.mark.parametrize(
    "names",
    [
        ("package/index.js",),
        ("package/package.json", "package/package.json"),
        ("package/package.json", "other/package.json"),
        ("package/package.json", "package/./package.json"),
    ],
)
def test_package_problems_with_an_unclear_npm_manifest_refuses_it(
    packages: Path, names: tuple[str, ...]
) -> None:
    """Npm drops the first folder's name, so a second file could replace the first."""
    # Arrange: every file holds a manifest that is right, so only its place is wrong.
    text = json.dumps(MANIFEST)
    write_tar(packages / NPM_PACKAGE, *((name, text) for name in names))

    # Act and Assert: refused, though each manifest alone would pass.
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


@pytest.mark.parametrize("name", [NPM_PACKAGE, WHEEL, SOURCE])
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
