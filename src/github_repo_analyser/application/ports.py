"""Interfaces the application needs from the outside world. Adapters implement these."""

from __future__ import annotations

from typing import Protocol

from github_repo_analyser.domain.models import Commit, RepoRef, RepoSnapshot


class RepositoryGateway(Protocol):
    def fetch_snapshot(self, ref: RepoRef) -> RepoSnapshot: ...


class HistoryGateway(Protocol):
    def fetch_commits(self, ref: RepoRef, max_commits: int) -> list[Commit]: ...
