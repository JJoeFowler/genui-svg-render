# genui-svg-render (TypeScript)

The TypeScript package of genui-svg-render, a library that will turn a ChatGPT generative-UI drawing template, an `<svg>` written in JSX with Svelte-style blocks and expressions, into plain SVG. It has no runtime dependencies.

**Not published yet.** No version of this package is on npm, and it exports nothing so far.

## Develop

Node.js 22.12 or newer is needed for the development tools. In this folder:

```bash
npm ci
npm run check
```

`npm run build` writes the library to `dist/`.

## Shared cases

Behavior is tested by the shared cases in [`cases/`](../cases/README.md), plain data that every implementation of this library must pass. The format and the code that reads it are here; the cases themselves come with the code they test. A TypeScript test is for what a case cannot express, such as which names the package exports.
