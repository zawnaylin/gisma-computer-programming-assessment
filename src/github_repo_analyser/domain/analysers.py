"""Analysers turn a RepoSnapshot into Findings. Each one is pure and easy to test.

To add an analyser: create a class with a ``name`` and an ``analyse`` method,
then add an instance to ``DEFAULT_ANALYSERS``.
"""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from github_repo_analyser.domain.models import Finding, RepoSnapshot

ACTIVE_WITHIN_DAYS = 180


class RepoAnalyser(Protocol):
    name: str

    def analyse(self, snapshot: RepoSnapshot, now: datetime) -> list[Finding]: ...


class PopularityAnalyser:
    name = "popularity"

    def analyse(self, snapshot: RepoSnapshot, now: datetime) -> list[Finding]:
        forks_per_star = round(snapshot.forks / snapshot.stars, 3) if snapshot.stars else None
        return [
            Finding(self.name, "stars", snapshot.stars),
            Finding(self.name, "forks", snapshot.forks),
            Finding(self.name, "open_issues", snapshot.open_issues),
            Finding(self.name, "forks_per_star", forks_per_star),
        ]


class FreshnessAnalyser:
    name = "freshness"

    def analyse(self, snapshot: RepoSnapshot, now: datetime) -> list[Finding]:
        days_since_push = (now - snapshot.pushed_at).days if snapshot.pushed_at else None
        is_active = days_since_push is not None and days_since_push <= ACTIVE_WITHIN_DAYS
        return [
            Finding(self.name, "age_days", (now - snapshot.created_at).days),
            Finding(self.name, "days_since_last_push", days_since_push),
            Finding(self.name, "is_active", is_active),
        ]


class LanguageAnalyser:
    name = "languages"

    def analyse(self, snapshot: RepoSnapshot, now: datetime) -> list[Finding]:
        languages = snapshot.languages
        total = sum(languages.values())
        primary = max(languages, key=languages.__getitem__) if languages else None

        findings = [
            Finding(self.name, "language_count", len(languages)),
            Finding(self.name, "primary_language", primary),
        ]
        for language, size in sorted(languages.items(), key=lambda item: item[1], reverse=True):
            share = round(size / total * 100, 1) if total else 0.0
            findings.append(Finding(self.name, f"share_pct.{language}", share))
        return findings


DEFAULT_ANALYSERS: tuple[RepoAnalyser, ...] = (
    PopularityAnalyser(),
    FreshnessAnalyser(),
    LanguageAnalyser(),
)
