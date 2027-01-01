# Changelog

## [0.2.0 · CrossBridge](https://github.com/jasonnbe/PyHandoff/releases/tag/v0.2.0)

- Select Windows, Linux, macOS or all targets with --target.
- Follow basic platform guards and optional imports. Mark uncertain findings and include affected systems in terminal and JSON reports.
- Add PH404 for implicit text encoding, PH406 for incompatible Windows filenames and PH507 for absolute executable paths.
- Share command parsing between platform and external program checks. Preserve per-reference platforms for PH501.

## [0.1.0 · Foundation](https://github.com/jasonnbe/PyHandoff/releases/tag/v0.1.0)

- First public release with 15 rules covering paths, resources, packages, environment variables, Git, platform compatibility and external programs.
- English and Simplified Chinese terminal output, JSON export, basic static path resolution and automated tests.
