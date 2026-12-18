"""Presentation layer: command-line interface. Also the composition root."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from github_repo_analyser.application.analyse_history import DEFAULT_MAX_COMMITS, FetchCommitHistory
from github_repo_analyser.application.analyse_repository import AnalyseRepository
from github_repo_analyser.application.ports import RepositoryGateway
from github_repo_analyser.domain.errors import RemoteServiceError, RepositoryNotFound
from github_repo_analyser.domain.history import compile_filter
from github_repo_analyser.domain.models import RepoRef
from github_repo_analyser.infrastructure.github_gateway import GitHubGateway
from github_repo_analyser.infrastructure.snapshot_cache import (
    DEFAULT_TTL_SECONDS,
    CachingGateway,
    default_cache_dir,
)
from github_repo_analyser.presentation.report import (
    json_report,
    markdown_report,
    render_history,
    render_repository,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="github-repo-analyser",
        description="Analyse a GitHub repository.",
    )
    parser.add_argument("repo", help="'owner/name' or a GitHub URL")
    parser.add_argument("--token", help="GitHub token (defaults to the GITHUB_TOKEN env var)")
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="always fetch from GitHub; do not read or write the cache",
    )
    parser.add_argument(
        "--cache-ttl",
        type=float,
        default=DEFAULT_TTL_SECONDS,
        metavar="SECONDS",
        help=f"how long a cached snapshot stays fresh (default: {DEFAULT_TTL_SECONDS:g})",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        metavar="PATH",
        help="where cached snapshots are stored (default: ~/.cache/github-repo-analyser)",
    )
    parser.add_argument(
        "--history",
        action="store_true",
        help="also analyse commit history and contributors",
    )
    parser.add_argument(
        "--max-commits",
        type=int,
        default=DEFAULT_MAX_COMMITS,
        metavar="N",
        help=f"most recent commits to fetch with --history (default: {DEFAULT_MAX_COMMITS})",
    )
    parser.add_argument(
        "--grep",
        metavar="REGEX",
        help="only count commits whose message matches REGEX (case-insensitive; needs --history)",
    )
    parser.add_argument(
        "--report",
        type=Path,
        metavar="PATH",
        help="write a report to PATH: Markdown, or JSON if PATH ends in .json",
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

    if args.cache_ttl < 0:
        parser.error("--cache-ttl must be zero or positive")
    if args.max_commits < 1:
        parser.error("--max-commits must be at least 1")
    if args.grep and not args.history:
        parser.error("--grep needs --history")
    try:
        pattern = compile_filter(args.grep)
    except re.error as exc:
        parser.error(f"invalid --grep regex: {exc}")

    github = GitHubGateway(token=args.token)
    snapshots: RepositoryGateway = github
    if not args.no_cache:
        snapshots = CachingGateway(
            github,
            cache_dir=args.cache_dir or default_cache_dir(),
            ttl_seconds=args.cache_ttl,
        )

    try:
        report = AnalyseRepository(snapshots).run(ref)
        history = FetchCommitHistory(github).run(ref, args.max_commits) if args.history else None
    except RepositoryNotFound as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except RemoteServiceError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(render_repository(report))
    if history is not None:
        print(render_history(history, pattern))

    if args.report is not None:
        if args.report.suffix.lower() == ".json":
            text = json_report(report, history, pattern)
        else:
            text = markdown_report(report, history, pattern)
        try:
            args.report.write_text(text + "\n", encoding="utf-8")
        except OSError as exc:
            print(f"error: could not write report: {exc}", file=sys.stderr)
            return 1
        print(f"\nReport written to {args.report}")
    return 0
