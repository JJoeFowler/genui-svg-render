# genui-svg-render (TypeScript)

The TypeScript package of genui-svg-render, a library that turns a ChatGPT generative-UI drawing template into plain SVG. So far it has the evaluator for the expressions in a template; the renderer comes next. It has no runtime dependencies: it reads no files, makes no network calls, and never uses `eval` or `new Function`.

**Not published yet.** No version of this package is on npm.

## Use

```ts
import { evalExpr } from "genui-svg-render";

const value = evalExpr("`M${x - 20} 65`", { x: 64 });
```

| Export                              | What it does                                                          |
| ----------------------------------- | --------------------------------------------------------------------- |
| `evalExpr(source, scope?, budget?)` | Evaluates one expression.                                             |
| `ExprError`                         | Thrown for an expression that is broken, unsupported or over a limit. |
| `Budget`, `drawingBudget()`         | The limit on the work one drawing may do.                             |

## Treat drawings as untrusted

A drawing is written by a model, so any expression in it may be hostile.

- **The budget is not a hard limit on time or memory.** It refuses runaway expressions it can count, not every one. Run untrusted ones where they can be stopped, such as in a worker with a timeout.
- **Catch every error,** not only `ExprError`.

## Develop

Node.js 22.12 or newer is needed for the development tools. In this folder:

```bash
npm ci
npm run check
```

`npm run build` writes the library to `dist/`.

`src/genui/expr.ts` is an exact copy of ai-chat-exporter's, so version 1.0.0 behaves as it does there. For now the formatter and a few lint rules leave it alone, and a test fails if a byte changes.

## Shared cases

Most tests are not written in TypeScript. They are the shared cases in [`cases/`](../cases/README.md), plain data that every implementation of this library must pass, and `npm test` runs them all. Add a case there for any behavior that can be written as an input and what it must give; keep a TypeScript test only for what cannot, such as which names the package exports.

A case's expected result is never written by hand. It comes from the source the library was copied from. Write the case without its result, then run this with a checkout of [ai-chat-exporter](https://github.com/nikolaylosev/ai-chat-exporter), which is only read:

```bash
node scripts/upstream-cases.js <path to the checkout> --write
```

Without `--write` it only checks, and lists every case that differs. It needs Node.js 22.18 or newer, and the pinned commit present in the checkout. Once this library changes behavior on purpose, the cases for that change no longer match the old source, and this script is what will need to change.

## Where it comes from

The evaluator began as work contributed to [ai-chat-exporter](https://github.com/nikolaylosev/ai-chat-exporter) under the MIT License; the package carries that notice in `THIRD_PARTY_NOTICES`.
