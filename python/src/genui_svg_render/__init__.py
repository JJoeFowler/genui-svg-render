"""Turns a ChatGPT generative-UI drawing template into plain SVG.

The Python counterpart of the TypeScript package in ``typescript/``. Both give the same
result for the shared cases in ``cases/``. So far this package evaluates the expressions
of a drawing; the renderer comes next.
"""

from genui_svg_render._budget import Budget, drawing_budget
from genui_svg_render._errors import ExprError, RefusalCode
from genui_svg_render._expr import eval_expr
from genui_svg_render._values import UNDEFINED

__all__ = [
    "UNDEFINED",
    "Budget",
    "ExprError",
    "RefusalCode",
    "drawing_budget",
    "eval_expr",
]
