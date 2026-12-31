"""Check the finished packages just before a release is published.

``check_release.py`` checks the version in the source. This script checks the built
files, because those are what gets published. The release workflow runs it in a job of
its own, after the job that built and tried them.

It checks that:

- the folder holds one npm package, one wheel and one source distribution, all named
  for this version, and nothing else;
- the name and the version inside each of them are right;
- the npm package names this repository. npm compares that with where the workflow runs,
  and would refuse the package only after PyPI has published its own;
- the npm package is an archive just as npm writes them. npm reads one with other code
  than Python does, and in an unusual one the two can find different files under the
  same name;
- the npm package has no ``publishConfig``. npm would take settings from it while it
  publishes, such as another registry or a proxy for the connection.

It only reads the files, as data. Nothing in them is unpacked or run.

Exit status: 0 when everything is right, 1 when something isn't, with one line for each
problem, and 2 when a file can't be read.

Usage, from the repository root::

    uv run --locked --no-dev --project tools \
        python tools/release/check_packages.py --tag v1.0.0 packages
"""

import argparse
import json
import re
import sys
import tarfile
import zipfile
import zlib
from collections.abc import Sequence
from email.parser import BytesParser
from pathlib import Path
from typing import Final

NPM_NAME: Final = "genui-svg-render"
PYTHON_NAME: Final = "genui-svg-render"
# Python's packaging rules write a name this way in the name of a file.
PYTHON_FILE_NAME: Final = "genui_svg_render"

# npm compares it with the repository that publishes, capitals included.
REPOSITORY_URL: Final = "git+https://github.com/JJoeFowler/genui-svg-render.git"

# How a tar archive is laid out: blocks of this many bytes, a header for each file.
TAR_BLOCK: Final = 512
# The one form of header that ``npm pack`` writes, field by field. The whole header
# has to match, because programs differ in what they make of odd values in most fields.
# A name here has no part that ends with a dot, so it can't lead to another folder.
NPM_HEADER: Final = re.compile(
    rb"(?P<name>package(?:/[A-Za-z0-9_.@+-]*[A-Za-z0-9_@+-])+)\x00*+"  # 100 bytes.
    rb"000(?:644|755) \x00"  # Who may read and run it.
    rb"\x00{16}"  # The owner, left out.
    rb"(?P<size>[0-7]{10}) \x00"
    rb"[0-7]{10} \x00"  # The time.
    rb"(?P<checksum>[0-7]{6}) \x00"
    rb"0\x00{100}"  # An ordinary file, and no link.
    rb"ustar\x0000\x00{64}"  # The format, and the owner's name, left out.
    rb"000000 \x00000000 \x00"  # Only for devices.
    rb"\x00{167}"  # The rest of a longer path, and what is never used.
)
# What an archive ends with.
TAR_END: Final = bytes(2 * TAR_BLOCK)
# Tells zlib to expect gzip's header and checksum around the data.
GZIP_FORMAT: Final = 31

EXIT_PROBLEMS_FOUND: Final = 1
EXIT_CANNOT_RUN: Final = 2


class UnclearPackageError(ValueError):
    """A package from which it isn't clear what would be published."""

    def __init__(self, name: str) -> None:
        """Say what the package must hold.

        Args:
            name: The file that describes the package, as a path in the package.

        """
        super().__init__(
            f"it must hold {name} exactly once, as a regular file, and a tar archive "
            "nothing outside that folder"
        )


class UnusualArchiveError(ValueError):
    """An npm package that npm and Python could read differently."""

    def __init__(self, reason: str) -> None:
        """Say what is unusual.

        Args:
            reason: What isn't as npm writes it.

        """
        super().__init__(
            f"it isn't written the way npm does it: {reason}, so npm could read other "
            "files from it than this check does"
        )


def check_npm_tar(archive: Path) -> None:
    """Check that a tar archive is written exactly as ``npm pack`` does it.

    The format has extensions, such as a header that renames the next file, and
    programs disagree about damaged or unusual values. So instead of following what
    each program does with them, this accepts the one form that npm writes, and nothing
    else.

    Args:
        archive: The archive, a ``.tgz`` file.

    Raises:
        OSError: The archive can't be read.
        UnusualArchiveError: Something in it isn't as npm writes it.

    """
    unpacker = zlib.decompressobj(GZIP_FORMAT)
    try:
        content = unpacker.decompress(archive.read_bytes())
    except zlib.error as error:
        reason = "its compression is damaged"
        raise UnusualArchiveError(reason) from error
    # Behind the first compressed part, Python would look for another one. npm wouldn't.
    if not unpacker.eof or unpacker.unused_data:
        reason = "its compression ends too early, or something comes after it"
        raise UnusualArchiveError(reason)

    names: set[str] = set()
    position = 0
    while any(block := content[position : position + TAR_BLOCK]):
        header = NPM_HEADER.fullmatch(block)
        if header is None:
            reason = f"the header of {block[:100].rstrip(bytes(1))!r} is unusual"
            raise UnusualArchiveError(reason)

        # The sum of the header's bytes, with its own eight counted as spaces.
        start, end = header.start("checksum"), header.end("checksum") + 2
        total = sum(block[:start] + b" " * 8 + block[end:])
        if int(header["checksum"], 8) != total:
            reason = f"the header of {header['name']!r} has a wrong checksum"
            raise UnusualArchiveError(reason)

        # Windows and macOS don't tell capitals apart, so one could replace another.
        name = header["name"].decode("ascii").lower()
        if name in names:
            reason = f"{name!r} is there twice"
            raise UnusualArchiveError(reason)
        names.add(name)

        blocks = (int(header["size"], 8) + TAR_BLOCK - 1) // TAR_BLOCK
        position += TAR_BLOCK * (1 + blocks)

    if content[position:] != TAR_END:
        reason = "it doesn't end with exactly two empty blocks"
        raise UnusualArchiveError(reason)


def read_from_npm(archive: Path, name: str) -> bytes:
    """Read one file of the npm package, if npm would read the same one.

    Args:
        archive: The npm package.
        name: The file's full path in the archive.

    Returns:
        What the file holds.

    Raises:
        OSError: The archive can't be read.
        tarfile.TarError: The archive is damaged.
        UnclearPackageError: The file isn't there exactly once, or something lies
            outside its folder.
        UnusualArchiveError: npm could read something else from the archive.

    """
    check_npm_tar(archive)
    return read_from_tar(archive, name)


def read_from_tar(archive: Path, name: str) -> bytes:
    """Read one file of a tar archive without unpacking it.

    Args:
        archive: The archive, a ``.tgz`` or ``.tar.gz`` file.
        name: The file's full path in the archive.

    Returns:
        What the file holds.

    Raises:
        OSError: The archive can't be read.
        tarfile.TarError: The archive is damaged.
        UnclearPackageError: The file is missing, there twice or not a regular file,
            or something lies outside its folder and could take its place.

    """
    folder = name.rpartition("/")[0]
    with tarfile.open(archive, "r:gz") as tar:
        members = tar.getmembers()
        for member in members:
            parts = member.name.split("/")
            if parts[0] != folder or not {"", ".", ".."}.isdisjoint(parts):
                raise UnclearPackageError(name)
        found = [member for member in members if member.name == name]
        content = tar.extractfile(found[0]) if len(found) == 1 else None
        if content is None or not found[0].isreg():
            raise UnclearPackageError(name)
        return content.read()


def read_from_zip(archive: Path, name: str) -> bytes:
    """Read one file of a ZIP archive, such as a wheel, without unpacking it.

    Args:
        archive: The archive.
        name: The file's full path in the archive.

    Returns:
        What the file holds.

    Raises:
        OSError: The archive can't be read.
        UnclearPackageError: The file is missing, or there twice.
        zipfile.BadZipFile: The archive is damaged.

    """
    with zipfile.ZipFile(archive) as packed:
        if packed.namelist().count(name) != 1:
            raise UnclearPackageError(name)
        return packed.read(name)


def npm_problems(manifest_text: bytes, version: str) -> list[str]:
    """List what is wrong with the ``package.json`` inside the npm package.

    Args:
        manifest_text: What the file holds.
        version: The version being released, such as ``1.0.0``.

    Returns:
        One line for each problem; empty when it is right.

    Raises:
        ValueError: The file isn't valid JSON.

    """
    manifest = json.loads(manifest_text)
    if not isinstance(manifest, dict):
        return ["its package.json holds no object"]

    problems = [
        f"its {key} is {manifest.get(key)!r}, not {expected!r}"
        for key, expected in (("name", NPM_NAME), ("version", version))
        if manifest.get(key) != expected
    ]
    if "publishConfig" in manifest:
        problems.append("its package.json has a publishConfig")
    repository = manifest.get("repository")
    url = repository.get("url") if isinstance(repository, dict) else repository
    if url != REPOSITORY_URL:
        problems.append(f"its repository is {url!r}, not {REPOSITORY_URL!r}")
    return problems


def python_problems(metadata_text: bytes, version: str) -> list[str]:
    """List what is wrong with the metadata inside a wheel or source distribution.

    Args:
        metadata_text: What its ``METADATA`` or ``PKG-INFO`` file holds.
        version: The version being released, such as ``1.0.0``.

    Returns:
        One line for each problem; empty when it is right.

    """
    metadata = BytesParser().parsebytes(metadata_text, headersonly=True)
    return [
        f"its {key} is {metadata.get_all(key)!r}, not {expected!r}"
        for key, expected in (("Name", PYTHON_NAME), ("Version", version))
        if metadata.get_all(key) != [expected]
    ]


def package_problems(folder: Path, tag: str) -> list[str]:
    """List everything that is wrong with the finished packages.

    Args:
        folder: The folder with the ``npm`` and ``pypi`` folders in it.
        tag: The tag being released, such as ``v1.0.0``.

    Returns:
        One line for each problem; empty when the packages are ready.

    Raises:
        OSError: A file can't be read.

    """
    version = tag.removeprefix("v")
    python_root = f"{PYTHON_FILE_NAME}-{version}"
    npm_package = f"npm/{NPM_NAME}-{version}.tgz"
    wheel = f"pypi/{python_root}-py3-none-any.whl"
    source = f"pypi/{python_root}.tar.gz"

    expected = {npm_package, wheel, source}
    found = {
        path.relative_to(folder).as_posix()
        for path in folder.rglob("*")
        if not path.is_dir()
    }
    problems = [f"{name} is missing" for name in sorted(expected - found)]
    problems += [f"{name} doesn't belong here" for name in sorted(found - expected)]
    if problems:
        return problems

    # npm unpacks everything into a folder it calls "package".
    checks = (
        (npm_package, read_from_npm, "package/package.json", npm_problems),
        (wheel, read_from_zip, f"{python_root}.dist-info/METADATA", python_problems),
        (source, read_from_tar, f"{python_root}/PKG-INFO", python_problems),
    )
    for name, read, inside, find_problems in checks:
        try:
            wrong = find_problems(read(folder / name, inside), version)
        except (ValueError, tarfile.TarError, zipfile.BadZipFile) as error:
            wrong = [str(error)]
        problems += [f"{name}: {problem}" for problem in wrong]
    return problems


def main(arguments: Sequence[str] | None = None) -> int:
    """Run the check from the command line.

    Args:
        arguments: The command line without the program's name; None reads the real one.

    Returns:
        The exit status, as the module's description lists them.

    """
    parser = argparse.ArgumentParser(description="Check the finished packages.")
    parser.add_argument("--tag", required=True, help="the release tag, such as v1.0.0")
    parser.add_argument("folder", type=Path, help="the folder with the packages")
    options = parser.parse_args(arguments)

    try:
        problems = package_problems(options.folder, options.tag)
    except OSError as error:
        print(f"Can't check the packages: {error!r}", file=sys.stderr)
        return EXIT_CANNOT_RUN

    for problem in problems:
        print(f"::error::{problem}")
    if problems:
        return EXIT_PROBLEMS_FOUND
    print(f"{options.tag}: all three packages are there, and are this version.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
