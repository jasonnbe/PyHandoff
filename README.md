# PyHandoff

**Find out what could break on someone else’s machine before you share your Python project.**

[简体中文](README.zh-CN.md) · Python 3.10+ · [Download v0.3.1](https://github.com/jasonnbe/PyHandoff/releases/tag/v0.3.1)

Your app runs on Windows. Will it run on a Linux server? From your project directory, check the target system without running your code.

```shell
pyhandoff check . --target linux
```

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
python -m pip install https://github.com/jasonnbe/PyHandoff/releases/download/v0.3.1/pyhandoff-0.3.1-py3-none-any.whl
pyhandoff check . --verbose
```

For a local checkout, run `python -m pip install .` from the PyHandoff source directory. Run `pyhandoff` without arguments for an interactive path prompt. Git checks use the local Git executable when available.

## DeepScan · 0.3.1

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
```

Choose one of `-q` (summary), `-v` (details), or `--json` (JSON on stdout). Add `--output PATH` to write a new UTF-8 JSON file. Existing files are preserved. Terminal language defaults to English and can be set with `--lang en` or `--lang zh`.

JSON schema 1 includes the version, project name, files, dependencies, resources, checks, issues, counts, diagnostics and summary. Rule IDs and statuses are language independent. Review paths, variable names and diagnostics before sharing reports.

| Exit | Meaning |
| --- | --- |
| 0 | Scan completed. Review warnings and skipped checks in the summary. |
| 1 | No Python files found, or warnings with `--strict`. |
| 2 | Invalid arguments, path, output error or source analysis error. |
| 130 | Cancelled. |

A source analysis error still produces a report for the other files. Input and output failures may produce only a diagnostic on stderr.

### Check status in 0.3.1

PH101/103 and PH201/202 now have separate entries. PARSE reports source errors. JSON separates `severity` (WARN, ERROR or null) from `coverage` (COMPLETE, PARTIAL, SKIP or N/A). The display `status` prioritizes severity. Warning counts and partial rule counts can overlap.

Use `-v` for inspection counts. JSON provides `inspected`, `unit`, `analyzed_files`, `unresolved` and `reasons`. SKIP means a prerequisite was unavailable. N/A means no applicable inputs were found. Opaque runtime code is a separate diagnostic. Unreadable source files may still affect multiple rules.

Undeclared imports found only in examples, tools, tests, docs or benchmarks appear in `auxiliary_dependencies` and do not trigger strict mode on their own. PH101 and PH103 still cover shared imports used by core code. Classification uses paths relative to the scan root. Review `dependency_usage` for unconventional layouts.

### Progress and directory browsing

Parsing and analysis update a single progress line. PyCharm Run uses carriage returns. Quiet mode and JSON output omit progress.

Run `python -m pyhandoff check . --browse` in a mouse-capable terminal such as Windows Terminal or PyCharm **Terminal**. Above 30 files the tree opens branches with warnings or errors. Large projects enter the browser automatically after an interactive path prompt. Ordinary `check` never waits for input.

Smart Tree counts each finding once per affected folder, including its ancestors. Project-level issues count at the root. Folders and files are grouped separately, then sorted by error count followed by warning count, highest first. The interactive view expands affected branches and selects the folder with the most findings. Use Up and Down to navigate. Left collapses or moves to the parent. Right expands or moves to the first child.

The interactive view keeps the file tree and selected file details beside the project report. Click Checks, Issues, Data or Notes to browse the full results. Scroll each pane independently and press `F` to toggle a full-width report.

Click ▼ to collapse or ▶ to expand, scroll with the wheel and select a file for issue details. Use arrows and Enter, `a` to expand all, `c` to collapse all, `r` to focus issues and `Q` to toggle between the original report and the browser, and `Ctrl+Q` to exit. Textual updates the same screen without rescanning. IDE output panes may lack mouse support even with forced colors. For static output use `--tree issues` or `--tree all`. Verbose mode defaults to the full tree.

Press `/` or `Ctrl+F`, enter a filename, part of a relative path or a rule ID such as `PH404` or `404`, then press Enter. Use `F3` and `Shift+F3` to cycle matches and Esc to clear. Project issues point to the root. Use `--reference previous.txt` to include a saved UTF-8 report on the Reference tab under `Q`. Only the current scan is indexed. The index lasts for this session.

## Checks

| Rules | What to review |
| --- | --- |
| PH001 / PH003 / PH004 | Absolute paths, working-directory assumptions, missing local assets |
| PH101 / PH103 | Imports not declared in requirements.txt or project.dependencies, missing dependency files |
| PH201 / PH202 | Undocumented environment variables, missing .env.example, .env.sample or .env.template |
| PH301 / PH302 | Untracked or ignored resources in Git |
| PH401 / PH402 | Windows-only or Unix-only imports |
| PH403 / PH405 / PH407 | Platform-specific commands, executables and system calls |
| PH404 / PH406 / PH507 | Implicit text encoding, Windows-incompatible filenames, absolute program paths |
| PH501 | External programs such as ffmpeg or git, grouped by program name |

Static analysis follows simple assignments and imported constants, aliases, string concatenation, f-strings, os.path.join and pathlib expressions based on __file__.

Use `-v` to review dynamic calls. JSON separates confirmed `resources` from `dynamic` records with source locations and candidates. Branches, literal loops, comprehensions, collection lookups, environment defaults and simple reader wrappers can yield candidate paths. A missing candidate alone does not trigger PH004. Dynamic imports and commands can include candidate module or program names. Expansion is limited to 16 distinct alternatives per expression and eight nested helper calls. Runtime inputs, arbitrary object state and generated code can remain unknown. PyHandoff never executes scanned code or reads environment values to infer paths. Complex platform guards can still trigger warnings. PH501 reports references, including availability probes such as shutil.which. It does not verify installation. Git checks are skipped outside a working tree or without Git. A clean report cannot guarantee that the project will run on another machine.

## Development

```shell
python -m pip install -e .
python -m unittest discover -s tests -v
python -m pip install build twine
python -m build
python -m twine check --strict dist/*
```
