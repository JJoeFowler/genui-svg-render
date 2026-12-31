"""Check that a release tag, both packages and the changelog name the same version.

The release workflow, ``.github/workflows/release.yml``, runs this before anything else.
A published version can never be replaced on npm or PyPI, so a mismatch has to stop the
release rather than be noticed afterward.

It checks that:

- the tag is ``v`` followed by a version such as ``1.0.0``;
- ``typescript/package.json``, its lockfile, ``python/pyproject.toml`` and its lockfile
  all have that version;
- ``CHANGELOG.md`` starts with an Unreleased section with nothing left in it, followed
  by a dated section for this version with something in it, and has no heading twice;
- neither that section nor a text users read still says it isn't published.

Exit status: 0 when everything agrees, 1 when something doesn't, with one line for each
problem, and 2 when a file can't be read.

Usage, from the repository root::

    uv run --locked --no-dev --project tools \
        python tools/release/check_release.py --tag v1.0.0
"""

import argparse
import json
import re
import sys
import tomllib
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Final

PACKAGE_NAME: Final = "genui-svg-render"

# Three numbers without extra zeros. npm and PyPI write a pre-release, such as 1.0.0rc1,
# in two different ways, so this repository doesn't publish them.
RELEASE_TAG: Final = re.compile(
    r"v((?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2})", re.ASCII
)

# The files whose text ends up on a package's page or tells users what is supported.
PUBLISHED_TEXTS: Final = (
    "README.md",
    "typescript/README.md",
    "python/README.md",
    "SECURITY.md",
)
NOT_PUBLISHED: Final = re.compile(
    r"not published yet|no version has been published", re.IGNORECASE
)

EXIT_PROBLEMS_FOUND: Final = 1
EXIT_CANNOT_RUN: Final = 2


def package_versions(root: Path) -> dict[str, str]:
    """Read the version each manifest and lockfile gives this package.

    Args:
        root: The repository's root folder.

    Returns:
        The version by file, as a path from the root.

    Raises:
        KeyError: A file has no version for this package.
        OSError: A file can't be read.
        ValueError: A file isn't valid JSON or TOML.

    """
    versions: dict[str, str] = {}

    manifest = json.loads((root / "typescript/package.json").read_text("utf-8"))
    versions["typescript/package.json"] = manifest["version"]

    # npm writes the version twice in its lockfile, and `npm ci` checks neither.
    lockfile = json.loads((root / "typescript/package-lock.json").read_text("utf-8"))
    versions["typescript/package-lock.json"] = lockfile["version"]
    versions["typescript/package-lock.json (packages)"] = lockfile["packages"][""][
        "version"
    ]

    project = tomllib.loads((root / "python/pyproject.toml").read_text("utf-8"))
    versions["python/pyproject.toml"] = project["project"]["version"]

    locked = tomllib.loads((root / "python/uv.lock").read_text("utf-8"))
    locked_versions = {
        package["name"]: package.get("version") for package in locked["package"]
    }
    versions["python/uv.lock"] = locked_versions[PACKAGE_NAME]

    return versions


def changelog_problems(changelog: str, version: str) -> list[str]:
    """List what is wrong with the changelog for this release.

    Args:
        changelog: The text of ``CHANGELOG.md``.
        version: The version being released, such as ``1.0.0``.

    Returns:
        One line for each problem; empty when the changelog is ready.

    """
    # Everything before the first heading, then a heading and its text for each version.
    parts = re.split(r"^## (.*)$", changelog, flags=re.MULTILINE)
    headings = parts[1::2]
    sections = dict(zip(headings, parts[2::2], strict=True))
    has_entry = re.compile(r"^- +\S", re.MULTILINE)
    has_text = re.compile(r"^[ \t]*[^\s#]", re.MULTILINE)  # Headings alone are fine.
    problems: list[str] = []

    # A version twice, also with another date, would hide one of its texts from the
    # checks below, and nobody could tell which of the two is right.
    # The number alone counts, because a heading that was typed wrong is easily missed.
    numbers = [re.search(r"\d+\.\d+\.\d+", name) for name in headings]
    versions = [
        number[0] if number else name.strip("[] ")
        for number, name in zip(numbers, headings, strict=True)
    ]
    if len(set(versions)) != len(versions):
        return ["CHANGELOG.md has more than one '## ' heading for the same version"]

    if headings[:1] != ["[Unreleased]"]:
        problems.append("CHANGELOG.md doesn't start with '## [Unreleased]'")
    if has_text.search(sections.get("[Unreleased]", "")):
        problems.append("CHANGELOG.md still has text under Unreleased")

    prefix = f"[{version}] - "
    heading = next((name for name in headings[:2] if name.startswith(prefix)), None)
    if heading is None:
        problems.append(
            f"CHANGELOG.md has no '## {prefix}<date>' right below Unreleased"
        )
        return problems

    day = heading.removeprefix(prefix)
    try:
        # Written back and compared, because it also reads forms such as 20261228.
        is_date = date.fromisoformat(day).isoformat() == day
    except ValueError:
        is_date = False
    if not is_date:
        problems.append(f"CHANGELOG.md has no real date in '## {heading}'")
    if not has_entry.search(sections[heading]):
        problems.append(f"CHANGELOG.md lists nothing under {version}")
    if NOT_PUBLISHED.search(sections[heading]):
        problems.append(f"CHANGELOG.md says under {version} that it isn't published")
    return problems


def release_problems(root: Path, tag: str) -> list[str]:
    """List everything that disagrees with the tag.

    Args:
        root: The repository's root folder.
        tag: The tag being released, such as ``v1.0.0``.

    Returns:
        One line for each problem; empty when the release is consistent.

    Raises:
        KeyError: A manifest or lockfile has no version for this package.
        OSError: A file can't be read.
        ValueError: A manifest or lockfile isn't valid JSON or TOML.

    """
    match = RELEASE_TAG.fullmatch(tag)
    if match is None:
        return [f"the tag {tag!r} isn't a version such as v1.0.0"]
    version = match[1]

    problems = [
        f"{path} has version {found}, not {version}"
        for path, found in package_versions(root).items()
        if found != version
    ]

    problems += changelog_problems((root / "CHANGELOG.md").read_text("utf-8"), version)
    problems += [
        f"{path} still says that nothing is published"
        for path in PUBLISHED_TEXTS
        if NOT_PUBLISHED.search((root / path).read_text("utf-8"))
    ]
    return problems


def main(arguments: Sequence[str] | None = None) -> int:
    """Run the check from the command line.

    Args:
        arguments: The command line without the program's name; None reads the real one.

    Returns:
        The exit status, as the module's description lists them.

    """
    parser = argparse.ArgumentParser(description="Check that a release is consistent.")
    parser.add_argument("--tag", required=True, help="the release tag, such as v1.0.0")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[2],
        help="the repository's root folder (default: this script's repository)",
    )
    options = parser.parse_args(arguments)

    try:
        problems = release_problems(options.root, options.tag)
    except (KeyError, OSError, ValueError) as error:
        print(f"Can't check the release: {error!r}", file=sys.stderr)
        return EXIT_CANNOT_RUN

    for problem in problems:
        print(f"::error::{problem}")
    if problems:
        return EXIT_PROBLEMS_FOUND
    print(f"{options.tag}: the tag, both packages and the changelog agree.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
