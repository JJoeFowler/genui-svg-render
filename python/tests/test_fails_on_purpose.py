"""One test that fails on purpose, to show that CI notices. Never merge it."""


def test_fails_on_purpose() -> None:
    """The expected value is wrong on purpose."""
    # Arrange: a sum whose result is known.
    total = 1 + 1

    # Act and Assert: 3 is wrong on purpose.
    assert total == 3
