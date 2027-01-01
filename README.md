# PyHandoff

**Find out what could break on someone else’s machine before you share your Python project.**

[简体中文](README.zh-CN.md) · Python 3.10+ · [Download v0.2.1](https://github.com/jasonnbe/PyHandoff/releases/tag/v0.2.1)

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
python -m pip install https://github.com/jasonnbe/PyHandoff/releases/download/v0.2.1/pyhandoff-0.2.1-py3-none-any.whl
pyhandoff check . --verbose
```

For a local checkout, run `python -m pip install .` from the PyHandoff source directory. Run `pyhandoff` without arguments for an interactive path prompt. Git checks use the local Git executable when available.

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
