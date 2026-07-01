"""Tests for the analyzer."""

from __future__ import annotations

from git_graveyard.analyzer import Graveyard


class TestGraveyard:
    def test_analyze(self, git_repo):
        g = Graveyard(git_repo)
        g.analyze()
        assert len(g.branches) > 0
        assert g.repo_name == "test_repo"

    def test_summary(self, git_repo):
        g = Graveyard(git_repo)
        g.analyze()
        s = g.summary()
        assert s["total_branches"] > 0
        assert isinstance(s["active_branches"], int)

    def test_dead_branches(self, git_repo):
        g = Graveyard(git_repo)
        g.analyze()
        dead = g.dead_branches()
        assert isinstance(dead, list)

    def test_invalid_repo(self, tmp_path):
        g = Graveyard(tmp_path)
        try:
            g.analyze()
        except ValueError as e:
            assert "No git repo" in str(e)

    def test_progress_callback(self, git_repo):
        g = Graveyard(git_repo)
        progress = []
        g.analyze(progress_callback=lambda cur, total: progress.append((cur, total)))
        assert len(progress) > 0

    def test_custom_config(self, git_repo):
        g = Graveyard(git_repo, config={"stale_days": 1, "abandoned_days": 2})
        g.analyze()
        assert g.config["stale_days"] == 1
