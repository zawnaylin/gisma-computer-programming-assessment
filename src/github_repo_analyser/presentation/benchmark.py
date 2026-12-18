"""Presentation layer: benchmark CLI that compares cached and uncached snapshot fetches.

Three scenarios are timed for the same repository:

* ``no cache``: every run calls the GitHub API.
* ``cache miss``: each run starts with an empty cache, so it calls the API and writes the result.
* ``cache hit``: the snapshot is already cached, so runs are read from disk.

The cache covers the repository snapshot only, so commit history is not part of the benchmark.
Cache files go to a temporary directory; your real cache is not touched.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from github_repo_analyser.application.ports import RepositoryGateway
from github_repo_analyser.domain.errors import RemoteServiceError, RepositoryNotFound
from github_repo_analyser.domain.models import RepoRef
from github_repo_analyser.infrastructure.github_gateway import GitHubGateway
from github_repo_analyser.infrastructure.snapshot_cache import CachingGateway

DEFAULT_RUNS = 5


@dataclass(frozen=True, slots=True)
class Scenario:
    name: str
    seconds: tuple[float, ...]  # one entry per timed run, in order

    @property
    def runs(self) -> int:
        return len(self.seconds)

    @property
    def median(self) -> float:
        return statistics.median(self.seconds)

    @property
    def mean(self) -> float:
        return statistics.fmean(self.seconds)

    @property
    def minimum(self) -> float:
        return min(self.seconds)

    @property
    def maximum(self) -> float:
        return max(self.seconds)


def _timed(fn: Callable[[], object], clock: Callable[[], float]) -> float:
    start = clock()
    fn()
    return clock() - start


def run_benchmark(
    ref: RepoRef,
    *,
    token: str | None,
    runs: int,
    clock: Callable[[], float] = time.perf_counter,
    make_github: Callable[[str | None], RepositoryGateway] = lambda token: GitHubGateway(token=token),
) -> list[Scenario]:
    """Time the three scenarios. Raises the same errors as a normal fetch would."""
    github = make_github(token)

    no_cache = tuple(_timed(lambda: github.fetch_snapshot(ref), clock) for _ in range(runs))

    miss: list[float] = []
    for _ in range(runs):
        with tempfile.TemporaryDirectory() as cache_dir:
            cached = CachingGateway(github, cache_dir=Path(cache_dir))
            miss.append(_timed(lambda: cached.fetch_snapshot(ref), clock))

    with tempfile.TemporaryDirectory() as cache_dir:
        cached = CachingGateway(github, cache_dir=Path(cache_dir))
        cached.fetch_snapshot(ref)  # prime the cache; this run is not timed
        hit = tuple(_timed(lambda: cached.fetch_snapshot(ref), clock) for _ in range(runs))

    return [
        Scenario("no cache", no_cache),
        Scenario("cache miss", tuple(miss)),
        Scenario("cache hit", hit),
    ]


def format_table(ref: RepoRef, scenarios: list[Scenario]) -> str:
    def ms(seconds: float) -> str:
        return f"{seconds * 1000:,.1f} ms"

    header = f"{'scenario':<12} {'runs':>4} {'min':>12} {'median':>12} {'mean':>12} {'max':>12}"
    lines = [f"Snapshot fetch benchmark for {ref.full_name}", "", header, "-" * len(header)]
    for s in scenarios:
        lines.append(
            f"{s.name:<12} {s.runs:>4} {ms(s.minimum):>12} {ms(s.median):>12} "
            f"{ms(s.mean):>12} {ms(s.maximum):>12}"
        )

    no_cache, hit = scenarios[0], scenarios[2]
    speedup = no_cache.median / max(hit.median, 1e-9)
    lines += [
        "",
        f"Cache hit is {speedup:,.0f}x faster than no cache (median).",
    ]
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="github-repo-analyser-bench",
        description="Compare the time to fetch a repository snapshot with and without the cache.",
    )
    parser.add_argument("repo", help="'owner/name' or a GitHub URL")
    parser.add_argument("--token", help="GitHub token (defaults to the GITHUB_TOKEN env var)")
    parser.add_argument(
        "--runs",
        type=int,
        default=DEFAULT_RUNS,
        metavar="N",
        help=f"timed runs per scenario (default: {DEFAULT_RUNS}; each run costs API requests)",
    )
    parser.add_argument(
        "--json", type=Path, metavar="PATH", help="also write the raw timings to PATH as JSON"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        ref = RepoRef.parse(args.repo)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.runs < 1:
        parser.error("--runs must be at least 1")

    try:
        scenarios = run_benchmark(ref, token=args.token, runs=args.runs)
    except (RepositoryNotFound, RemoteServiceError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(format_table(ref, scenarios))
    if args.json is not None:
        data = {
            "repo": ref.full_name,
            "runs": args.runs,
            "scenarios": [
                {"name": s.name, "seconds": list(s.seconds), "median": s.median}
                for s in scenarios
            ],
        }
        args.json.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        print(f"\nRaw timings written to {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
