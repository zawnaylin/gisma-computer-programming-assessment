"""Core value objects. Plain Python: no HTTP, no GUI, no I/O."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

Value = int | float | str | bool | None


@dataclass(frozen=True, slots=True)
class RepoRef:
    """Identifies a repository, e.g. ``octocat/Hello-World``."""

    owner: str
    name: str

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.name}"

    @classmethod
    def parse(cls, value: str) -> RepoRef:
        """Accept ``owner/name``, ``https://github.com/owner/name`` or ``...name.git``."""
        cleaned = value.strip().removeprefix("https://github.com/").strip("/")
        cleaned = cleaned.removesuffix(".git")
        parts = cleaned.split("/")
        if len(parts) != 2 or not all(parts):
            raise ValueError(f"Expected 'owner/name' or a GitHub URL, got {value!r}")
        return cls(owner=parts[0], name=parts[1])


@dataclass(frozen=True, slots=True)
class RepoSnapshot:
    """Raw facts about a repository at one point in time."""

    ref: RepoRef
    description: str | None
    stars: int
    forks: int
    open_issues: int
    default_branch: str
    created_at: datetime
    pushed_at: datetime | None
    languages: dict[str, int] = field(default_factory=dict)  # language -> bytes of code


@dataclass(frozen=True, slots=True)
class Finding:
    """One measured value produced by an analyser."""

    analyser: str
    metric: str
    value: Value


@dataclass(frozen=True, slots=True)
class Commit:
    """One commit from a repository's history."""

    sha: str
    message: str
    author: str  # display name as recorded by git (falls back to the GitHub login)
    authored_at: datetime


@dataclass(frozen=True, slots=True)
class AnalysisReport:
    ref: RepoRef
    findings: tuple[Finding, ...]

    def by_analyser(self) -> dict[str, list[Finding]]:
        grouped: dict[str, list[Finding]] = {}
        for finding in self.findings:
            grouped.setdefault(finding.analyser, []).append(finding)
        return grouped
