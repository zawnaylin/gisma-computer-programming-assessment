import re
from datetime import datetime, timezone

import pytest

from github_repo_analyser.domain.history import (
    compile_filter,
    filter_commits,
    summarise,
)
from github_repo_analyser.domain.models import Commit


def _commit(message: str, author: str, when: datetime, sha: str = "abcdef1234") -> Commit:
    return Commit(sha=sha, message=message, author=author, authored_at=when)


UTC = timezone.utc
# 2026-12-14 is a Monday.
COMMITS = [
    _commit("Fix login bug\n\nDetails here", "Ada", datetime(2026, 12, 14, 9, tzinfo=UTC)),
    _commit("Add README", "Grace", datetime(2026, 12, 15, 9, tzinfo=UTC)),
    _commit("fix typo in docs", "Ada", datetime(2026, 12, 15, 23, tzinfo=UTC)),
    _commit("Release 1.0", "Ada", datetime(2027, 2, 1, 12, tzinfo=UTC)),
]


def test_empty_pattern_means_no_filter():
    assert compile_filter("") is None
    assert compile_filter(None) is None


def test_filter_is_case_insensitive_and_searches_whole_message():
    matched = filter_commits(COMMITS, compile_filter("FIX"))
    assert [c.message.splitlines()[0] for c in matched] == ["Fix login bug", "fix typo in docs"]


def test_filter_matches_text_on_later_lines():
    matched = filter_commits(COMMITS, compile_filter("details"))
    assert len(matched) == 1


def test_filter_supports_regex_anchors():
    matched = filter_commits(COMMITS, compile_filter(r"^release \d+\.\d+$"))
    assert [c.message for c in matched] == ["Release 1.0"]


def test_invalid_regex_raises():
    with pytest.raises(re.error):
        compile_filter("(unclosed")


def test_no_filter_returns_all():
    assert filter_commits(COMMITS, None) == COMMITS


def test_summary_counts_authors_most_common_first():
    activity = summarise(COMMITS)
    assert activity.total == 4
    assert activity.by_author == (("Ada", 3), ("Grace", 1))


def test_summary_weekdays_and_hours_include_zeros():
    activity = summarise(COMMITS)
    weekdays = dict(activity.by_weekday)
    assert list(weekdays) == ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    assert weekdays["Mon"] == 2  # 2026-12-14 and 2027-02-01
    assert weekdays["Tue"] == 2  # both on 2026-12-15
    assert weekdays["Sun"] == 0
    hours = dict(activity.by_hour)
    assert len(hours) == 24
    assert hours["09"] == 2
    assert hours["23"] == 1


def test_summary_fills_quiet_months_between_first_and_last():
    activity = summarise(COMMITS)
    assert activity.by_month == (
        ("2026-12", 3),
        ("2027-01", 0),
        ("2027-02", 1),
    )


def test_summary_first_and_last_are_oldest_and_newest():
    activity = summarise(COMMITS)
    assert activity.first.message == "Fix login bug\n\nDetails here"
    assert activity.last.message == "Release 1.0"


def test_summary_of_nothing_is_all_zero():
    activity = summarise([])
    assert activity.total == 0
    assert activity.first is None and activity.last is None
    assert activity.by_author == () and activity.by_month == ()
    assert all(count == 0 for _, count in activity.by_weekday)
