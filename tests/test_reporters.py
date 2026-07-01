"""Tests for report generators."""

from __future__ import annotations

import json

from git_graveyard.analyzer import Graveyard
from git_graveyard.reporters import report_html, report_json, report_txt


class TestReportJson:
    def test_json_valid(self, git_repo):
        g = Graveyard(git_repo)
        g.analyze()
        output = report_json(g)
        data = json.loads(output)
        assert "summary" in data
        assert "branches" in data
        assert data["repo"] == "test_repo"

    def test_json_summary(self, git_repo):
        g = Graveyard(git_repo)
        g.analyze()
        data = json.loads(report_json(g))
        assert data["summary"]["total_branches"] > 0


class TestReportTxt:
    def test_txt_output(self, git_repo):
        g = Graveyard(git_repo)
        g.analyze()
        output = report_txt(g)
        assert "Git Graveyard Report" in output
        assert "test_repo" in output


class TestReportHtml:
    def test_html_output(self, git_repo):
        g = Graveyard(git_repo)
        g.analyze()
        output = report_html(g)
        assert "Git Graveyard" in output
        assert "test_repo" in output

    def test_html_escapes(self, git_repo):
        g = Graveyard(git_repo)
        g.dead_code = [{"file": "<script>alert(1)</script>", "line": 1, "kind": "TODO", "content": "test"}]
        output = report_html(g)
        assert "<script>" not in output
        assert "&lt;script&gt;" in output


class TestSave:
    def test_save_html(self, git_repo, tmp_path):
        g = Graveyard(git_repo)
        g.analyze()
        output_file = tmp_path / "report.html"
        g.save(str(output_file), fmt="html")
        assert output_file.exists()
        assert "Git Graveyard" in output_file.read_text()

    def test_save_json(self, git_repo, tmp_path):
        g = Graveyard(git_repo)
        g.analyze()
        output_file = tmp_path / "report.json"
        g.save(str(output_file), fmt="json")
        assert output_file.exists()
        data = json.loads(output_file.read_text())
        assert "summary" in data
