# Git Graveyard

**Find abandoned branches, dead code, and forgotten work in your git repositories.**

## What It Does

Git Graveyard scans your git repository and generates a visual report of everything that's been abandoned or forgotten:
- **Dead branches** — stale, abandoned, or merged-but-kept branches
- **Forgotten stashes** — stashes you never applied
- **Reverted commits** — code that was written then undone
- **Deleted files** — files that were removed from the repo
- **Dead code markers** — TODOs, FIXMEs, HACKs left in the codebase

## Why Use It?

Every repository accumulates cruft over time. Old feature branches that were never deleted, stashes from three months ago, TODO comments that will never be addressed. Git Graveyard helps you:

- **Clean up** — identify what can be safely deleted
- **Understand history** — see what was tried and abandoned
- **Improve code quality** — find dead code markers
- **Onboard faster** — new team members can see what's been tried before

## How It Works

1. **Lists all branches** (local and remote) sorted by last commit date
2. **Classifies each branch** as active, stale (30+ days), abandoned (90+ days), or merged
3. **Scans for stashes** with timestamps
4. **Finds revert commits** in the history
5. **Identifies deleted files** from git log
6. **Scans tracked files** for TODO/FIXME/HACK/XXX markers
7. **Generates a report** in HTML (visual), JSON, or plain text

## Installation

```bash
pip install git-graveyard
```

## Quick Start

```bash
# Analyze current repo
git-graveyard

# Analyze a specific repo
git-graveyard /path/to/repo

# Generate JSON report
git-graveyard . -f json

# Custom thresholds
git-graveyard . --stale-days 60 --abandoned-days 180
```

## Usage

### Basic Analysis

```bash
git-graveyard                    # Current directory
git-graveyard /path/to/repo      # Specific repo
```

### Output Formats

```bash
git-graveyard . -f html          # Visual HTML report (default)
git-graveyard . -f json          # JSON for scripting
git-graveyard . -f txt           # Plain text
```

### Custom Thresholds

```bash
git-graveyard . --stale-days 14          # Mark stale after 14 days
git-graveyard . --abandoned-days 60      # Mark abandoned after 60 days
```

### Sandbox Mode

```bash
git-graveyard . --sandbox /safe/path     # Restrict git commands to this directory
```

## Branch Classification

| Status | Definition | What to Do |
|--------|-----------|------------|
| **Active** | Updated within last 30 days | Keep |
| **Stale** | Not updated in 30-90 days | Review, consider deleting |
| **Abandoned** | Not updated in 90+ days | Likely safe to delete |
| **Merged** | Fully merged into main/master | Safe to delete |

## Reading the Report

### HTML Report
The HTML report shows:
- Summary statistics at the top
- Dead branches with commit history
- Stashes with timestamps
- Reverted commits
- Deleted files
- Dead code markers (TODOs, etc.)

### JSON Report
```json
{
  "repo": "my-project",
  "summary": {
    "total_branches": 12,
    "stale_branches": 3,
    "abandoned_branches": 2,
    "merged_branches": 4,
    "stashes": 5,
    "reverts": 1,
    "dead_code_items": 15
  },
  "branches": [...],
  "stashes": [...],
  "reverts": [...],
  "abandoned_files": [...],
  "dead_code": [...]
}
```

## Python API

```python
from git_graveyard import Graveyard

g = Graveyard("/path/to/repo")
g.analyze()

print(g.summary())
# {'total_branches': 12, 'stale_branches': 3, ...}

# Get specific data
dead = g.dead_branches()
print(f"{len(dead)} branches to clean up")

# Save reports
g.save("report.html", fmt="html")
g.save("report.json", fmt="json")
```

## Configuration

| Option | Description | Default |
|--------|-------------|---------|
| `--stale-days` | Days before branch is stale | 30 |
| `--abandoned-days` | Days before branch is abandoned | 90 |
| `--no-parallel` | Disable parallel analysis | parallel enabled |
| `--sandbox` | Restrict git commands | none |
| `-v, --verbose` | Verbose output | off |

## Architecture

```
src/git_graveyard/
  __init__.py      Public API
  git.py           Safe git subprocess wrapper (list-based, no injection)
  analyzer.py      Branch analysis, stashes, reverts, dead code
  reporters.py     HTML/JSON/TXT report generation
  cli.py           CLI entry point
```

## Performance

For large repositories with many branches, analysis runs in parallel using Python's `ThreadPoolExecutor`. You can disable this with `--no-parallel`.

## License

GPLv3
