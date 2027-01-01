# PyHandoff

[简体中文](README.zh-CN.md) · Python 3.10+ · CrossBridge 0.2.0

PyHandoff scans a Python project before you share it. It points to files, imports, environment settings and programs that someone else may need. It parses Python source without importing or running the project. Git checks use the local Git executable when available.

## Get started

From the source directory, install in a virtual environment and scan a project.

```shell
python -m pip install .
pyhandoff check .
pyhandoff check ./my_project --verbose
python -m pyhandoff check ./my_project --lang zh
```

Run `pyhandoff` without arguments for an interactive path prompt. Use `--version` or `--help` for CLI information.

For example, if `sprite = "assets/player.png"` is followed by `pygame.image.load(sprite)` and the file is missing, PH004 identifies the load site. Verbose mode shows where the path was defined. Check the file name and include the asset in the handoff.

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
| 1 | No Python files found. |
| 2 | Invalid arguments, path, output error or source analysis error. |
| 130 | Cancelled. |

A source analysis error still produces a report for the other files. Input and output failures may produce only a diagnostic on stderr.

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

Static analysis follows simple same-file assignments, aliases, string concatenation, f-strings, os.path.join and pathlib expressions based on __file__. Dynamic values may be skipped. Complex platform guards can still trigger warnings. PH501 reports references, including availability probes such as shutil.which. It does not verify installation. Git checks are skipped outside a working tree or without Git. A clean report cannot guarantee that the project will run on another machine.

## Development

```shell
python -m pip install -e .
python -m unittest discover -s tests -v
python -m pip install build twine
python -m build
python -m twine check --strict dist/*
```
