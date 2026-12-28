/**
 * genui-svg-render: turns a ChatGPT generative-UI drawing template into plain
 * SVG. This module is the package's whole public interface; `genui/expr.ts`
 * holds the expression evaluator and `genui/svg.ts` the template renderer, and
 * what they export beyond this list is for each other.
 *
 * The library works on strings only: it reads no files, makes no network
 * calls, and never turns text into code with `eval` or `new Function`. Drawings
 * are untrusted input, and the output is not sanitized; the package's README
 * says what a caller must do about that.
 */
export { drawingBudget, evalExpr, ExprError } from "./genui/expr.js";
export type { Budget, RefusalCode } from "./genui/expr.js";
export { expandTemplate, genuiSvgToSvg, toValidSvg } from "./genui/svg.js";
export type { SvgOptions } from "./genui/svg.js";
