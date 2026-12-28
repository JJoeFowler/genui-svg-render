# Changelog

All notable changes to genui-svg-render are recorded here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the version numbers follow the rules in [the commit guide](COMMIT_MESSAGE_GUIDE.md#choosing-the-version-number).

An entry is written for someone deciding whether to upgrade. When a release changes what the project outputs, its entry says what now comes out differently, and how.

## [Unreleased]

### Added

- The repository's starting files, generated from the maintainer's repository template.
- A TypeScript package, in `typescript/`. Not published yet.
- Shared cases, in `cases/`: the behavior every implementation of the library must have, as plain data.
- The expression evaluator for generative-UI drawings.
- The SVG renderer for generative-UI drawings.
- A `code` on every refusal, so a program can tell why a drawing was refused without reading the message.
