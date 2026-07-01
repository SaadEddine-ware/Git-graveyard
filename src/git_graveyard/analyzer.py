"""Repository analysis — branches, stashes, reverts, dead code."""

from __future__ import annotations

import datetime
import logging
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Callable

from git_graveyard.git import GitClient

logger = logging.getLogger("git_graveyard")

DEFAULT_CONFIG = {
    "stale_days": 30,
    "abandoned_days": 90,
    "dead_code_patterns": ["TODO", "FIXME", "HACK", "XXX"],
    "parallel": True,
    "max_workers": 4,
}


def analyze_branch(client: GitClient, branch: str) -> dict | None:
    """Analyze a single branch for staleness and activity."""
    info: dict = {
        "name": branch,
        "is_remote": "remotes/" in branch,
        "commits": [],
        "status": "alive",
        "size_kb": 0,
        "file_count": 0,
        "total_commits": 0,
    }
    ref = branch.replace("remotes/origin/", "origin/") if info["is_remote"] else branch

    try:
        last_commit = client.run(f"log {ref} -1 --format='%ct|%s|%an'")
        if not last_commit:
            return None
        ts, subject, author = last_commit.split("|", 2)
        info["last_commit_ts"] = int(ts)
        info["last_commit_date"] = datetime.datetime.fromtimestamp(int(ts)).strftime("%Y-%m-%d %H:%M")
        info["last_commit_subject"] = subject
        info["author"] = author
    except (ValueError, IndexError):
        return None

    base = client.run(f"merge-base {ref} main 2>/dev/null || git merge-base {ref} master 2>/dev/null || echo ''")
    info["base"] = base

    ahead_str = client.run(f"rev-list --count {ref} ^main 2>/dev/null || git rev-list --count {ref} ^master 2>/dev/null || echo 0")
    info["ahead"] = int(ahead_str) if ahead_str else 0
    behind_str = client.run(f"rev-list --count main ^{ref} 2>/dev/null || git rev-list --count master ^{ref} 2>/dev/null || echo 0")
    info["behind"] = int(behind_str) if behind_str else 0
    info["total_commits"] = info["ahead"]

    if base:
        diff_out = client.run(f"diff --stat {base}...{ref} 2>/dev/null")
        if diff_out:
            for line in diff_out.split("\n"):
                m = re.search(r"(\d+) insertions?", line)
                if m:
                    info["size_kb"] += int(m.group(1))
                m = re.search(r"(\d+) deletions?", line)
                if m:
                    info["size_kb"] += int(m.group(1))
                m = re.search(r"(\d+) file", line)
                if m:
                    info["file_count"] += int(m.group(1))

    now = datetime.datetime.now()
    last = datetime.datetime.fromtimestamp(info["last_commit_ts"])
    info["days_stale"] = (now - last).days

    if info["ahead"] == 0 and info["behind"] > 0:
        info["status"] = "merged"
    elif info["days_stale"] > 90:
        info["status"] = "abandoned"
    elif info["days_stale"] > 30:
        info["status"] = "stale"
    else:
        info["status"] = "active"

    if info["status"] in ("abandoned", "stale", "merged"):
        log_output = client.run(f"log {ref} --oneline --format='%h|%ct|%s' -20")
        for line in log_output.split("\n"):
            parts = line.split("|", 2)
            if len(parts) == 3:
                try:
                    info["commits"].append({"hash": parts[0], "ts": int(parts[1]), "subject": parts[2]})
                except ValueError:
                    continue
    return info


class Graveyard:
    """Analyze a git repository for abandoned code."""

    def __init__(self, repo_path: str | Path, config: dict | None = None) -> None:
        self.repo_path = Path(repo_path).resolve()
        self.repo_name = self.repo_path.name
        self.config = {**DEFAULT_CONFIG, **(config or {})}
        self.client = GitClient(cwd=self.repo_path)
        self.branches: list[dict] = []
        self.stashes: list[dict] = []
        self.reverts: list[dict] = []
        self.abandoned_files: list[dict] = []
        self.dead_code: list[dict] = []

    def analyze(self, progress_callback: Callable[[int, int], None] | None = None) -> Graveyard:
        """Run full analysis of the repository."""
        if not (self.repo_path / ".git").exists():
            raise ValueError(f"No git repo at {self.repo_path}")

        total_start = time.time()
        logger.info("Analyzing graveyard of %s...", self.repo_name)

        # Branches
        logger.info("Scanning branches...")
        all_branches = self.client.get_branches()
        total = len(all_branches)

        if self.config.get("parallel", True) and total > 1:
            with ThreadPoolExecutor(max_workers=self.config["max_workers"]) as pool:
                futures = {
                    pool.submit(analyze_branch, self.client, b): b
                    for b in all_branches
                }
                for i, fut in enumerate(as_completed(futures)):
                    info = fut.result()
                    if info:
                        self.branches.append(info)
                    if progress_callback:
                        progress_callback(i + 1, total)
        else:
            for i, b in enumerate(all_branches):
                info = analyze_branch(self.client, b)
                if info:
                    self.branches.append(info)
                if progress_callback:
                    progress_callback(i + 1, total)

        logger.info("Found %d branches in %.1fs", len(self.branches), time.time() - total_start)

        # Stashes
        logger.info("Scanning stashes...")
        self.stashes = self.client.get_stashes()
        logger.info("Found %d stashes", len(self.stashes))

        # Reverts
        logger.info("Scanning reverts...")
        self.reverts = self.client.get_reverts()
        logger.info("Found %d reverts", len(self.reverts))

        # Deleted files
        logger.info("Scanning deleted files...")
        self.abandoned_files = self.client.get_deleted_files()
        logger.info("Found %d deleted files", len(self.abandoned_files))

        # Dead code
        logger.info("Analyzing dead code patterns...")
        self._find_dead_code()
        logger.info("Found %d dead code markers", len(self.dead_code))

        return self

    def _find_dead_code(self) -> None:
        """Scan tracked files for dead code markers (TODO, FIXME, etc.)."""
        patterns = {
            p: re.compile(re.escape(p), re.IGNORECASE)
            for p in self.config["dead_code_patterns"]
        }
        try:
            ls_output = self.client.run("ls-files")
            for line in ls_output.split("\n"):
                if not line:
                    continue
                full = self.repo_path / line
                if not full.is_file():
                    continue
                try:
                    with open(full, "r", encoding="utf-8", errors="ignore") as f:
                        for i, content in enumerate(f, 1):
                            for kind, pattern in patterns.items():
                                if pattern.search(content):
                                    self.dead_code.append({
                                        "file": line,
                                        "line": i,
                                        "kind": kind,
                                        "content": content.strip()[:80],
                                    })
                except (IOError, OSError):
                    pass
        except Exception as exc:
            logger.warning("Error scanning for dead code: %s", exc)

    def summary(self) -> dict[str, int]:
        """Return summary statistics."""
        return {
            "total_branches": len(self.branches),
            "active_branches": sum(1 for b in self.branches if b.get("status") == "active"),
            "stale_branches": sum(1 for b in self.branches if b.get("status") == "stale"),
            "abandoned_branches": sum(1 for b in self.branches if b.get("status") == "abandoned"),
            "merged_branches": sum(1 for b in self.branches if b.get("status") == "merged"),
            "stashes": len(self.stashes),
            "reverts": len(self.reverts),
            "deleted_files": len(self.abandoned_files),
            "dead_code_items": len(self.dead_code),
        }

    def dead_branches(self) -> list[dict]:
        """Return branches that are stale, abandoned, or merged."""
        return [b for b in self.branches if b.get("status") in ("abandoned", "stale", "merged")]

    def save(self, output: str = "graveyard.html", fmt: str = "html") -> str:
        """Save the report to a file."""
        from git_graveyard.reporters import report_html, report_json, report_txt

        if fmt == "json":
            content = report_json(self)
        elif fmt == "txt":
            content = report_txt(self)
        else:
            content = report_html(self)

        Path(output).write_text(content, encoding="utf-8")
        logger.info("Report saved to %s", output)
        return output
