"""Runs something with little of Python's call stack left, as a busy caller would."""

import sys
from collections.abc import Callable


def run_with_room_for(calls: int, run: Callable[[], object]) -> object:
    """Call a function with room for only so many calls inside each other.

    Args:
        calls: About how many calls may still be made inside each other.
        run: The function.

    Returns:
        What it returns.

    """
    # The room is counted from the calls that are open already.
    open_calls = 0
    frame = sys._getframe()
    while frame.f_back is not None:
        frame = frame.f_back
        open_calls += 1

    # The limit is put back whatever happens, because it applies to the whole program.
    limit = sys.getrecursionlimit()
    sys.setrecursionlimit(open_calls + calls)
    try:
        return run()
    finally:
        sys.setrecursionlimit(limit)
