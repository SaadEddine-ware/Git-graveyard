"""Git operations — safe subprocess wrapper."""

from __future__ import annotations

import logging
import shlex
import subprocess
from pathlib import Path

logger = logging.getLogger("git_graveyard")


class GitClient:
    """Safe git command execution with optional sandbox."""

    def __init__(self, cwd: str | Path | None = None, sandbox: str | Path | None = None) -> None:
        self.cwd = Path(cwd).resolve() if cwd else Path.cwd()
        self.sandbox = Path(sandbox).resolve() if sandbox else None

    def run(self, cmd: str, timeout: int = 30) -> str:
        """Run a git command and return stripped output.

        Raises PermissionError if sandbox is set and cwd is outside it.
        Raises TimeoutError if the command times out.
        """
        if self.sandbox:
            resolved = self.cwd.resolve()
            if not str(resolved).startswith(str(self.sandbox)):
                raise PermissionError(f"Access denied: {resolved} is outside sandbox {self.sandbox}")

        safe_args = shlex.split(cmd)
        try:
            output = subprocess.check_output(
                ["git"] + safe_args,
                cwd=str(self.cwd),
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=timeout,
            )
            return output.strip()
        except subprocess.TimeoutExpired:
            raise TimeoutError(f"git command timed out: {safe_args[:60]}")
        except subprocess.CalledProcessError:
            return ""

    def get_branches(self) -> list[str]:
        """List all branches sorted by committer date."""
        output = self.run("branch -a --sort=-committerdate")
        branches = []
        for line in output.split("\n"):
            line = line.strip().replace("* ", "")
            if not line or line.startswith("remotes/origin/HEAD"):
                continue
            branches.append(line)
        return branches

    def get_stashes(self) -> list[dict[str, object]]:
        """List all stashes with metadata."""
        output = self.run("stash list --format='%gd|%ct|%s'")
        stashes = []
        for line in output.split("\n"):
            parts = line.split("|", 2)
            if len(parts) == 3:
                try:
                    stashes.append({"ref": parts[0], "ts": int(parts[1]), "subject": parts[2]})
                except ValueError:
                    continue
        return stashes

    def get_reverts(self) -> list[dict[str, str | int]]:
        """Find all revert commits."""
        output = self.run("log --all --grep='revert' --format='%h|%ct|%s|%an'")
        reverts = []
        for line in output.split("\n"):
            parts = line.split("|", 3)
            if len(parts) == 4:
                try:
                    reverts.append({
                        "hash": parts[0],
                        "ts": int(parts[1]),
                        "subject": parts[2],
                        "author": parts[3],
                    })
                except ValueError:
                    continue
        return reverts

    def get_deleted_files(self) -> list[dict[str, str]]:
        """Find all files that were deleted from the repo."""
        output = self.run("log --diff-filter=D --summary --format='%h|%ct'")
        files = []
        current_hash = ""
        current_ts = 0
        for line in output.split("\n"):
            if "|" in line and line.count("|") == 1:
                parts = line.split("|")
                current_hash = parts[0]
                try:
                    current_ts = int(parts[1])
                except ValueError:
                    current_ts = 0
            elif "delete mode" in line:
                fname = line.split("\t")[-1] if "\t" in line else line.split()[-1]
                from datetime import datetime
                date_str = datetime.fromtimestamp(current_ts).strftime("%Y-%m-%d %H:%M") if current_ts else "unknown"
                files.append({"file": fname, "hash": current_hash, "date": date_str})
        return files
