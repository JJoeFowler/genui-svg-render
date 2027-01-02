"""The one error a drawing can cause, and the codes for its reasons."""

from collections.abc import Callable
from enum import StrEnum
from functools import wraps


class RefusalCode(StrEnum):
    r"""Why an input was refused: the codes of ``docs/drawings/error-codes.md``.

    Attributes:
        TOO_MUCH_WORK: It spent the budget's steps or size.
        TOO_LARGE: The markup passed its length cap.
        TOO_DEEP: Brackets, calls or blocks are nested too deeply.
        UNKNOWN_NAME: It names something not in scope or among the allowed globals.
        BLOCKED: It reaches for a property or function that is never allowed.
        UNSUPPORTED_PROPERTY: It reads an inherited property that is not allowed.
        SYNTAX: The expression is not in the supported language.
        BAD_ESCAPE: A ``\u`` or ``\x`` escape is malformed.
        BAD_TYPE: A value is the wrong kind for what is done with it.
        BAD_TEMPLATE: A block is unclosed, misplaced or malformed.
        NATIVE_ERROR: A built-in the expression called failed, where JavaScript's
            own would throw.

    """

    TOO_MUCH_WORK = "too-much-work"
    TOO_LARGE = "too-large"
    TOO_DEEP = "too-deep"
    UNKNOWN_NAME = "unknown-name"
    BLOCKED = "blocked"
    UNSUPPORTED_PROPERTY = "unsupported-property"
    SYNTAX = "syntax"
    BAD_ESCAPE = "bad-escape"
    BAD_TYPE = "bad-type"
    BAD_TEMPLATE = "bad-template"
    NATIVE_ERROR = "native-error"


# How many characters of a refusal's message are kept. It can quote a name that the
# drawing made a million characters long, and an answer keeps the refusal of each of its
# drawings.
_MAX_MESSAGE = 200


class ExprError(Exception):
    """A drawing that is broken, unsupported or over the limits.

    Callers catch it to keep the drawing as its source. Any other error from this
    package is a bug, or a wrong argument from the caller.

    Attributes:
        code: Why, as a code that stays the same when the message is reworded.

    """

    def __init__(self, message: str, code: RefusalCode) -> None:
        """Make the error.

        Args:
            message: What was wrong, for a person. Only the start of a long one is
                kept.
            code: The same, for a program.

        """
        if len(message) > _MAX_MESSAGE:
            message = f"{message[:_MAX_MESSAGE]}…"
        super().__init__(message)
        self.code = code

    def __reduce__(self) -> tuple[type["ExprError"], tuple[str, RefusalCode]]:
        """Say how to make the error again, as pickling and copying do.

        An exception is remade from its message alone by default, which fails here. One
        refused drawing would then break a whole pool of worker processes.

        Returns:
            The class and what to call it with.

        """
        return type(self), (str(self), self.code)


def as_refusal(error: ExprError | RecursionError) -> ExprError:
    """Make a refusal that can be kept.

    Args:
        error: What was raised while a drawing was read or run.

    Returns:
        The same refusal, without the frames a raised one holds on to, and with them
        everything the drawing had made.

    """
    if isinstance(error, RecursionError):
        return too_deep_for_python()
    return ExprError(str(error), error.code)


def refusing[**P, R](function: Callable[P, R]) -> Callable[P, R]:
    """Make a public function give each refusal as an error of its own.

    A program may keep the error for a report, and it must not keep the drawing's values
    alive (``as_refusal``). The same goes for when Python's own stack runs out. The
    limits on nesting fit in it several times over, but a caller that has used most of
    it already must still get the one error it expects.

    Args:
        function: The function.

    Returns:
        The same function, with every ``ExprError`` made anew and ``RecursionError``
        turned into one.

    """

    @wraps(function)
    def run(*args: P.args, **kwargs: P.kwargs) -> R:
        """Call the function.

        Returns:
            What it returns.

        Raises:
            ExprError: As the function does, and in place of a ``RecursionError``.

        """
        try:
            return function(*args, **kwargs)
        except (ExprError, RecursionError) as error:
            refusal = as_refusal(error)
        # Not raised above: there it would keep the old error as its context.
        raise refusal

    return run


def too_deep_for_python() -> ExprError:
    """Make the error for when Python's own stack runs out.

    Returns:
        The error, to be raised.

    """
    return ExprError(
        "The drawing is nested too deeply for what is left of the stack",
        RefusalCode.TOO_DEEP,
    )


def native_error(message: str) -> ExprError:
    """Make the error for a built-in that JavaScript would have thrown.

    Args:
        message: What was wrong, close to V8's own words.

    Returns:
        The error, to be raised.

    """
    return ExprError(message, RefusalCode.NATIVE_ERROR)
