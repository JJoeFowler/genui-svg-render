"""Runs functions that call themselves without using up Python's call stack.

Python stops at about 1,000 calls inside each other, counting the caller's own, while
JavaScript allows around ten times as many. An expression may nest 200 levels and hold
an array 2,000 levels deep. Walking either by ordinary recursion would refuse drawings
that JavaScript accepts, and which ones would depend on who called.

A function written for this is a generator: where it would call itself, it yields the
new generator and is sent that one's result.
"""

from collections.abc import Generator
from typing import cast

# A walk yields the walks it needs, each of which gives a ``Step`` that is sent back to
# it, and ends with a ``Result``.
type Walk[Step, Result] = Generator[Walk[Step, Step], Step, Result]


def run_walk[Step](walk: Walk[Step, Step]) -> Step:
    """Run a walk and everything it asks for.

    Args:
        walk: A generator that has not started.

    Returns:
        Its result.

    Raises:
        ExprError: Whatever any of the walks raises, at once. The walks waiting for it
            are dropped and never see it.

    """
    # The walks waiting for each other, the one that is running last.
    walks = [walk]
    # What the last walk gave. The None sent to a new walk only starts it, which is what
    # Python asks for; the checker cannot see that it never arrives as a result.
    result = cast(Step, None)
    while walks:
        try:
            inner = walks[-1].send(result)
        except StopIteration as finished:
            walks.pop()
            result = finished.value
        else:
            walks.append(inner)
            result = cast(Step, None)
    return result
