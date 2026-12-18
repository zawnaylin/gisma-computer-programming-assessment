"""Use case: analyse one repository."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import datetime, timezone

from github_repo_analyser.application.ports import RepositoryGateway
from github_repo_analyser.domain.analysers import DEFAULT_ANALYSERS, RepoAnalyser
from github_repo_analyser.domain.models import AnalysisReport, RepoRef


class AnalyseRepository:
    def __init__(
        self,
        gateway: RepositoryGateway,
        analysers: Sequence[RepoAnalyser] = DEFAULT_ANALYSERS,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self._gateway = gateway
        self._analysers = tuple(analysers)
        self._clock = clock

    def run(self, ref: RepoRef) -> AnalysisReport:
        snapshot = self._gateway.fetch_snapshot(ref)
        now = self._clock()
        findings = tuple(
            finding for analyser in self._analysers for finding in analyser.analyse(snapshot, now)
        )
        return AnalysisReport(ref=ref, findings=findings)
