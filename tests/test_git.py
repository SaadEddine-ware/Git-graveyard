"""Tests for git operations."""

from __future__ import annotations

from git_graveyard.git import GitClient


class TestGitClient:
    def test_run_basic(self, git_repo):
        client = GitClient(cwd=git_repo)
        output = client.run("log --oneline")
        assert "initial commit" in output
        assert "add utils" in output

    def test_get_branches(self, git_repo):
        client = GitClient(cwd=git_repo)
        branches = client.get_branches()
        branch_names = [b.replace("remotes/origin/", "") for b in branches]
        assert any("main" in b or "master" in b for b in branch_names)
        assert any("feature-branch" in b for b in branch_names)

    def test_get_stashes_empty(self, git_repo):
        client = GitClient(cwd=git_repo)
        stashes = client.get_stashes()
        assert stashes == []

    def test_get_reverts_empty(self, git_repo):
        client = GitClient(cwd=git_repo)
        reverts = client.get_reverts()
        assert reverts == []

    def test_get_deleted_files_empty(self, git_repo):
        client = GitClient(cwd=git_repo)
        files = client.get_deleted_files()
        assert files == []

    def test_sandbox_restriction(self, git_repo):
        client = GitClient(cwd=git_repo, sandbox=git_repo)
        # Should work within sandbox
        output = client.run("log --oneline")
        assert output

    def test_nonexistent_repo(self, tmp_path):
        client = GitClient(cwd=tmp_path)
        output = client.run("log --oneline")
        assert output == ""
