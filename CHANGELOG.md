# Changelog

## [0.3.1 · DeepScan](https://github.com/jasonnbe/PyHandoff/releases/tag/v0.3.1)

- Track rule coverage and severity separately. Split PH101/103 and PH201/202 and add a PARSE row. Consumers of checks should handle PARTIAL and N/A.
- Report dependencies used only in examples, tests, tools, docs and benchmarks separately from core PH101 and PH103 warnings.
- Keep opaque runtime calls in diagnostics without marking every static rule incomplete.

## [0.3.0 · DeepScan](https://github.com/jasonnbe/PyHandoff/releases/tag/v0.3.0)

- Search paths and rule IDs, toggle the original report with Q, and load a saved text report via --reference. Keep the final progress line in PyCharm Run.
- Rank Smart Tree branches by distinct error and warning counts, focus the folder with the most findings and navigate with arrow keys.
- Read the full inspection report alongside the interactive tree, including diagnostics and project-level issues.
- Show per-pass scan progress and focus large project trees on warnings and errors. Browse with mouse and keyboard in a Textual view via --browse without rescanning.
- Support PYHANDOFF_FORCE_COLOR=1 for the PyCharm Run console and other ANSI-compatible output panes.

- Scan individual files, Python notebooks and Windows scripts, with optional stubs and glob exclusions.
- Trace nested helpers, package re-exports, finite branches, loops, comprehensions and environment defaults.
- Report candidate paths, imports, programs and unresolved runtime calls in terminal and JSON output. Keep candidate-only misses out of PH004.
- Track constants across local modules and resolve more string, collection, helper and pathlib expressions.
- Expand file-reader coverage and dependency declaration formats. Report per-module declaration status in JSON.
- Recognize constant dynamic imports and environment variable keys. Filter type-only imports and optional dependencies.

## [0.2.1 · CrossBridge](https://github.com/jasonnbe/PyHandoff/releases/tag/v0.2.1)

- Track simple working-directory changes and explain unverified resources instead of reporting them missing.
- Group repeated PH404 locations in normal output and provide an encoding example.
- Add --strict to return 1 for warnings while preserving exit code 2 for errors.

## [0.2.0 · CrossBridge](https://github.com/jasonnbe/PyHandoff/releases/tag/v0.2.0)

- Select Windows, Linux, macOS or all targets with --target.
- Follow basic platform guards and optional imports. Mark uncertain findings and include affected systems in terminal and JSON reports.
- Add PH404 for implicit text encoding, PH406 for incompatible Windows filenames and PH507 for absolute executable paths.
- Share command parsing between platform and external program checks. Preserve per-reference platforms for PH501.

## [0.1.0 · Foundation](https://github.com/jasonnbe/PyHandoff/releases/tag/v0.1.0)

- First public release with 15 rules covering paths, resources, packages, environment variables, Git, platform compatibility and external programs.
- English and Simplified Chinese terminal output, JSON export, basic static path resolution and automated tests.
