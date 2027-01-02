"""Where ``Math.random()`` of a drawing gets its numbers.

A drawing that asks for one gets the next of a generator for the whole package. A
definition around the drawings of an answer needs more: JavaScript works
``const v = Math.random()`` out once, and every drawing that uses ``v`` shows the same
number. Here a definition is worked out again for each drawing, which pays for it, and
its value isn't kept from one to the next. So while a definition is worked out, the
numbers come from a sequence of its own, which starts anew each time. The same code then
asks the same questions in the same order and comes to the same values.
"""

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from random import Random

# Not for secrets, as Math.random isn't in JavaScript either. It is separate from
# Python's shared one, so a drawing doesn't change the numbers of a caller who set a
# seed.
_UNSEEDED = Random()  # noqa: S311


class _Source(threading.local):
    """What the code that runs now gets its numbers from, for each thread its own.

    It is not kept with a budget, because a built-in such as
    ``DIL.useState(Math.random)`` calls the function without knowing any budget. Within
    a thread only one drawing runs at a time.

    Attributes:
        seed: The text that decides the numbers, or None for any numbers.
        generator: What gives them; None until the first one is asked for.

    """

    seed: str | None = None
    generator: Random | None = None


_SOURCE = _Source()


def next_random() -> float:
    """Give the next number of ``Math.random()``.

    Most definitions ask for none, so a generator with a seed is only made for the
    first.

    Returns:
        A number from 0 up to 1.

    """
    if _SOURCE.seed is None:
        return _UNSEEDED.random()
    if _SOURCE.generator is None:
        _SOURCE.generator = Random(_SOURCE.seed)  # noqa: S311 - not for secrets
    return _SOURCE.generator.random()


@contextmanager
def seeded(seed: str) -> Iterator[None]:
    """Let a text decide the random numbers of what runs inside.

    What ran before gets its own source back afterwards, at the place where it was, also
    after an error. A definition is worked out in the middle of the drawing or of
    another definition, and how many numbers it takes must not change what those get.

    Args:
        seed: The text. The same one gives the same numbers, and another one others.

    Yields:
        Nothing.

    """
    before = _SOURCE.seed, _SOURCE.generator
    _SOURCE.seed, _SOURCE.generator = seed, None
    try:
        yield
    finally:
        _SOURCE.seed, _SOURCE.generator = before
