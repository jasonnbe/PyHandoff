# PyHandoff

**Find out what could break on someone else’s machine before you share your Python project.**

[简体中文](README.zh-CN.md) · Python 3.10+ · [Download v0.6.0](https://github.com/jasonnbe/PyHandoff/releases/tag/v0.6.0)

Your app runs on Windows. Will it run on a Linux server? From your project directory, check the target system without running your code.

```shell
pyhandoff check . --target linux --manifest HANDOFF.md
```

**v0.6.0 · Verify** — [Check a handoff](VERIFY.md) against the recipient’s Python environment, installed packages and files.

~~~shell
python -m pyhandoff check . --delivery --hash-resources --manifest handoff.json
python -m pyhandoff verify handoff.json --venv .venv
~~~

### Example report

```text
app.py
├── L1     PH401   winreg [linux]
├── L4     PH004   assets/logo.png
└── L5     PH501   ffmpeg [linux]
```

This app imports a Windows-only module on line 1, references a missing image on line 4 and calls FFmpeg on line 5. Guard the import, include the image and confirm that the server has FFmpeg.

## Get started

Install the release in a virtual environment, then scan your project.

```shell
python -m pip install https://github.com/jasonnbe/PyHandoff/releases/download/v0.6.0/pyhandoff-0.6.0-py3-none-any.whl
pyhandoff check . --verbose
```

For a local checkout, run `python -m pip install .` from the PyHandoff source directory. Run `pyhandoff` without arguments for an interactive path prompt. Git checks use the local Git executable when available.

## 0.5.1 · Runtime Checks

Thanks to [@XOX-zip](https://github.com/XOX-zip) for [PR #1](https://github.com/jasonnbe/PyHandoff/pull/1), introducing seven rules, the rules catalog, SARIF export and health scoring.

- Run pyhandoff rules to browse advice or pyhandoff check . --sarif handoff.sarif to export SARIF 2.1.0.
- PH505 flags explicit hardware use. A CUDA availability probe alone does not trigger a warning. Check whether flagged code has a CPU fallback.
- Scores start at 100. Deduct 25 per error, 5 per warning, 2 per partial check and 3 per skipped check. Runtime code execution costs another 5 points once. The minimum is 0. Use scores for triage only.
- PH204 shows the variable name for suspected secrets. Review paths, hostnames and other diagnostic details before publishing reports.

## Project delivery · 0.5.0

Include HANDOFF.md with the project so recipients can prepare their environment.

~~~shell
python -m pyhandoff check . --manifest HANDOFF.md
python -m pyhandoff check . --manifest handoff.json --incremental
~~~

The recipient checklist groups Python evidence, candidate launch commands, dependency declarations and constraints, variable names, tools, resources and unresolved inputs by project. Use Markdown for readers or the JSON projects array for automation. Use --output separately for the detailed scan report. Each output requires a new filename.

- Review entry points and arguments. Console commands come from pyproject.toml project.scripts. Other candidates come from __main__.py, main guards and conventional names. Pytest testpaths inform file roles. Declarations can include extras and development groups.
- The checklist compares selected inputs with HEAD or a local --virtual-clone REV. It lists absent inputs, index differences and worktree changes separately. An unreadable commit leaves delivery unverified. Unreferenced assets, directory contents, LFS objects and remote push status are outside this check.
- Use --verify-external only on trusted projects to check host metadata for absolute and external paths. Explicit UNC paths are skipped. A local file can still be absent on the receiving machine.
- Environment values are omitted. Review internal paths and names before sharing. Static scans do not run target code, install dependencies or test launch commands.

## Global · 0.4.0

Scan versioned folders as separate projects, estimate Python compatibility and check which source files and resources are missing from a local Git commit.

Check one script, a notebook or an entire project. Use `--browse` to explore findings by file or rule ID in a terminal.

```shell
python -m pyhandoff check . --browse
python -m pyhandoff check train.py --verbose
python -m pyhandoff check analysis.ipynb --json
python -m pyhandoff check . --stubs --exclude "generated/*" --exclude "vendor"
python -m pyhandoff check . --no-notebooks --target linux
```

- Directory scans include .py, .pyw and .ipynb. Add --stubs for .pyi. Put one name or glob per line in .pyhandoffignore. Use forward slashes for project-relative paths. Lines beginning with # are comments. Negation and nested ignore files are not supported.
- Python notebook cells are read in document order. JSON records cell and cell_line for located findings. Magic lines, cell magics, shell escapes and outputs are skipped. Variables created by executing those commands remain unknown.
- Track simple constants across imports, including relative imports and src layouts. Trace literal dictionary and sequence lookups, basic string formatting and short helpers with local assignments, default arguments and a final return. Follow package re-exports and nested helper calls across files. Single-file scans use the parent directory as the project root and do not follow sibling modules.
- Recognize local reads in common data, ML, image, audio, document and archive APIs. See [reader definitions](pyhandoff/core/readers.py). Only statically known inputs are checked.
- Parse local requirements includes, PEP 621 extras, dependency groups, Poetry, PDM, uv, Pipfile, setup.cfg and literal setup.py lists. These declarations are combined, including development dependencies. The scanner does not install packages, evaluate environment markers or verify versions.
- The running interpreter determines which Python syntax can be parsed. Use an interpreter at least as new as the project requires. Dynamic imports need a statically known name. Optional imports protected by ImportError and type-only branches are excluded from runtime dependency checks.

### Colors in PyCharm

Set `PYTHONUNBUFFERED=1;PYHANDOFF_FORCE_COLOR=1` in the run configuration and restart the process to force ANSI truecolor. Omit the flag or set it to `0` for Rich auto-detection. Explicit forcing overrides `NO_COLOR`. JSON output stays plain.

## Target systems

Know what breaks before switching platforms.

```shell
python -m pyhandoff check . --target windows
python -m pyhandoff check . --target linux --lang zh
python -m pyhandoff check . --target macos --json
python -m pyhandoff check . --target all
```

The default is `all`. An import of winreg guarded by `if sys.platform == "win32":` avoids PH401. An unconditional import flags Linux and macOS. Other supported guards include os.name, platform.system(), common aliases and simple ImportError fallbacks.

JSON includes the selected target. For portability checks, platforms lists systems at risk. For program dependencies it lists systems where a call may run. Review low-confidence findings manually. A command may be available on other systems. Files and Git are still checked on the scanning machine.

## Reports

Use `pyhandoff check . --strict` to fail on warnings in CI. Analysis errors still exit with code 2. Skips alone do not fail the scan. After a simple os.chdir call, relative reads use the new directory. Unknown or external directories produce UNVERIFIED resources with a reason and chdir_line in JSON. Working-directory changes inside called functions are not propagated to callers. Use -v for individual PH404 locations.

```shell
pyhandoff check . -q
pyhandoff check . --json
pyhandoff check . --output handoff.json
pyhandoff check . --sarif handoff.sarif
pyhandoff rules --json
```

Choose one of `-q` (summary), `-v` (details), or `--json` (JSON on stdout). Add `--output PATH` to write a new UTF-8 JSON file or `--sarif PATH` to write a new SARIF 2.1.0 report for code scanning. Existing files are preserved. `pyhandoff rules` lists available rules and advice without scanning. JSON summaries include a `score` and `grade` for quick triage. Terminal language defaults to English and can be set with `--lang en` or `--lang zh`.

JSON schema 1 includes the version, project name, files, dependencies, resources, checks, issues, counts, diagnostics and summary. Rule IDs and statuses are language independent. Review paths, variable names and diagnostics before sharing reports.

| Exit | Meaning |
| --- | --- |
| 0 | Scan completed. Review warnings and skipped checks in the summary. |
| 1 | No Python files found, or warnings with `--strict`. |
| 2 | Invalid arguments, path, output error or source analysis error. |
| 130 | Cancelled. |

A source analysis error still produces a report for the other files. Input and output failures may produce only a diagnostic on stderr.

### 0.4.0 · Project root detection

When scanning a container of projects, PyHandoff looks for dependency declarations such as `pyproject.toml`, `requirements.txt`, `Pipfile`, `setup.cfg` and `setup.py`. A declaration at the selected root takes precedence, with separate groups for independently packaged subprojects. The scanner also recognizes common layouts such as `src/package/__init__.py` and packages beside entry scripts. Ambiguous directories retain the original base. Single-file scans are unchanged.

For a project under `workspace/1/sol`, scanning `workspace` checks imports, resources and declarations relative to `1/sol`. Sibling versions are inspected separately. Loose sources at the top level are retained. Both container and project exclusions apply. Use `--no-auto-root` to pin the selected directory.

Single-project JSON adds `project_root` relative to the selection and `root_marker` describing the evidence. Multi-project output has `workspace`, a `projects` array of individual reports and an aggregate `summary`. File paths are relative to each project. Use `--no-auto-root` if a script requires a single report.

### Optional AI review

Scanning and checklist export work independently. PST1-Sol supplies its own runtime and weights. See [AI setup and troubleshooting](AI.md#english).

### Python compatibility range

The overview and browser show estimated Python bounds and syntax evidence. Run `python -m pyhandoff check . -v` to see individual local requirements. The declaration retains exclusions such as `!=3.11.*`. An open upper bound does not guarantee compatibility with future releases.

PyHandoff checks pyproject.toml (including common Poetry forms), setup.cfg and literal setup.py declarations in that order. A Pipfile target is shown separately. The project estimate uses core syntax and declarations, falling back to all selected files when no core files exist. Auxiliary syntax and local .venv Requires-Python metadata for direct imports are separate evidence.

JSON `python_version.minimum` and `upper_bound` combine source syntax and declared constraints. The optional `environment` object also accounts for local distributions. Check `conflict` for incompatible requirements. Estimates concern ordinary stable releases and do not verify every API, transitive dependency or runtime behavior.

### 0.4.0 · Check a delivery offline

```shell
python -m pyhandoff check . --virtual-clone HEAD
python -m pyhandoff check . --impact Assets/player.png
python -m pyhandoff check . --incremental --json
python -m pyhandoff --explain PH311
python -m pyhandoff check . --ignore-rule PH404
```

By default Git checks use the index. Supply a local revision to compare the selected working-tree sources and referenced local resources against committed filenames. A staged file may still be absent. No network access or checkout is needed. This does not compare contents or simulate archive exclusions, LFS, submodules or installation. An invalid revision returns 2.

| Rule | Scope |
| --- | --- |
| PH008 | Relative reads escaping the project, including symlinks. PH001 handles absolute paths |
| PH009 | File or directory case differs from disk |
| PH109 | Top-level module or package shares a name with the scanner's standard library |
| PH205 | Tracked .env files excluding common templates, by filename only |
| PH311 | Scanned sources absent from the index or selected commit |
| PH312 | Referenced local resources absent from the selected commit, grouped by file |

Impact paths are relative to each detected root. A question mark indicates a candidate. Arbitrary runtime references may be missed. Repeat `--ignore-rule` to omit findings except parse errors. [JSON v1](report.schema.json) adds inferred `project_type`, `file_roles`, `delivery` and optional `impact` and `incremental` fields. Rule coverage percentages are null where a reliable denominator is unavailable.

The opt-in incremental prototype hashes sources, reuses eligible static results and refreshes resource reads, dependency declarations and Git state. Changes to indexed exports invalidate their consumers transitively. File set or target changes can invalidate the entire cache. JSON cache entries may contain paths and diagnostics under the user's PyHandoff cache directory (%LOCALAPPDATA% on Windows). Omit the flag to bypass the cache.

### Check status in 0.4.0

PH101/103 and PH201/202 now have separate entries. PARSE reports source errors. JSON separates `severity` (WARN, ERROR or null) from `coverage` (COMPLETE, PARTIAL, SKIP or N/A). The display `status` prioritizes severity. Warning counts and partial rule counts can overlap.

Use `-v` for inspection counts. JSON provides `inspected`, `unit`, `analyzed_files`, `unresolved` and `reasons`. SKIP means a prerequisite was unavailable. N/A means no applicable inputs were found. Opaque runtime code is a separate diagnostic. Unreadable source files may still affect multiple rules.

Undeclared imports found only in examples, tools, tests, docs or benchmarks appear in `auxiliary_dependencies` and do not trigger strict mode on their own. PH101 and PH103 still cover shared imports used by core code. Classification uses paths relative to the scan root. Review `dependency_usage` for unconventional layouts.

### Progress and directory browsing

Parsing and analysis update a single progress line. PyCharm Run uses carriage returns. Quiet mode and JSON output omit progress.

Run `python -m pyhandoff check . --browse` in a mouse-capable terminal such as Windows Terminal or PyCharm **Terminal**. Projects of any size enter the browser after an interactive path prompt. Ordinary `check` never waits for input.

In PyCharm **Run** without terminal emulation, run `main.py` and enter a path. At `PyHandoff >`, type a filename or rule ID like `PH404` and press Enter to search. Enter a row number to open a directory or inspect a file. Use `..` to return, `ls` to list files, `n` and `p` to page, `checks`, `issues`, `data` or `notes` to inspect the report, and `q` to leave the current project.

Smart Tree counts each finding once per affected folder, including its ancestors. Project-level issues count at the root. Folders and files are grouped separately, then sorted by error count followed by warning count, highest first. The interactive view expands affected branches and selects the folder with the most findings. Use Up and Down to navigate. Left collapses or moves to the parent. Right expands or moves to the first child.

The interactive view keeps the file tree and selected file details beside the project report. Click Checks, Issues, Data or Notes to browse the full results. Scroll each pane independently and press `F` to toggle a full-width report.

Click ▼ to collapse or ▶ to expand, scroll with the wheel and select a file for issue details. Use arrows and Enter, `a` to expand all, `c` to collapse all, `r` to focus issues and `Q` to toggle between the original report and the browser, and `Ctrl+Q` to exit. Textual updates the same screen without rescanning. IDE output panes may lack mouse support even with forced colors. For static output use `--tree issues` or `--tree all`. Verbose mode defaults to the full tree.

Press `/` or `Ctrl+F`, enter a filename, part of a relative path or a rule ID such as `PH404` or `404`, then press Enter. Use `F3` and `Shift+F3` to cycle matches and Esc to clear. Project issues point to the root. Use `--reference previous.txt` to include a saved UTF-8 report on the Reference tab under `Q`. Only the current scan is indexed. The index lasts for this session.

## Checks

| Rules | What to review |
| --- | --- |
| PH001 / PH003 / PH004 | Absolute paths, working-directory assumptions, missing local assets |
| PH005 | Dependencies on the user home directory via Path.home, expanduser or ~ paths |
| PH006 | Missing input directories or regular files used as directories |
| PH101 / PH103 | Imports not declared in requirements.txt or project.dependencies, missing dependency files |
| PH201 / PH202 / PH204 | Undocumented environment variables, missing templates, possible secrets in templates |
| PH301 / PH302 | Untracked or ignored resources in Git |
| PH401 / PH402 | Windows-only or Unix-only imports |
| PH403 / PH405 / PH407 | Platform-specific commands, executables and system calls |
| PH404 / PH406 / PH507 | Implicit text encoding, Windows-incompatible filenames, absolute program paths |
| PH501 | External programs such as ffmpeg or git, grouped by program name |
| PH502 / PH503 | Hardcoded network endpoints, database or local service dependencies |
| PH504 / PH505 / PH506 | System fonts, GPU or hardware access, locale and timezone assumptions |

Static analysis follows simple assignments and imported constants, aliases, string concatenation, f-strings, os.path.join and pathlib expressions based on __file__.

PH006 checks directories used by `os.listdir`, `os.scandir`, `Path.iterdir`, `shutil.copytree` and selected TensorFlow and Keras loaders. It does not verify directory contents. JSON `resources` retains missing inputs guarded by an existence check or simple fallback (`OPTIONAL`) and reads immediately following creation (`GENERATED`). Use `--impact` to find these references.

Project scans list environment variables from examples, tests and tools in `auxiliary_environment`. Scanning a single file checks its environment requirements directly. Additional template names include `.env.dist`, `.env.defaults`, `example.env` and `sample.env`.

Use `-v` to review dynamic calls. JSON separates confirmed `resources` from `dynamic` records with source locations and candidates. Branches, literal loops, comprehensions, collection lookups, environment defaults and simple reader wrappers can yield candidate paths. A missing candidate alone does not trigger PH004. Dynamic imports and commands can include candidate module or program names. Expansion is limited to 16 distinct alternatives per expression and eight nested helper calls. Runtime inputs, arbitrary object state and generated code can remain unknown. PyHandoff never executes scanned code or reads environment values to infer paths. Complex platform guards can still trigger warnings. PH501 reports references, including availability probes such as shutil.which. It does not verify installation. Git checks are skipped outside a working tree or without Git. A clean report cannot guarantee that the project will run on another machine.

## Development

```shell
python -m pip install -e .
python -m unittest discover -s tests -v
python -m pip install build twine
python -m build
python -m twine check --strict dist/*
```
