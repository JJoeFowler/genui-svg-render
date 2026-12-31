"""Tests for the check that runs before a release is published.

A wrong "yes" publishes a version that can never be replaced, so each test takes a
release that is right and breaks one thing: a version in each file that has one, the
changelog's section, or a text that still says nothing is published.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Final

import pytest

# The tool is a standalone script, not an installed package, so the tests load it from
# its file, the same way it runs.
TOOL_PATH: Final = Path(__file__).resolve().parents[1] / "check_release.py"
_SPECIFICATION = importlib.util.spec_from_file_location("check_release", TOOL_PATH)
if _SPECIFICATION is None or _SPECIFICATION.loader is None:
    raise ImportError(name=TOOL_PATH.stem, path=str(TOOL_PATH))
check_release = importlib.util.module_from_spec(_SPECIFICATION)
sys.modules["check_release"] = check_release
_SPECIFICATION.loader.exec_module(check_release)

# A repository whose release 1.2.3 is right, with only what the check reads.
CONSISTENT_FILES: Final = {
    "typescript/package.json": '{"version": "1.2.3"}',
    "typescript/package-lock.json": (
        '{"version": "1.2.3", "packages": {"": {"version": "1.2.3"}}}'
    ),
    "python/pyproject.toml": '[project]\nversion = "1.2.3"\n',
    "python/uv.lock": (
        '[[package]]\nname = "other"\nversion = "9.9.9"\n\n'
        '[[package]]\nname = "genui-svg-render"\nversion = "1.2.3"\n'
    ),
    "CHANGELOG.md": (
        "# Changelog\n\n## [Unreleased]\n\n"
        "## [1.2.3] - 2026-12-28\n\n### Fixed\n\n- A thing.\n\n"
        "## [1.2.2] - 2026-12-01\n\n- An older thing.\n"
    ),
    "README.md": "Install it.\n",
    "typescript/README.md": "Install it.\n",
    "python/README.md": "Install it.\n",
    "SECURITY.md": "Report it.\n",
}


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    """Write the consistent repository into an empty folder.

    Args:
        tmp_path: pytest's folder for this test.

    Returns:
        The repository's root folder.

    """
    for name, text in CONSISTENT_FILES.items():
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return tmp_path


def test_release_problems_with_everything_in_step_finds_none(repository: Path) -> None:
    """The release every other test breaks is one the check accepts."""
    # Act and Assert: the fixture writes 1.2.3 everywhere a version belongs, so there
    # is nothing to report. Without this, a check that always complains would pass the
    # tests below.
    assert check_release.release_problems(repository, "v1.2.3") == []


def test_release_problems_with_empty_headings_under_unreleased_finds_none(
    repository: Path,
) -> None:
    """Headings that wait for the next version's entries aren't leftovers."""
    # Arrange: headings with nothing under them, as Keep a Changelog suggests.
    text = CONSISTENT_FILES["CHANGELOG.md"].replace(
        "## [Unreleased]", "## [Unreleased]\n\n### Added\n\n### Fixed"
    )
    (repository / "CHANGELOG.md").write_text(text, encoding="utf-8")

    # Act and Assert: the stricter search for text passes over the headings.
    assert check_release.release_problems(repository, "v1.2.3") == []


@pytest.mark.parametrize(
    "tag",
    [
        pytest.param("1.2.3", id="without-v"),
        pytest.param("v1.2", id="two-numbers"),
        pytest.param("v1.2.3.4", id="four-numbers"),
        pytest.param("v01.2.3", id="a-leading-zero"),
        pytest.param("v1.2.3-rc.1", id="a-pre-release"),
        pytest.param("v1.2.3\n", id="a-line-end"),
        pytest.param("v\uff11.2.3", id="a-full-width-digit"),
    ],
)
def test_release_problems_with_a_tag_that_is_no_version_refuses_it(
    repository: Path, tag: str
) -> None:
    """A tag pattern of v* also matches names that aren't versions."""
    # Act and Assert: refused for the tag itself, before any file is compared.
    problems = check_release.release_problems(repository, tag)
    assert problems == [f"the tag {tag!r} isn't a version such as v1.0.0"]


@pytest.mark.parametrize(
    ("path", "before", "after"),
    [
        pytest.param("typescript/package.json", "1.2.3", "1.2.4", id="npm-version"),
        pytest.param(
            "typescript/package-lock.json",
            '1.2.3", "packages',
            '1.2.4", "packages',
            id="npm-lock-version",
        ),
        pytest.param(
            "typescript/package-lock.json",
            '{"": {"version": "1.2.3"',
            '{"": {"version": "1.2.4"',
            id="npm-lock-inner-version",
        ),
        pytest.param("python/pyproject.toml", "1.2.3", "1.2.4", id="pypi-version"),
        pytest.param("python/uv.lock", "1.2.3", "1.2.4", id="pypi-lock-version"),
        pytest.param(
            "CHANGELOG.md", "## [1.2.3] - 2026-12-28", "## [1.2.3]", id="no-date"
        ),
        pytest.param(
            "CHANGELOG.md", "2026-12-28", "2026-99-99", id="an-impossible-date"
        ),
        pytest.param(
            "CHANGELOG.md", "2026-12-28", "20261228", id="a-date-without-dashes"
        ),
        pytest.param(
            "CHANGELOG.md", "## [Unreleased]\n\n", "", id="no-unreleased-section"
        ),
        pytest.param(
            "CHANGELOG.md",
            "## [Unreleased]",
            "## [1.2.4] - 2026-12-29\n\n- Newer.",
            id="another-version-first",
        ),
        pytest.param(
            "CHANGELOG.md",
            "## [Unreleased]",
            "## [Unreleased]\n\n## [Unreleased]",
            id="unreleased-twice",
        ),
        pytest.param(
            "CHANGELOG.md",
            "- A thing.",
            "- A thing.\n\n## [1.2.3] - 2026-12-01\n\n- B.",
            id="the-version-twice",
        ),
        pytest.param(
            "CHANGELOG.md",
            "- A thing.",
            "- A thing.\n\n## v1.2.3 (2026-12-01)\n\n- B.",
            id="the-version-twice-written-otherwise",
        ),
        pytest.param(
            "CHANGELOG.md",
            "## [Unreleased]\n",
            "## [Unreleased]\n\n## [1.3.0]\n",
            id="a-version-above-without-a-date",
        ),
        pytest.param("CHANGELOG.md", "- A thing.", "", id="nothing-listed"),
        pytest.param(
            "CHANGELOG.md",
            "- A thing.",
            "- A thing. Not published yet.",
            id="marked-as-unpublished",
        ),
        pytest.param(
            "CHANGELOG.md",
            "## [Unreleased]",
            "## [Unreleased]\n\n- A late thing.",
            id="an-unreleased-item",
        ),
        pytest.param(
            "CHANGELOG.md",
            "## [Unreleased]",
            "## [Unreleased]\n\n* A late thing.",
            id="an-unreleased-item-with-a-star",
        ),
        pytest.param(
            "CHANGELOG.md",
            "## [Unreleased]",
            "## [Unreleased]\n\nA late thing.",
            id="an-unreleased-sentence",
        ),
        pytest.param(
            "README.md",
            "Install it.",
            "**Not published yet.**",
            id="readme-says-unpublished",
        ),
        pytest.param(
            "typescript/README.md",
            "Install it.",
            "Not published yet.",
            id="npm-readme-says-unpublished",
        ),
        pytest.param(
            "python/README.md",
            "Install it.",
            "Not published yet.",
            id="pypi-readme-says-unpublished",
        ),
        pytest.param(
            "SECURITY.md",
            "Report it.",
            "No version has been published yet.",
            id="security-policy-says-unpublished",
        ),
    ],
)
def test_release_problems_with_one_file_out_of_step_names_it(
    repository: Path, path: str, before: str, after: str
) -> None:
    """Every place that is easy to forget is found on its own, and by name."""
    # Arrange: break one file of the consistent repository.
    text = CONSISTENT_FILES[path]
    assert text.count(before) == 1
    (repository / path).write_text(text.replace(before, after), encoding="utf-8")

    # Act: ask for the version that every other file still has.
    problems = check_release.release_problems(repository, "v1.2.3")

    # Assert: only the broken file is reported, and by its path, so the maintainer
    # knows what to correct.
    assert len(problems) == 1
    assert problems[0].startswith(path)


@pytest.mark.parametrize(
    ("tag", "status"),
    [
        pytest.param("v1.2.3", 0, id="the-right-tag"),
        pytest.param("v1.2.4", check_release.EXIT_PROBLEMS_FOUND, id="another-version"),
    ],
)
def test_main_exits_with_what_it_found(repository: Path, tag: str, status: int) -> None:
    """The workflow goes by the exit status alone."""
    # Act and Assert: the files say 1.2.3, so that tag must give 0, and the next
    # version must stop the workflow with another status.
    assert check_release.main(["--tag", tag, "--root", str(repository)]) == status


def test_main_with_a_missing_file_says_it_cannot_run(repository: Path) -> None:
    """A file that can't be read must not pass as one without problems."""
    # Arrange: remove a file the check always reads. Everything else stays right.
    (repository / "CHANGELOG.md").unlink()

    # Act and Assert: the status is neither the one for a good release nor the one for
    # a problem that was found, because the check never got its answer.
    status = check_release.main(["--tag", "v1.2.3", "--root", str(repository)])
    assert status == check_release.EXIT_CANNOT_RUN
