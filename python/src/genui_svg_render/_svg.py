"""Renders the ``<svg>`` drawings ChatGPT writes in its generative-UI markup.

The markup is JSX with Svelte-style blocks::

    {#each [64,160,256] as x, i} … {/each}
    {#if i===0} … {:else if i===1} … {:else} … {/if}
    cx={x}   d={`M${x-20} 65`}   <text>{i}</text>   strokeWidth="2"

``genui_svg_to_svg`` runs the blocks and expressions and makes the result stand on its
own. It works on text only: it reads no files and makes no network calls.

Drawings are untrusted input, and the result is not sanitized. A drawing can hold
scripts and links, so do not put the result into a web page as it is.
"""

from genui_svg_render._budget import Budget, drawing_budget
from genui_svg_render._errors import refuses_deep_recursion
from genui_svg_render._renderer import render_template
from genui_svg_render._standalone import SvgOptions, make_standalone
from genui_svg_render._text import from_units, to_units


@refuses_deep_recursion
def genui_svg_to_svg(markup: str, options: SvgOptions | None = None) -> str:
    """Turn a drawing's template into plain SVG.

    Args:
        markup: The template, from ``<svg`` to ``</svg>``.
        options: The color and font to use where the drawing leans on the page.

    Returns:
        The SVG. It is not sanitized.

    Raises:
        ExprError: If the template is broken, uses something that is not supported or
            not allowed, or needs too much work. Keep the drawing as it was then.

    Example:
        >>> genui_svg_to_svg('<svg color="red" font-family="f">{1 + 1}</svg>')
        '<svg color="red" font-family="f" xmlns="http://www.w3.org/2000/svg">2</svg>'

    """
    return to_valid_svg(expand_template(markup), options)


@refuses_deep_recursion
def expand_template(markup: str, budget: Budget | None = None) -> str:
    """Run a template's blocks and expressions, the first half of the work.

    Args:
        markup: The template.
        budget: How much work it may do, which running it uses up; a fresh
            ``drawing_budget()`` when left out.

    Returns:
        Markup that holds only literal values.

    Raises:
        ExprError: As ``genui_svg_to_svg`` does.

    """
    return from_units(
        render_template(
            to_units(markup), drawing_budget() if budget is None else budget
        )
    )


@refuses_deep_recursion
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
