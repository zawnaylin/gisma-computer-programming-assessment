from dataclasses import replace
from datetime import datetime, timezone

from github_repo_analyser.domain.analysers import (
    ACTIVE_WITHIN_DAYS,
    FreshnessAnalyser,
    LanguageAnalyser,
    PopularityAnalyser,
)
from github_repo_analyser.domain.models import RepoRef
from tests.conftest import NOW


def _values(findings):
    return {f.metric: f.value for f in findings}


def test_popularity_computes_forks_per_star(snapshot):
    values = _values(PopularityAnalyser().analyse(snapshot, NOW))
    assert values["stars"] == 100
    assert values["forks_per_star"] == 0.25


def test_popularity_handles_zero_stars(snapshot):
    no_stars = replace(snapshot, stars=0)
    values = _values(PopularityAnalyser().analyse(no_stars, NOW))
    assert values["forks_per_star"] is None


def test_freshness_marks_recent_push_as_active(snapshot):
    values = _values(FreshnessAnalyser().analyse(snapshot, NOW))
    assert values["days_since_last_push"] == 13
    assert values["is_active"] is True


def test_freshness_marks_old_push_as_inactive(snapshot):
    stale = replace(snapshot, pushed_at=datetime(2020, 1, 1, tzinfo=timezone.utc))
    values = _values(FreshnessAnalyser().analyse(stale, NOW))
    assert values["is_active"] is False
    assert values["days_since_last_push"] > ACTIVE_WITHIN_DAYS


def test_languages_report_shares_and_primary(snapshot):
    values = _values(LanguageAnalyser().analyse(snapshot, NOW))
    assert values["primary_language"] == "Python"
    assert values["language_count"] == 2
    assert values["share_pct.Python"] == 75.0
    assert values["share_pct.Shell"] == 25.0


def test_languages_with_no_code(snapshot):
    empty = replace(snapshot, languages={})
    values = _values(LanguageAnalyser().analyse(empty, NOW))
    assert values["primary_language"] is None
    assert values["language_count"] == 0


def test_repo_ref_parses_owner_name_and_urls():
    assert RepoRef.parse("octocat/Hello-World") == RepoRef("octocat", "Hello-World")
    assert RepoRef.parse("https://github.com/octocat/Hello-World/") == RepoRef(
        "octocat", "Hello-World"
    )
    assert RepoRef.parse("https://github.com/octocat/Hello-World.git") == RepoRef(
        "octocat", "Hello-World"
    )
