"""What the package ships beside its code."""

from importlib import resources
from pathlib import Path

import pytest

PYTHON_FOLDER = Path(__file__).parent.parent
REPOSITORY_ROOT = PYTHON_FOLDER.parent


@pytest.mark.parametrize(
    "file_name",
    [
        pytest.param("LICENSE", id="license"),
        pytest.param("THIRD_PARTY_NOTICES", id="notices"),
    ],
)
def test_legal_file_in_the_package_matches_the_repository(file_name: str) -> None:
    """The package carries the repository's current license and notices.

    A package can only include files from its own folder, so these are copies. One left
    behind after the original changed would publish the package without a notice that
    its code requires.
    """
    # Arrange: the original, which is the one people edit.
    original = (REPOSITORY_ROOT / file_name).read_bytes()

    # Act: read the copy that the package is built with.
    copy = (PYTHON_FOLDER / file_name).read_bytes()

    # Assert: the same bytes, so nothing is missing or out of date.
    assert copy == original


def test_package_is_marked_as_typed() -> None:
    """Type checkers use the package's own types.

    Without the empty ``py.typed`` file they ignore every annotation in an installed
    package, and nothing else would show that it had gone missing.
    """
    # Arrange: the package as Python finds it, not as a path in this folder.
    package = resources.files("genui_svg_render")

    # Act: look for the marker beside the code, which is the only place type checkers
    # look.
    is_marked = (package / "py.typed").is_file()

    # Assert: it's there. The file is empty, so there is nothing more to check. This
    # looks at the package as these tests see it, and not at the file that is uploaded.
    assert is_marked
