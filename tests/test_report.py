import json
from datetime import datetime, timezone

from github_repo_analyser.application.analyse_history import CommitHistory
from github_repo_analyser.domain.history import compile_filter
from github_repo_analyser.domain.models import Commit, RepoRef
from github_repo_analyser.presentation.report import json_report, markdown_report, render_history

REF = RepoRef("octocat", "Hello-World")
COMMITS = (
    Commit("aaaaaaa111", "Fix | pipe", "Ada", datetime(2026, 12, 14, tzinfo=timezone.utc)),
    Commit("bbbbbbb222", "Add docs", "Grace", datetime(2026, 12, 15, tzinfo=timezone.utc)),
    Commit("ccccccc333", "fix again", "Ada", datetime(2026, 12, 16, tzinfo=timezone.utc)),
)


def _history(limit: int = 300) -> CommitHistory:
    return CommitHistory(ref=REF, commits=COMMITS, limit=limit)


def test_markdown_lists_only_matching_commits_when_filtered():
    text = markdown_report(None, _history(), compile_filter("fix"))

    assert "# Analysis of octocat/Hello-World" in text
    assert "Matching commits: 2" in text
    assert "`ccccccc`" in text
    assert "`bbbbbbb`" not in text


def test_markdown_escapes_pipes_in_messages():
    text = markdown_report(None, _history(), None)
    assert "Fix \\| pipe" in text


def test_markdown_warns_when_limit_reached():
    text = markdown_report(None, _history(limit=3), None)
    assert "Limit of 3 reached" in text


def test_json_is_valid_and_matches_filter():
    data = json.loads(json_report(None, _history(), compile_filter("fix")))

    history = data["history"]
    assert data["repository"] == "octocat/Hello-World"
    assert history["commits_fetched"] == 3
    assert history["commits_matched"] == 2
    assert history["filter"] == "fix"
    assert [c["sha"] for c in history["commits"]] == ["aaaaaaa111", "ccccccc333"]
    assert history["by_author"] == [{"author": "Ada", "commits": 2}]


def test_terminal_summary_shows_contributors_and_commits():
    text = render_history(_history(), None)
    assert "[contributors]" in text
    assert "Ada" in text
    assert "aaaaaaa" in text
