from datetime import datetime, timezone

import pytest

from github_repo_analyser.domain.models import RepoRef, RepoSnapshot
from github_repo_analyser.presentation.benchmark import (
    Scenario,
    format_table,
    main,
    run_benchmark,
)

REF = RepoRef("octocat", "Hello-World")


class FakeGithub:
    """Each API call costs ``cost`` seconds on a fake clock and is counted."""

    def __init__(self, cost: float) -> None:
        self.now = 0.0
        self.cost = cost
        self.calls = 0

    def clock(self) -> float:
        return self.now

    def fetch_snapshot(self, ref: RepoRef) -> RepoSnapshot:
        self.calls += 1
        self.now += self.cost
        return RepoSnapshot(
            ref=ref,
            description="demo",
            stars=1,
            forks=1,
            open_issues=0,
            default_branch="main",
            created_at=datetime(2020, 1, 1, tzinfo=timezone.utc),
            pushed_at=None,
            languages={"Python": 10},
        )


def _run(fake: FakeGithub, runs: int = 3):
    return run_benchmark(
        REF, token=None, runs=runs, clock=fake.clock, make_github=lambda token: fake
    )


def test_cache_hits_never_call_the_api_and_no_cache_always_does():
    fake = FakeGithub(cost=0.5)
    no_cache, miss, hit = _run(fake, runs=3)

    # no cache: 3 timed calls. miss: 3 calls (each run starts empty). hit: 1 priming call + 0 timed.
    assert fake.calls == 3 + 3 + 1
    assert no_cache.seconds == (0.5, 0.5, 0.5)
    assert miss.seconds == (0.5, 0.5, 0.5)
    assert hit.seconds == (0.0, 0.0, 0.0)


def test_scenarios_have_the_requested_number_of_runs():
    scenarios = _run(FakeGithub(cost=0.1), runs=4)

    assert [s.name for s in scenarios] == ["no cache", "cache miss", "cache hit"]
    assert all(s.runs == 4 for s in scenarios)


def test_scenario_statistics():
    s = Scenario("x", (1.0, 3.0, 2.0))

    assert s.minimum == 1.0
    assert s.maximum == 3.0
    assert s.median == 2.0
    assert s.mean == 2.0


def test_table_reports_speedup_of_cache_hit_over_no_cache():
    scenarios = [
        Scenario("no cache", (0.4, 0.4)),
        Scenario("cache miss", (0.41, 0.41)),
        Scenario("cache hit", (0.001, 0.001)),
    ]

    table = format_table(REF, scenarios)

    assert "octocat/Hello-World" in table
    assert "400x faster" in table


def test_main_rejects_zero_runs(capsys):
    with pytest.raises(SystemExit) as info:
        main(["octocat/Hello-World", "--runs", "0"])
    assert info.value.code == 2


def test_main_rejects_a_bad_repository(capsys):
    assert main(["not-a-repo"]) == 2
    assert "Expected 'owner/name'" in capsys.readouterr().err
