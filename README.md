# Git Graveyard ⚰️

Analyzes your git history and generates a visual "graveyard" of abandoned code.

## Features

- **Dead branches** — abandoned, stale, and merged-but-unnecessary branches
- **Stashes** — forgotten stashes with timestamps
- **Reverts** — commits that undid other commits
- **Deleted files** — files that were removed from the repo
- **Dead code markers** — TODOs, FIXMEs, HACKs left behind

## Usage

```bash
pip install -r requirements.txt

# Analyze current repo
python graveyard.py

# Analyze specific repo
python graveyard.py /path/to/repo

# Custom output
python graveyard.py . -o report.html
```

Open the generated HTML in any browser.
