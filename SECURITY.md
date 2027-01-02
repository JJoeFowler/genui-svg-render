# Security Policy

If you've found a security problem in genui-svg-render, please report it privately through GitHub, not in a public issue. This page explains how to report one, which versions get fixes, and what to expect. Its last section describes what this project promises, so you can tell whether what you've found is a vulnerability or an ordinary bug.

## Reporting a vulnerability

Report it through GitHub's private vulnerability reporting: on this repository's **Security** tab, choose **Report a vulnerability**. The report is private, seen only by you and the people who manage this repository's security, and no email is needed. Please don't open a public issue, discussion, or pull request about it.

Include, if you can:

- an input or a set of steps that shows the problem, as small as possible, with anything personal removed;
- which version you used, and your language version and operating system;
- what happened, and what you expected to happen.

## Supported versions

Security fixes are made in the newest release only. While the version is `0.x`, a fix is published as a new release, and older versions aren't patched. If your project keeps a copy of this one ("vendoring"), update your copy to the fixed release.

| Version | Supported |
|---------|-----------|
| Newest release | Yes |
| Anything older | No |

No version has been published yet.

## What happens next

This project has a single maintainer, so there are no guaranteed response times, but security reports come first. You can expect an acknowledgement on the report, a fix in a new release once the problem is confirmed, and a published GitHub security advisory once the fixed release is out, crediting you unless you'd rather not be named. Please keep the problem private until the advisory is published.

## What this project promises

The untrusted input is the drawing: the template passed to `genuiSvgToSvg`, `expandTemplate`, `toValidSvg`, or `evalExpr`, or the whole answer passed to `drawingsInAnswer`, and the same functions in Python. Assume that anyone may have written it. The other arguments, such as the scope, the budget, and the options, come from the calling program and are trusted.

Whatever the drawing holds, converting it:

- **runs none of it as code of the program around it.** It never reaches `eval`, `Function`, Python's `eval` or `exec`, or any object of the program beyond the names it was given.
- **changes nothing outside the result.** The language's built-in objects and the values the caller passed in stay as they were.
- **reaches nothing outside.** It reads no files and no environment, and makes no network calls.
- **ends.** A drawing is drawn, or refused with an `ExprError`, even when it was made to be slow. The library counts the steps it takes and the size of what it makes, and refuses it past a limit on each. The calling program can set the one on steps. Neither is a limit on seconds or bytes, which the library doesn't measure.

So there are three kinds of limits, and only the last one is a guarantee for your program:

- **Counted allowances.** The steps, the size, and the lengths under [Limits](docs/drawings.md#limits) are counted exactly. The same drawing with the same values is refused at the same point on every computer and in both packages, with [a few exceptions](docs/drawings.md#limits), such as a drawing that uses random numbers.
- **Measured times and memory.** The numbers below say what those allowances took on one computer, for the slowest and largest inputs we know. Another computer, or another input that nobody has found yet, can take more.
- **Hard limits.** Only the calling program can set them: a worker or a process of its own that is stopped after a time limit, with a limit on its memory.

The usual allowance is high on purpose, so that elaborate drawings are drawn. These are the most that the slowest and largest inputs we know took on a desktop computer. With the usual limit, a drawing took about 10 seconds in TypeScript and almost 2 minutes in Python, and a whole answer about 20 seconds and 4 and a half minutes. A drawing took up to about 0.5 GB of memory in TypeScript and 0.9 GB in Python, and a whole answer up to about 1.3 GB in either, whatever the limit on steps. In Python an answer took 2 GB when it also held a single expression of nearly 2,000,000 characters. For drawings from strangers, set `maxSteps` in TypeScript or `max_steps` in Python lower: with 8,000,000 a drawing took about 1 second in TypeScript and 25 in Python, and a whole answer about 3 seconds and a little over a minute. That makes them quicker and is still no limit on time. For one, run the conversion in a worker or a process of its own and stop it after a while. [How long a drawing may take](docs/drawings.md#how-long-a-drawing-may-take) has the numbers.

**The result is not sanitized, on purpose.** The library gives what ChatGPT wrote, so this isn't a promise the project makes: a script, an event handler, or a link to another host in the drawing is still in the SVG. The packages' READMEs say how to show it safely.

### What counts as a vulnerability

Anything that breaks one of the promises above, such as a drawing that:

- runs code while it is converted, or gets hold of a function or object it wasn't given;
- changes a built-in object, so that it affects the next drawing or the program;
- keeps either package busy for much longer than these times, or fills the memory of an ordinary computer.

These are known and documented, and aren't vulnerabilities:

- active content or outside links in the SVG that were in the drawing;
- an SVG that is small and still very slow to draw, such as one with nested `<use>` copies;
- a drawing of nearly 2,000,000 characters that takes several seconds, or almost 1 GB of memory in Python.

Anything else that doesn't work as documented is an ordinary bug: please report it in a public issue with the bug report form.
