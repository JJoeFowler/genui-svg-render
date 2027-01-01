"""Turns a ChatGPT generative-UI drawing template into plain SVG.

This module is the package's whole public interface. It is the Python counterpart of the
TypeScript package in ``typescript/``, and both give the same result for the same
drawing.

Drawings are untrusted input, and the output is not sanitized; the package's README says
what a caller must do about that.
"""

from genui_svg_render._answer import AnswerDrawing
from genui_svg_render._budget import Budget, drawing_budget
from genui_svg_render._errors import ExprError, RefusalCode
from genui_svg_render._expr import eval_expr
from genui_svg_render._standalone import SvgOptions
from genui_svg_render._svg import (
    drawings_in_answer,
    expand_template,
    genui_svg_to_svg,
    to_valid_svg,
)
from genui_svg_render._values import UNDEFINED

__all__ = [
    "UNDEFINED",
    "AnswerDrawing",
    "Budget",
    "ExprError",
    "RefusalCode",
    "SvgOptions",
    "drawing_budget",
    "drawings_in_answer",
    "eval_expr",
    "expand_template",
    "genui_svg_to_svg",
    "to_valid_svg",
]
