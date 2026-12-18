from datetime import datetime, timezone

import pytest

from github_repo_analyser.domain.models import RepoRef, RepoSnapshot

NOW = datetime(2026, 12, 14, tzinfo=timezone.utc)


@pytest.fixture
def snapshot() -> RepoSnapshot:
    return RepoSnapshot(
        ref=RepoRef("octocat", "Hello-World"),
        description="demo",
        stars=100,
        forks=25,
        open_issues=3,
        default_branch="main",
        created_at=datetime(2024, 12, 14, tzinfo=timezone.utc),
        pushed_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
        languages={"Python": 750, "Shell": 250},
    )
