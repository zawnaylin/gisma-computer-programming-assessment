"""Pure analysis of commit history: regex filtering and activity summaries. No I/O.

Times are the author timestamps GitHub reports. The API gives them in UTC, so weekday
and hour are UTC, not the author's local time.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from github_repo_analyser.domain.models import Commit

WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def compile_filter(pattern: str | None) -> re.Pattern[str] | None:
    """Compile a commit-message filter. Matching is case-insensitive.

    Raises ``re.error`` for an invalid pattern. An empty pattern means no filter.
    """
    if not pattern:
        return None
    return re.compile(pattern, re.IGNORECASE)


def filter_commits(
    commits: Iterable[Commit], pattern: re.Pattern[str] | None
) -> list[Commit]:
    """Keep commits whose full message matches ``pattern`` anywhere."""
    if pattern is None:
        return list(commits)
    return [commit for commit in commits if pattern.search(commit.message)]


@dataclass(frozen=True, slots=True)
class Activity:
    total: int
    first: Commit | None  # oldest commit
    last: Commit | None  # newest commit
    by_author: tuple[tuple[str, int], ...]  # most commits first
    by_weekday: tuple[tuple[str, int], ...]  # Mon..Sun, zeros included
    by_hour: tuple[tuple[str, int], ...]  # "00".."23", zeros included
    by_month: tuple[tuple[str, int], ...]  # "YYYY-MM", chronological, gaps filled


def summarise(commits: Sequence[Commit]) -> Activity:
    if not commits:
        return Activity(0, None, None, (), tuple((d, 0) for d in WEEKDAYS),
                        tuple((f"{h:02d}", 0) for h in range(24)), ())

    authors = Counter(commit.author for commit in commits)
    weekdays = Counter(commit.authored_at.weekday() for commit in commits)
    hours = Counter(commit.authored_at.hour for commit in commits)
    months = Counter(commit.authored_at.strftime("%Y-%m") for commit in commits)
    ordered = sorted(commits, key=lambda commit: commit.authored_at)

    return Activity(
        total=len(commits),
        first=ordered[0],
        last=ordered[-1],
        by_author=tuple(sorted(authors.items(), key=lambda item: (-item[1], item[0]))),
        by_weekday=tuple((name, weekdays.get(i, 0)) for i, name in enumerate(WEEKDAYS)),
        by_hour=tuple((f"{h:02d}", hours.get(h, 0)) for h in range(24)),
        by_month=tuple((month, months.get(month, 0)) for month in _month_range(months)),
    )


def _month_range(months: Counter[str]) -> list[str]:
    """Every month from the earliest to the latest seen, so quiet months show as zero."""
    first_year, first_month = map(int, min(months).split("-"))
    last_year, last_month = map(int, max(months).split("-"))
    result: list[str] = []
    year, month = first_year, first_month
    while (year, month) <= (last_year, last_month):
        result.append(f"{year:04d}-{month:02d}")
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return result
