<p align="center">
  <img src="./assets/git-graveyard-banner.svg" alt="Git Graveyard: find abandoned branches and dead code in a repository" width="100%">
</p>

<p align="center">
  <strong>Your repository has a past. Git Graveyard reads it.</strong>
</p>

<p align="center">
  <a href="https://github.com/SaadEddine-ware/Git-graveyard"><img alt="Repository" src="https://img.shields.io/badge/repo-Git--graveyard-0d1117?style=for-the-badge&labelColor=161b22"></a>
  <a href="https://www.python.org/downloads/"><img alt="Python 3.9+" src="https://img.shields.io/badge/python-3.9%2B-00ffcc?style=for-the-badge&labelColor=0d1117"></a>
  <a href="https://github.com/SaadEddine-ware/Git-graveyard/blob/main/pyproject.toml"><img alt="Version 1.0.0" src="https://img.shields.io/badge/version-1.0.0-28c840?style=for-the-badge&labelColor=0d1117"></a>
  <a href="https://github.com/SaadEddine-ware/Git-graveyard/blob/main/LICENSE"><img alt="License GPL-3.0-or-later" src="https://img.shields.io/badge/license-GPL--3.0--or--later-ff2e88?style=for-the-badge&labelColor=0d1117"></a>
  <a href="https://git-scm.com/"><img alt="Local git analysis" src="https://img.shields.io/badge/analysis-local-febc2e?style=for-the-badge&labelColor=0d1117"></a>
</p>

<p align="center">
  <a href="#what-it-does">What it does</a> •
  <a href="#why">Why</a> •
  <a href="#install">Install</a> •
  <a href="#usage">Usage</a> •
  <a href="#classification">Classification</a> •
  <a href="#reports">Reports</a> •
  <a href="#python-api">Python API</a> •
  <a href="#development">Development</a> •
  <a href="#license">License</a>
</p>

---

**Git Graveyard** is a local CLI that scans a git repository for abandoned branches, stashes, reverts, deleted files, and dead-code markers, then produces an HTML, JSON, or text report. It runs `git` directly against a local checkout and does not require a hosted service.

<p align="center">
  <img src="./assets/git-graveyard-demo.svg" alt="Terminal demo of a Git Graveyard repository analysis" width="900">
</p>

<details>
<summary><strong>Text transcript</strong></summary>

```text
$ git-graveyard . -o graveyard.html
Scanning branches... Found 9 branches
Scanning stashes, reverts, deleted files, dead code patterns...

SUMMARY
branches: 9  active: 2  stale: 3  abandoned: 2  merged: 2
stashes: 4  reverts: 1  deleted files: 6  dead code markers: 41
Report saved to graveyard.html
```

</details>

## What it does

- **Inventories branches** - reads local and remote-tracking branches, then compares each to `main` or `master`.
- **Classifies branch state** - reports active, stale, abandoned, or merged branches using commit age and ahead/behind counts.
- **Collects archaeology** - lists stashes, revert commits, and files deleted in history.
- **Finds markers** - scans tracked text files for `TODO`, `FIXME`, `HACK`, and `XXX`.
- **Writes reports** - generates a self-contained HTML report, JSON to stdout, or plain text to stdout.
- **Runs in parallel** - analyzes branches with a four-worker thread pool by default; `--no-parallel` disables it.

## Why

- **Cleanup** - find branches that have quietly become maintenance debt.
- **Handoff** - see what unfinished work is still hiding in stashes and dead branches.
- **Audit** - inspect reverts and deleted files without digging through git logs by hand.
- **Local-first** - no upload, no account, no external API.

## Pipeline

```mermaid
%%{init: {"theme": "base", "themeVariables": {"background": "#0d1117", "primaryColor": "#11171d", "primaryTextColor": "#e6edf3", "primaryBorderColor": "#ff2e88", "lineColor": "#8b949e", "secondaryColor": "#1b242c", "tertiaryColor": "#0f171c"}}}%%
flowchart LR
    A["Local repository"] --> B["List branches"]
    B --> C["Per-branch git log and diff"]
    C --> D["Ahead / behind / age"]
    D --> E["Status"]
    A --> F["Stashes, reverts, deleted files"]
    A --> G["TODO / FIXME / HACK / XXX"]
    E --> H["Graveyard"]
    F --> H
    G --> H
    H --> I["HTML / JSON / TXT"]
```

## Install

### Requirements

| Requirement | Details |
|---|---|
| Python | 3.9+ |
| Git | Available on `PATH` |
| Repository | Must contain a `.git` directory |

From PyPI:

```bash
pip install git-graveyard
```

From source:

```bash
git clone https://github.com/SaadEddine-ware/Git-graveyard.git
cd Git-graveyard
python -m venv .venv
source .venv/bin/activate
python -m pip install -e .
git-graveyard --help
```

## Usage

```bash
# Analyze the current repository and write graveyard.html
git-graveyard

# Analyze another repository
git-graveyard /path/to/repo

# Write a custom HTML report
git-graveyard . -o cleanup-report.html

# Print JSON to stdout
git-graveyard . -f json

# Print plain text to stdout
git-graveyard . -f txt

# Disable parallel branch analysis
git-graveyard . --no-parallel

# Use a sandbox for git command paths
git-graveyard . --sandbox /path/to/repo

# Verbose logging
git-graveyard . -v
```

### Options

| Option | Default | Meaning |
|---|---|---|
| `path` | `.` | Repository to analyze |
| `-o`, `--output` | `graveyard.html` | Output path for HTML format |
| `-f`, `--format` | `html` | `html`, `json`, or `txt` |
| `--stale-days` | `30` | Stale threshold passed into config |
| `--abandoned-days` | `90` | Abandoned threshold passed into config |
| `--no-parallel` | off | Analyze branches sequentially |
| `--sandbox` | none | Restrict git command paths |
| `-v`, `--verbose` | off | Debug-level logging |
| `--version` | - | Print version |

## Classification

> **Important:** the CLI accepts `--stale-days` and `--abandoned-days`, but `analyze_branch()` in `src/git_graveyard/analyzer.py` currently uses fixed cutoffs of `> 30` days and `> 90` days. Treat the CLI flags as accepted configuration, not active thresholds.

| Status | Rule in current code |
|---|---|
| `active` | Last commit within 30 days |
| `stale` | Last commit more than 30 days ago |
| `abandoned` | Last commit more than 90 days ago |
| `merged` | `ahead == 0` and `behind > 0` relative to `main` or `master` |

Merged branches are checked first, so a fully merged old branch is reported as `merged`, not `abandoned`.

## Reports

| Format | Command | Behavior |
|---|---|---|
| HTML | `git-graveyard . -o graveyard.html` | Writes the file named by `-o` |
| JSON | `git-graveyard . -f json` | Prints JSON to stdout |
| TXT | `git-graveyard . -f txt` | Prints text to stdout |

To save JSON or text, redirect stdout:

```bash
git-graveyard . -f json > graveyard.json
git-graveyard . -f txt > graveyard.txt
```

## Python API

```python
from git_graveyard import Graveyard

graveyard = Graveyard("/path/to/repo").analyze()
print(graveyard.summary())

for branch in graveyard.dead_branches():
    print(branch["name"], branch["status"], branch["days_stale"])

graveyard.save("graveyard.html", fmt="html")
```

`Graveyard.analyze()` accepts an optional `progress_callback(current, total)` for progress reporting.

## Behavior notes

- The analyzer requires a `.git` directory and raises `ValueError` for non-repositories.
- Git commands are built as argument lists after `shlex.split`, not concatenated shell strings.
- Each git command has a 30-second timeout.
- When `--sandbox` is set, paths outside the sandbox raise `PermissionError`.
- Dead-code scanning reads tracked files as UTF-8 with errors ignored and stores up to 80 characters per matching line.
- Branch analysis compares against `main`, falling back to `master`.

## Troubleshooting

<details>
<summary><strong>"No git repo at ..."</strong></summary>

Point the CLI at the repository root containing `.git`, or initialize the directory with `git init`.

</details>

<details>
<summary><strong>"Permission denied: ..."</strong></summary>

A `--sandbox` path rejected the command. Use a broader sandbox path or remove `--sandbox`.

</details>

<details>
<summary><strong>Branch statuses ignore custom day flags</strong></summary>

Expected in the current implementation. Classification uses fixed 30/90 day cutoffs in `analyze_branch()`.

</details>

<details>
<summary><strong>JSON or text output is not written to the `-o` path</strong></summary>

Those formats print to stdout. Redirect output to a file if you need to save it.

</details>

## Development

```bash
git clone https://github.com/SaadEddine-ware/Git-graveyard.git
cd Git-graveyard
python -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m pytest -q
```

Layout:

```text
src/git_graveyard/
  cli.py       Argument parsing and output dispatch
  analyzer.py  Branch classification and dead-code scan
  git.py       Safe git command wrapper
  reporters.py HTML, JSON, and text renderers
tests/         Analyzer, git wrapper, and reporter tests
```

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).
