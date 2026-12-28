"""A passing test with one lint warning, to show that CI notices. Never merge it."""

import os


def test_passes_with_an_unused_import() -> None:
    """Nothing uses the import above, on purpose."""
    assert 1 + 1 == 2
