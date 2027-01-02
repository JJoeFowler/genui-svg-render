"""Renders the ``<svg>`` drawings ChatGPT writes in its generative-UI markup.

The markup is JSX with Svelte-style blocks::

    {#each [64,160,256] as x, i} … {/each}
    {@body const x = 5}
    {#if i===0} … {:else if i===1} … {:else} … {/if}
    cx={x}   d={`M${x-20} 65`}   <text>{i}</text>   strokeWidth="2"

``genui_svg_to_svg`` runs the blocks and expressions and makes the result stand on its
own, and ``drawings_in_answer`` does that for every drawing of an answer. They work on
text only: they read no files and make no network calls.

Drawings are untrusted input, and the result is not sanitized. A drawing can hold
scripts and links, so do not put the result into a web page as it is.
"""

from collections.abc import Mapping

from genui_svg_render._answer import AnswerDrawing, find_drawings
from genui_svg_render._budget import DEFAULT_MAX_STEPS, Budget, drawing_budget
from genui_svg_render._convert import scope_from_python
from genui_svg_render._definitions import Surroundings
from genui_svg_render._errors import refusing
from genui_svg_render._renderer import read_template, run_template
from genui_svg_render._standalone import SvgOptions, draw_template, make_standalone
from genui_svg_render._text import from_units, to_units


@refusing
def genui_svg_to_svg(
    markup: str,
    options: SvgOptions | None = None,
    *,
    scope: Mapping[str, object] | None = None,
    max_steps: int = DEFAULT_MAX_STEPS,
) -> str:
    """Turn a drawing's template into plain SVG.

    Args:
        markup: The template, from ``<svg`` to ``</svg>``. The ``{@body const …}`` lines
            it needs may stand before it.
        options: The color and font to use where the drawing leans on the page.
        scope: Names the drawing uses that it doesn't define itself, with their values,
            as for ``eval_expr``. They are copied, so the drawing can't change them.
        max_steps: How many steps of work it may take before it is refused with
            ``too-much-work``: a whole number from 1 up to 2^53 - 1. Lower it where a
            drawing must be done soon, and raise it for one that needs more. It limits
            counted steps and not seconds.

    Returns:
        The SVG. It is not sanitized.

    Raises:
        ExprError: If the template is broken, uses something that is not supported or
            not allowed, or needs too much work. Keep the drawing as it was then.
        TypeError: If the scope holds a value a drawing can't use, or ``max_steps`` is
            no ``int``.
        ValueError: If ``max_steps`` is below 1, or 2 to the power of 53 or more.

    Example:
        >>> genui_svg_to_svg('<svg color="red" font-family="f">{1 + 1}</svg>')
        '<svg color="red" font-family="f" xmlns="http://www.w3.org/2000/svg">2</svg>'

    """
    budget = drawing_budget(max_steps)
    names = scope_from_python(scope or {})
    options = options or SvgOptions()
    page = (to_units(options.ink), to_units(options.font))
    return from_units(
        draw_template(
            read_template(to_units(markup)), budget, Surroundings(names), page
        )
    )


@refusing
def drawings_in_answer(
    answer: str,
    options: SvgOptions | None = None,
    *,
    scope: Mapping[str, object] | None = None,
    max_steps: int = DEFAULT_MAX_STEPS,
) -> list[AnswerDrawing]:
    """Give every drawing in a ChatGPT answer as an SVG file of its own.

    The ``{@body const …}`` lines of the answer give the drawings their names, in the
    state the page first shows. A drawing inside an ``{#each}`` gives one SVG for each
    round, and one inside an ``{#if}`` is only there when the condition holds. A drawing
    in a code block or in inline code is an example and is left out.

    Args:
        answer: The answer's text, as ChatGPT wrote it.
        options: The color and font to use where a drawing leans on the page.
        scope: Names the drawings can see, as for ``genui_svg_to_svg``.
        max_steps: How many steps of work each drawing may take, as for
            ``genui_svg_to_svg``. All together may take twice as many, and at most
            2^53 - 1.

    Returns:
        The drawings in the order the page shows them, each with its place in the answer
        and either its SVG or the reason it was refused. One that is refused, such as
        the last one of an answer that was cut off, doesn't affect the others. The SVGs
        are not sanitized.

    Raises:
        TypeError: As ``genui_svg_to_svg`` does.
        ValueError: As ``genui_svg_to_svg`` does.
        ExprError: If the answer has more than two million UTF-16 units, before anything
            in it is read.

    Example:
        >>> [drawing] = drawings_in_answer("Look: {@body const r = 4} <svg>{r}</svg>")
        >>> drawing.start, drawing.error
        (26, None)

    """
    return find_drawings(
        answer, options or SvgOptions(), scope_from_python(scope or {}), max_steps
    )


@refusing
def expand_template(
    markup: str,
    budget: Budget | None = None,
    *,
    scope: Mapping[str, object] | None = None,
) -> str:
    """Run a template's blocks and expressions, the first half of the work.

    Args:
        markup: The template.
        budget: How much work it may do, which running it uses up; a fresh
            ``drawing_budget()`` when left out.
        scope: Names the drawing can see, as for ``genui_svg_to_svg``.

    Returns:
        Markup that holds only literal values.

    Raises:
        ExprError: As ``genui_svg_to_svg`` does.
        TypeError: As ``genui_svg_to_svg`` does.

    """
    return from_units(
        run_template(
            read_template(to_units(markup)),
            drawing_budget() if budget is None else budget,
            Surroundings(scope_from_python(scope or {})),
        )
    )


@refusing
def to_valid_svg(svg: str, options: SvgOptions | None = None) -> str:
    """Make literal markup into SVG that stands on its own, the second half.

    Args:
        svg: The markup, with no expressions or blocks left in it.
        options: The color and font to use where the drawing leans on the page.

    Returns:
        The SVG. It is not sanitized.

    Raises:
        ExprError: If the markup is longer than 2,000,000 characters.

    """
    options = options or SvgOptions()
    return from_units(
        make_standalone(to_units(svg), to_units(options.ink), to_units(options.font))
    )
