# AGENTS.md

This file tells AI coding assistants, such as Claude Code and Codex, how to work in this repository; [CONTRIBUTING_AI.md](CONTRIBUTING_AI.md) explains the same rules more fully. People start with [CONTRIBUTING.md](CONTRIBUTING.md), which is short.

If you're working on behalf of the maintainer, also follow [AGENTS_MAINTAINER.md](AGENTS_MAINTAINER.md). If you're working for anyone else, you can skip it.

## Project overview

Turns the drawings ChatGPT writes in its answers, SVG templates with JavaScript expressions inside, into plain SVG. A TypeScript and a Python package do the same work and must give the same result.

Both packages work in the same steps: cut the template into text, expressions, and blocks; evaluate each expression within a budget; write the markup; and finish it as an SVG file. Before changing a step, read:

- [docs/drawings.md](docs/drawings.md): what a drawing may hold, and the limits.
- [cases/README.md](cases/README.md): the shared cases, which define the behavior of both packages.
- In TypeScript, `typescript/src/genui/expr.ts` for expressions, `svg.ts` beside it for a drawing, `answer.ts` for a whole answer, with `markdown-code.ts` for its code blocks, `page-lexer.ts` for the texts in its tags and braces, and `look-ahead.ts` for the count of what is read ahead, and the top of `budget.ts` for what counts as work. In Python, `python/src/genui_svg_render/_evaluator.py`, `_template.py`, `_renderer.py`, `_standalone.py`, `_answer.py`, `_markdown_code.py`, `_page_lexer.py`, `_look_ahead.py`, and `_budget.py`.

Read [README.md](README.md) first, and the README of the part you're working on before changing it.

The repository follows the template's layout, with each kind of content in its own top-level folder:

- `docs/`: the repository's own documentation, the shared style guides in `docs/style/`, and the guides to approval, branches, merging, releasing, and the repository itself in `docs/maintaining/`.
- `python/`, `typescript/`: the code in each language. Put new code in its language's folder; CI starts checking a language once its project is in place there. A project's build, package metadata, and tests read only its own folder and shared files outside the language folders that aren't Markdown: never another language's folder, and never Markdown outside its own folder, such as the root README: [CONTRIBUTING_AI.md](CONTRIBUTING_AI.md#what-a-project-may-read) explains why.
- Only the languages this repository uses have folders, guides, and CI jobs. Adding another one is a template update, not a new folder made by hand: [Adding a language](docs/maintaining/repository.md#adding-a-language) says how, and it needs the maintainer's approval. Never remove a language from `.copier-answers.yml`, or change the kind or the license there, and never add a `content/` folder: CI fails on each.
- `cases/`: the shared cases, which the tests of both languages run.
- `tools/`: the repository's own development tools.
- The governance files, such as this one, stay at the root.

## Setup and checks

Run the checks for every part your change touches before proposing a commit; [CONTRIBUTING_AI.md](CONTRIBUTING_AI.md#running-the-checks) has the full list. These are the commands CI runs, the same as in CONTRIBUTING_AI.md. Each language's block applies once its project is in place; until then, report its checks as not yet available, with the reason.

```bash
# Markdown, from the repository root, with python-text-tools checked out beside
# this repository at the commit CI uses (CONTRIBUTING_AI.md shows how); only tracked
# files are checked
uv run --locked --no-dev --project tools python tools/markdown/check_markdown.py --unwrap-markdown ../python-text-tools/unwrap-markdown/src/unwrap_markdown.py

# The repository's tools, starting from the repository root
cd tools
uv sync --locked
uv run --locked ruff format --check .
uv run --locked ruff check .
uv run --locked mypy .
uv run --locked pytest
cd ..

# Python, in python/, with uv
uv sync --locked
uv run --locked ruff format --check .
uv run --locked ruff check .
uv run --locked mypy --strict .
uv run --locked pytest

# TypeScript, in typescript/, with Node.js; "check" runs tsc, ESLint, Prettier's check, and Vitest
npm ci
npm run check
```

- Report exactly what ran and what passed. Never invent a test result, and never call a check that couldn't run a pass.
- Never create or update a lock file (`uv.lock`, `package-lock.json`, `packages.lock.json`) without approval. If one is out of date, stop and tell the maintainer.
- When asked to use a tool, such as unwrap-markdown, run it as its documentation says. If it fails, report the exact error and stop; don't do its job some other way, which would lose the checks the tool exists for.

## Writing Markdown

- **Every paragraph is one unwrapped line.** Never wrap Markdown at 80 columns or any other width. CI checks every tracked Markdown file with unwrap-markdown, except those listed in `.unwrapignore`, and the same rule applies to pull request descriptions. Never add a file to `.unwrapignore` to make the check pass; fix the file, and ask the maintainer if you think it truly must not be unwrapped.
- **If lines must stay separate, end each one except the last with a backslash (`\`).** A stack of lines such as `**Term:** phrase`, one per line, is one paragraph in Markdown: GitHub already shows it as one run-on line, and unwrap-markdown joins it. Assistants write this pattern constantly; use a backslash, or a list when the lines are items, and never two trailing spaces. [Content style](docs/style/content.md) has the details.
- Commit message bodies are plain text wrapped at about 80 columns, not Markdown.

## Code style and tests

Follow [STYLE.md](STYLE.md), and the file for your language in [docs/style/](docs/style/): [Python](docs/style/python.md), [TypeScript](docs/style/typescript.md), with [Content](docs/style/content.md) for Markdown. In short:

- Every docstring or doc comment is a specification written from the intended behavior, detailed enough to implement the function from, including its traps. Documentation always says more than the name.
- Comments explain why, not what. Names are full words that say exactly what a value is: ask "the result of what?" before writing `result`. Types are complete, in strict mode.
- Tests are named for what they check, the condition, and the expected result, in the form the language's guide gives; have documentation saying why they exist; follow Arrange-Act-Assert with an explaining comment on every section, never a bare label; and check expected values worked out independently of the code.
- Fix bugs test first: write the test, see it fail, then fix the code and see it pass. Never delete, skip, or weaken a test to make it pass.
- Fix every warning at its source; a suppression is narrow, names the rule, and says why.
- New dependencies must be well established and meet the [license rules](CONTRIBUTING_AI.md#licenses): permissive licenses for anything published or installed with what's published, dependencies of dependencies included (Apache 2.0 accepted; any other license needs approval; never the GPL family or source-available licenses), and any OSI-approved license for development-only tools. A source-available build-time analyzer, or a proprietary tool used only during development, needs the maintainer's approval, and no required check may need a paid tool.
- Never reformat test fixtures or data files whose exact bytes matter.

## Rules specific to this repository

[CONTRIBUTING.md](CONTRIBUTING.md#this-repository) explains each of these:

- **Change both packages together.** A change in what one package does, its refusals and its charges to the budget included, is made in the other in the same pull request, with a shared case.
- **Never write a case's expected result by hand,** and never change one to make a test pass. The scripts in `typescript/scripts/` write them; read each new result and check that it's right.
- **Never edit the files under `cases/suites/`** or reformat anything in `cases/`. Their exact bytes matter.
- **Treat a drawing as hostile.** Reach nothing through a drawing's names that isn't on a list of what is allowed, charge the budget before the work is done, and use no pattern that can read the same text again and again.
- **Add no runtime dependency** to either package.

## Commits and pull requests

Before writing a commit message or pull request description, gather the evidence as the [commit message guide for AI assistants](COMMIT_MESSAGE_GUIDE_AI.md#gather-the-evidence-first) describes: the diff, and enough of `git log -p` to know what led to the change, the whole branch for a pull request.

When you write a commit message or pull request description for someone, use the full format in the [commit message guide for AI assistants](COMMIT_MESSAGE_GUIDE_AI.md): a Conventional Commits subject, a plain-text body wrapped at about 80 columns that explains why the change was made and how it works, in the guide's sections, and a pull request description that fills in the detailed template, `.github/PULL_REQUEST_TEMPLATE/detailed.md`. The maintainer's own substantial work follows it too. **A person writing up their own small contribution doesn't**, even if you helped with the change: they can use the short template and a clear subject, as CONTRIBUTING_AI.md's [Making a small fix](CONTRIBUTING_AI.md#making-a-small-fix) says. Don't impose the detailed handoff on them; just make sure your help is credited, in the pull request or with the trailer below.

- Work on a feature branch from the latest `main`, named like `fix/short-description`, and bring it into `main` only through a pull request. Nothing is merged, tagged, or released without the maintainer's approval, as [Approval and privacy](docs/maintaining/approval.md) describes, and `main` is protected.
- End every commit you make with a trailer naming you and your model, such as `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`, and nothing that links to a private session.
- **Pushing a `v*` tag starts a release, which may publish packages and can't be undone.** Never create or push one unless the maintainer has approved that release.
- Never delete a branch, merged ones included. The one exception is archiving, when the maintainer approves it, as [Archiving a branch](docs/maintaining/branches.md#archiving-a-branch) describes. That includes the temporary copies you make before a rebase: they stay, on this computer only.
- Before a pull request merges, its branch is rebased onto `main`, as [Rebasing onto `main`](docs/maintaining/branches.md#rebasing-onto-main) describes: make a clearly named local copy first, check that it holds everything already on GitHub, compare the commits afterward, and push only that branch, naming the exact commit you push and, in the lease, the exact commit being replaced. Never use a bare `--force`, or `--force-with-lease` without that commit. In the maintainer's repository this needs the maintainer's approval; in a contributor's own fork it's up to the contributor. Otherwise don't amend or rebase published commits, force-push, or change branch protection unless the maintainer explicitly approves it for that case. If history seems to need rewriting, stop and ask.
- Never edit `.copier-answers.yml` by hand. Template updates arrive through `copier update`, as [Updating from the template](docs/maintaining/repository.md#updating-from-the-template) describes.

## Security and privacy

- Report security problems privately, as [SECURITY.md](SECURITY.md) describes.
- Never put personal email addresses, credentials, private paths, session links, or conversation IDs in files, commits, trailers, or pull requests. Everything in this repository is public.

If anything here conflicts with the documents it links to, those documents win; point out the conflict to the maintainer.
