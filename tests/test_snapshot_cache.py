from dataclasses import replace
from datetime import datetime, timezone

import pytest

from github_repo_analyser.domain.errors import RepositoryNotFound
from github_repo_analyser.domain.models import RepoRef
from github_repo_analyser.infrastructure.snapshot_cache import CachingGateway


class CountingGateway:
    def __init__(self, snapshot):
        self._snapshot = snapshot
        self.calls = 0

    def fetch_snapshot(self, ref):
        self.calls += 1
        return replace(self._snapshot, ref=ref)


class Clock:
    def __init__(self, now: float = 1_000_000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def _cache(tmp_path, inner, clock, ttl=60.0):
    return CachingGateway(inner, cache_dir=tmp_path / "cache", ttl_seconds=ttl, clock=clock)


def test_second_fetch_is_served_from_disk(tmp_path, snapshot):
    inner = CountingGateway(snapshot)
    gateway = _cache(tmp_path, inner, Clock())

    first = gateway.fetch_snapshot(snapshot.ref)
    second = gateway.fetch_snapshot(snapshot.ref)

    assert inner.calls == 1
    assert second == first == snapshot


def test_cached_snapshot_round_trips_every_field(tmp_path, snapshot):
    no_push = replace(snapshot, pushed_at=None, description=None, languages={})
    clock = Clock()
    _cache(tmp_path, CountingGateway(no_push), clock).fetch_snapshot(no_push.ref)

    loaded = _cache(tmp_path, CountingGateway(snapshot), clock).fetch_snapshot(no_push.ref)
    assert loaded == no_push


def test_expired_entry_is_refetched(tmp_path, snapshot):
    inner = CountingGateway(snapshot)
    clock = Clock()
    gateway = _cache(tmp_path, inner, clock, ttl=60.0)

    gateway.fetch_snapshot(snapshot.ref)
    clock.now += 61
    gateway.fetch_snapshot(snapshot.ref)

    assert inner.calls == 2


def test_entry_is_fresh_just_before_ttl(tmp_path, snapshot):
    inner = CountingGateway(snapshot)
    clock = Clock()
    gateway = _cache(tmp_path, inner, clock, ttl=60.0)

    gateway.fetch_snapshot(snapshot.ref)
    clock.now += 60
    gateway.fetch_snapshot(snapshot.ref)

    assert inner.calls == 1


def test_zero_ttl_never_serves_from_cache(tmp_path, snapshot):
    inner = CountingGateway(snapshot)
    clock = Clock()
    gateway = _cache(tmp_path, inner, clock, ttl=0.0)

    gateway.fetch_snapshot(snapshot.ref)
    clock.now += 1
    gateway.fetch_snapshot(snapshot.ref)

    assert inner.calls == 2


def test_repo_names_are_matched_case_insensitively(tmp_path, snapshot):
    inner = CountingGateway(snapshot)
    gateway = _cache(tmp_path, inner, Clock())

    gateway.fetch_snapshot(RepoRef("octocat", "Hello-World"))
    gateway.fetch_snapshot(RepoRef("OctoCat", "hello-world"))

    assert inner.calls == 1


def test_errors_are_not_cached(tmp_path, snapshot):
    class Missing:
        calls = 0

        def fetch_snapshot(self, ref):
            self.calls += 1
            raise RepositoryNotFound("nope")

    inner = Missing()
    gateway = _cache(tmp_path, inner, Clock())

    with pytest.raises(RepositoryNotFound):
        gateway.fetch_snapshot(snapshot.ref)
    with pytest.raises(RepositoryNotFound):
        gateway.fetch_snapshot(snapshot.ref)

    assert inner.calls == 2
    assert not (tmp_path / "cache").exists() or not any((tmp_path / "cache").iterdir())


def test_corrupt_entry_is_treated_as_a_miss(tmp_path, snapshot):
    inner = CountingGateway(snapshot)
    clock = Clock()
    gateway = _cache(tmp_path, inner, clock)
    gateway.fetch_snapshot(snapshot.ref)

    for entry in (tmp_path / "cache").glob("*.json"):
        entry.write_text("{not json", encoding="utf-8")

    result = gateway.fetch_snapshot(snapshot.ref)

    assert inner.calls == 2
    assert result == snapshot


def test_entry_with_wrong_shape_is_treated_as_a_miss(tmp_path, snapshot):
    inner = CountingGateway(snapshot)
    clock = Clock()
    gateway = _cache(tmp_path, inner, clock)
    gateway.fetch_snapshot(snapshot.ref)

    for entry in (tmp_path / "cache").glob("*.json"):
        entry.write_text('{"cached_at": 1000000.0, "snapshot": {}}', encoding="utf-8")

    gateway.fetch_snapshot(snapshot.ref)
    assert inner.calls == 2


def test_cache_directory_is_created_on_demand(tmp_path, snapshot):
    cache_dir = tmp_path / "deep" / "nested" / "cache"
    gateway = CachingGateway(CountingGateway(snapshot), cache_dir=cache_dir, clock=Clock())

    gateway.fetch_snapshot(snapshot.ref)

    assert len(list(cache_dir.glob("*.json"))) == 1
