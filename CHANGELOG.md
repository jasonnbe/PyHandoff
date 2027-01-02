# Changelog

## [0.6.0 · Verify](https://github.com/Jasonnbe/PyHandoff/releases/tag/v0.6.0)

- Add offline recipient validation for Python, installed distributions, version markers, Requires-Python metadata, environment keys, programs, platform risks and readable files.
- Add optional delivery checks for Git state, submodules, LFS pointers, empty files, broken links, configuration syntax, dependency sources and incompatible constraints.
- Include runtime requirements, optional groups and source inventories in handoff JSON. Accept explicit assets and optional SHA-256 checksums.
- Separate optional extras from core dependencies and support selected groups, auxiliary inputs, verification JSON and strict exit codes.
- Compare staged changes with HEAD even when a different virtual clone revision is selected.

## [0.5.1 · Runtime Checks](https://github.com/Jasonnbe/PyHandoff/releases/tag/v0.5.1)

Thanks to [@XOX-zip](https://github.com/XOX-zip) for contributing [PR #1](https://github.com/jasonnbe/PyHandoff/pull/1).

- Add PH005 for home directory dependencies, PH204 for possible secret values in environment templates, and PH502 to PH506 for network endpoints, database services, system fonts, GPU access and locale assumptions.
- Add `pyhandoff rules` to list rules and advice without scanning, and `--sarif PATH` to export SARIF 2.1.0 reports.
- Add a health `score` and `grade` to report summaries and terminal and browser overviews.
- Fix Windows path separator handling in pathlib name, stem, suffix, basename and dirname resolution.
- Resolve encoding variables in encoding checks, reject empty encoding values, and harden version bounds, ignore-file reading, progress indicators and manifest labels.
- Keep FileNotFoundError guards scoped to try bodies and matching handlers.
- Limit endpoint details in reports, distinguish hardware probes from explicit device use and encode SARIF file URIs.

## [0.5.0 · Project Delivery](https://github.com/Jasonnbe/PyHandoff/releases/tag/v0.5.0)

- Generate Markdown and JSON handoff checklists with --manifest. Compare selected inputs with a local commit, the index and the worktree. Optionally inspect external path metadata with --verify-external.
- Detect entry points, packaged subprojects and configured pytest directories. Separate project Python estimates from auxiliary syntax and installed dependency evidence.
- Resolve relative import candidates, expanded path arguments and cross-module asset selections. Track transitive consumers for incremental rescans.
- Add PH006 for missing input directories. Keep guarded and newly generated file references searchable without raising missing-resource warnings.
- Expand document, archive, data, media and model readers, text encoding checks and external process detection.
- Separate auxiliary environment requirements and imports from explicitly supplied runtime roots. Recognize additional environment templates and simple defaults.
- Document the optional, separately installed PST1-Sol adapter in [AI.md](AI.md). Model files and weights are distributed independently.

## [0.4.0 · Global](https://github.com/Jasonnbe/PyHandoff/releases/tag/v0.4.0)

- Estimate Python compatibility from declared requirements, selected syntax features and local direct dependency metadata. Report version bounds and conflicts in the overview, browser and JSON.
- Check project boundaries, filename case, standard library collisions, tracked .env files and omitted sources. Batch Git ignore queries.
- Compare local paths with a commit using --virtual-clone, trace resource references with --impact and optionally reuse static findings with --incremental.
- Improve import aliases, function and class scopes, cross-module dictionary constants, string operations and numeric f-strings. Add --explain, --ignore-rule, project type hints and rule coverage percentages.
- Support line-based browsing in PyCharm Run and interactive prompts for small projects.
- Detect nested project roots and isolate sibling versions during directory scans. Use --no-auto-root for a single fixed root.
- Include project-relative root information in terminal and JSON reports. Multi-project JSON contains separate reports under projects.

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
