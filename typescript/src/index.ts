/**
 * genui-svg-render: turns a ChatGPT generative-UI drawing template into plain
 * SVG. This module is the package's whole public interface; `genui/expr.ts` holds
 * the expression evaluator, and what it exports beyond this list is for the
 * rest of the library.
 *
 * The library works on strings only: it reads no files, makes no network
 * calls, and never turns text into code with `eval` or `new Function`. Drawings
 * are untrusted input; the package's README says what a caller must do about
 * that.
 */
export { drawingBudget, evalExpr, ExprError } from "./genui/expr.js";
export type { Budget } from "./genui/expr.js";
