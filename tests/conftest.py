"""Shared test fixtures."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest


@pytest.fixture
def git_repo(tmp_path):
    """Create a temporary git repo with some history."""
    repo = tmp_path / "test_repo"
    repo.mkdir()

    # Init
    subprocess.run(["git", "init"], cwd=str(repo), capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=str(repo), capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=str(repo), capture_output=True)

    # Create some commits
    (repo / "main.py").write_text("print('hello')")
    subprocess.run(["git", "add", "."], cwd=str(repo), capture_output=True)
    subprocess.run(["git", "commit", "-m", "initial commit"], cwd=str(repo), capture_output=True)

    (repo / "main.py").write_text("print('hello world')")
    (repo / "utils.py").write_text("# TODO: fix this\ndef helper():\n    pass")
    subprocess.run(["git", "add", "."], cwd=str(repo), capture_output=True)
    subprocess.run(["git", "commit", "-m", "add utils"], cwd=str(repo), capture_output=True)

    # Create a branch
    subprocess.run(["git", "checkout", "-b", "feature-branch"], cwd=str(repo), capture_output=True)
    (repo / "feature.py").write_text("def feature():\n    pass")
    subprocess.run(["git", "add", "."], cwd=str(repo), capture_output=True)
    subprocess.run(["git", "commit", "-m", "add feature"], cwd=str(repo), capture_output=True)

    # Go back to main
    subprocess.run(["git", "checkout", "main"], cwd=str(repo), capture_output=True)

    return repo
