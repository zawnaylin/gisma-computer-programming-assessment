"""Use case: fetch a repository's recent commit history for analysis."""

from __future__ import annotations

from dataclasses import dataclass

from github_repo_analyser.application.ports import HistoryGateway
from github_repo_analyser.domain.models import Commit, RepoRef

DEFAULT_MAX_COMMITS = 300


@dataclass(frozen=True, slots=True)
class CommitHistory:
    ref: RepoRef
    commits: tuple[Commit, ...]  # newest first, as GitHub returns them
    limit: int

    @property
    def reached_limit(self) -> bool:
        """True when there may be older commits that were not fetched."""
        return len(self.commits) >= self.limit


class FetchCommitHistory:
    def __init__(self, gateway: HistoryGateway) -> None:
        self._gateway = gateway

    def run(self, ref: RepoRef, max_commits: int = DEFAULT_MAX_COMMITS) -> CommitHistory:
        commits = tuple(self._gateway.fetch_commits(ref, max_commits))
        return CommitHistory(ref=ref, commits=commits, limit=max_commits)
