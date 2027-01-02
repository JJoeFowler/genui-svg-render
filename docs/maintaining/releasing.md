# Releasing (for maintainers only)

> [!CAUTION]
>
> **FOR MAINTAINERS ONLY.** That means the maintainer and the AI assistants working for him. If you're contributing, you don't need this page.

This page covers the whole of a release: choosing the version number, preparing the release, tagging it, and publishing it.

Two packages are released, both named `genui-svg-render`: the TypeScript one on npm and the Python one on PyPI. They always have the same version number, even when only one has changed, so that the same number always means the same drawings come out the same. The first release is `1.0.0`.

A release is one annotated tag (a named, dated mark with a message) on `main`, `vMAJOR.MINOR.PATCH`. Pushing it publishes every package the repository builds, under that same version. **Publishing can't be undone**: PyPI, npm, NuGet, and the PowerShell Gallery all refuse to replace a published version.

Placeholders in angle brackets, such as `<release-commit-sha>`, stand for real values; they're never typed literally. In the commands, put the real version in place of `v0.1.0`.

![Five steps, from top to bottom. A pull request sets the version and the changelog; the maintainer approves the exact commit and tag; the tag is pushed, and from here nothing can be undone; the release workflow checks everything again and publishes the packages; the GitHub release is published from the tag.](../images/release-steps.svg)

## Contents

- [Choosing the version number](#choosing-the-version-number)
- [Preparing a release](#preparing-a-release)
- [Tagging a release](#tagging-a-release)
- [Publishing the packages](#publishing-the-packages)
- [Publishing the GitHub release](#publishing-the-github-release)

## Choosing the version number

The next version number is decided as part of the release approval. While the version is `0.x`:

- **A breaking change raises the minor version**, as in `0.1.0` to `0.2.0`: an incompatible change to the public API, a change to output that callers may rely on, or raising the minimum supported language or runtime version. It's marked as a [breaking change](../../COMMIT_MESSAGE_GUIDE_AI.md#the-subject-line) in its commit.
- **Everything else is a patch release**, as in `0.2.0` to `0.2.1`: new features that break nothing, fixes, speed improvements, documentation, and packaging fixes. Work that changes nothing a user installs, such as tests or CI, needs no release at all.

From `1.0.0`, the usual [semantic versioning](https://semver.org/) rules apply: a breaking change raises the major version, a new feature the minor version, and a fix the patch version.

For this library, a drawing that now comes out differently is a change to output that callers may rely on. Correcting output that was wrong, by JavaScript's or SVG's own rules, is a fix; so is drawing something that was refused before by mistake. Accepting more of JavaScript is a new feature.

Every release has a changelog entry, written for someone deciding whether to upgrade.

## Preparing a release

The version lives in each package's manifest, such as `python/pyproject.toml` or `typescript/package.json`, and in a section of `CHANGELOG.md`, and they must all agree. A release starts with an ordinary pull request into `main`, such as `build: prepare the 0.2.0 release`, that:

- sets every package's version, in the manifest and in the lockfile that records it too;
- turns the changelog's Unreleased section into the new version's section, with today's date;
- leaves a new, empty Unreleased section above it.

How to set the version, here to `0.2.0`:

- **Python:** change it in `python/pyproject.toml`, then run `uv lock` in `python/`, which updates `uv.lock`. CI refuses a `uv.lock` that still has the old version.
- **TypeScript:** run `npm version 0.2.0 --no-git-tag-version` in `typescript/`. It changes the version in `package.json` and `package-lock.json`, and nothing else. Don't use `npm install --package-lock-only`, which can change other entries. `npm ci` accepts a `package-lock.json` with the old version, so CI won't catch a forgotten one. The release workflow does, and stops before it publishes anything. The tag is already on GitHub by then and can't be moved or reused, so the fix is a new patch release.

Check in the diff that a lockfile changed in nothing but the version.

The first release also replaces the "Not published yet" lines in the three READMEs with install commands, and removes those in `SECURITY.md` and `CHANGELOG.md`. That waits until then because a name in an install command that nobody has registered yet could be registered by anyone.

Before opening that pull request, check that nothing was forgotten, the lockfiles included:

```bash
uv run --locked --no-dev --project tools python tools/release/check_release.py --tag v1.0.0
```

It's reviewed, approved, and [merged](merging.md) like any other change, and CI, the automatic checks, must pass on it.

## Tagging a release

Once the preparing pull request has merged, the tag goes on its commit on `main`.

**Before the first tag, finish the one-time setup** in [Publishing the packages](#publishing-the-packages), and check it as described there. Pushing the tag starts the publishing. If the `release` environment doesn't exist by then, GitHub creates it without any protection, and nobody is asked for approval.

**1. Check the commit and the tag name.** Check the commit out in a clean folder and run `check_release.py` on it once more, as shown [above](#preparing-a-release): a pushed tag can't be moved, so a mistake found afterward costs the version number. Then, in the maintainer's clone, where `origin` is this repository (check with `git remote -v`), confirm that the commit is on `main`, that it's the one the preparing pull request produced, and that the tag doesn't exist yet, locally or on GitHub:

```bash
git fetch origin main --tags
git merge-base --is-ancestor <release-commit-sha> origin/main
git show --no-patch --format=fuller <release-commit-sha>
git rev-parse --verify --quiet refs/tags/v0.1.0
git ls-remote --exit-code --tags origin refs/tags/v0.1.0
```

The last two commands check that the tag is absent, and their exit statuses matter more than their output: the first must exit with status 1, and the second with status 2. Check each on its own; don't chain them with `&&`. Any other failure, such as a network error, doesn't prove the tag is absent. If the tag already exists, stop and work out what happened rather than moving it.

**2. Ask for approval.** Show:

- the commit's SHA (its ID) and its tree, and the CI result for that commit;
- the version and tag name, and the exact tag message;
- the release title and notes;
- which of create, push, and publish you're asking to do.

One approval can cover creating the tag, pushing it, and publishing the GitHub release as one named sequence. If it covers only some of them, stop after those.

**3. Create the tag, check it, and push it.** Once approved, create the tag on that exact commit, check it, push it, and confirm what GitHub now has:

```bash
git tag -a v0.1.0 <release-commit-sha> -m "v0.1.0"
git cat-file -p refs/tags/v0.1.0
git rev-parse "refs/tags/v0.1.0^{commit}"
git push --no-follow-tags origin refs/tags/v0.1.0
git ls-remote --tags origin refs/tags/v0.1.0 "refs/tags/v0.1.0^{}"
```

`git cat-file` shows the tagger identity to check before pushing. Record the tag's own SHA (`git rev-parse refs/tags/v0.1.0`) and the commit it points to; GitHub's listing must show both, with the commit matching the release commit.

**If something goes wrong:**

- Never silently retry a step that may already have succeeded on GitHub.
- Never move, overwrite, or reuse a published tag; make a new release instead. The only exception is the last resort in [What's never done](approval.md#whats-never-done).
- If a step fails, report what has already happened.

## Publishing the packages

Pushing a tag that matches `v*` starts the release workflow, [`.github/workflows/release.yml`](../../.github/workflows/release.yml). It checks that the tagged commit is on `main` and that the tag, the changelog and every package's version agree, in the manifest and in the lockfile that records it too, runs every check of `ci.yml` once more, builds each package, installs it in an empty folder to try it, checks the finished files, and then publishes exactly those files, on PyPI first and on npm once that worked. It's a separate file from `ci.yml`, because it's started by a tag rather than by a change.

**No stored passwords.** The workflow uses **trusted publishing**, so no token or password is stored in the repository or its settings:

- Each registry (the site that hands out the packages) is told, once, that this repository's `release.yml`, running in a GitHub environment named `release`, may publish the package.
- When the workflow runs, GitHub gives it a short-lived identity that the registry checks and accepts for that one publish, so nothing long-lived exists to leak.
- The `release` environment accepts only tags matching `v*` and waits for the maintainer's approval twice, first for PyPI and then for npm, and only the two publishing jobs have the `id-token: write` permission they need.
- Each published package carries its provenance, a signed record of where it was built.

**Setting it up, once.** The maintainer does these, since each needs their own account, with two-factor sign-in turned on:

1. **On GitHub**, under Settings → Environments, create `release`. Add the maintainer as a required reviewer, leave "Prevent self-review" off, turn off "Allow administrators to bypass configured protection rules", and under deployment branches and tags add one rule, of the type **tag**, for `v*`. A rule of the type branch looks almost the same, but would refuse every tag. GitHub creates a missing environment by itself, without any protection, so check before the first tag. The first command must list the maintainer as a required reviewer and say `"can_admins_bypass": false`, and the second must show `v*` with the type `tag`, and nothing else:

   ```bash
   gh api repos/JJoeFowler/genui-svg-render/environments/release
   gh api repos/JJoeFowler/genui-svg-render/environments/release/deployment-branch-policies
   ```

2. **On PyPI**, under the account's Publishing page, add a pending publisher for GitHub: project `genui-svg-render`, owner `JJoeFowler`, repository `genui-svg-render`, workflow `release.yml`, environment `release`. The first release creates the project. A pending publisher [doesn't reserve the name](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/).
3. **On npm**, a [trusted publisher](https://docs.npmjs.com/trusted-publishers) is added in a package's own settings, so the package has to exist first. The maintainer publishes a small placeholder, version `0.0.0`, by hand once. **Never do this in `typescript/`**: its `package.json` has the real version already, so the real package would be published without any check, and that version number would be used up for good. Make a new, empty folder outside the repository instead, with only this `package.json` in it:

   ```json
   {
     "name": "genui-svg-render",
     "version": "0.0.0",
     "description": "Placeholder. The first real version follows soon.",
     "license": "MIT",
     "repository": {
       "type": "git",
       "url": "git+https://github.com/JJoeFowler/genui-svg-render.git"
     }
   }
   ```

   Run these in that folder, one at a time. They name npm's public registry, because npm could be set up for another one on this computer, such as a company's. The second must show the maintainer's own npm account. The third publishes nothing. Go on only if it names `genui-svg-render@0.0.0`, lists `package.json` as the only file, and says it would publish to `https://registry.npmjs.org/`:

   ```bash
   npm login --registry https://registry.npmjs.org/
   npm whoami --registry https://registry.npmjs.org/
   npm publish --dry-run --access public --registry https://registry.npmjs.org/
   npm publish --access public --registry https://registry.npmjs.org/
   ```

   Check on [npmjs.com](https://www.npmjs.com/package/genui-svg-render) that the package is there and belongs to that account.

   Then, in the package's settings on npm, add a GitHub Actions publisher with the same owner, repository, workflow and environment, and allow `npm publish`. npm drops a new publisher that hasn't published within two days, so do this just before the release. If it was dropped, delete it and add it again. In the same settings, under publishing access, choose at once to require two-factor authentication and disallow tokens. The trusted publisher still works then, but a forgotten token can't publish past the approval. After the first release, mark the placeholder as outdated:

   ```bash
   npm deprecate genui-svg-render@0.0.0 "Placeholder. Use 1.0.0 or newer." --registry https://registry.npmjs.org/
   ```

**Afterward**, check that every registry shows the new version, built from the tagged commit.

**If a publishing job failed**, use "Re-run failed jobs" within 30 days, never "Re-run all jobs". It uploads the same files again and leaves the job that worked alone. That's also safe if PyPI already has one of its two files, because PyPI accepts an identical file a second time. But do it within 14 days: after that, PyPI [takes no new file for the release](https://blog.pypi.org/posts/2026-07-22-releases-now-reject-new-files-after-14-days/), so the missing one can't be added any more, and the next version has to replace it.

npm doesn't accept a version twice. If the version is on npm although its job failed, compare its `dist.integrity` with the file the workflow built. If they're equal, only the answer got lost, so don't run the job again. If they differ, stop and find out why.

Never move or reuse the tag; if a fix is needed, make a new patch release.

## Publishing the GitHub release

If it's approved, publish the GitHub release last, from the existing, verified tag, with the approved notes, normally the version's changelog section. Check first that no GitHub release already exists for this version:

```bash
gh release create v0.1.0 --repo JJoeFowler/genui-svg-render --verify-tag --title "v0.1.0" --notes-file .local/approved-release-notes.md
gh release view v0.1.0 --repo JJoeFowler/genui-svg-render --json tagName,name,body,isDraft,isPrerelease,url
```

The release notes are Markdown, not a commit message, so they aren't wrapped at 80 columns.
