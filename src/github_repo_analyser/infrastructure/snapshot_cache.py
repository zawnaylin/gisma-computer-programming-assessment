"""Adapter: a read-through cache for repository snapshots, stored as JSON files on disk.

``CachingGateway`` wraps any ``RepositoryGateway``. A snapshot fetched less than
``ttl_seconds`` ago is served from disk; otherwise the wrapped gateway is called and
the result is stored. Errors from the wrapped gateway (e.g. repository not found) are
never cached. Caching is best-effort: unreadable or corrupt entries count as misses,
and failures to write are ignored.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from github_repo_analyser.application.ports import RepositoryGateway
from github_repo_analyser.domain.models import RepoRef, RepoSnapshot

DEFAULT_TTL_SECONDS = 60 * 60


def default_cache_dir() -> Path:
    return Path.home() / ".cache" / "github-repo-analyser"


class CachingGateway:
    def __init__(
            self,
            inner: RepositoryGateway,
            cache_dir: Path,
            ttl_seconds: float = DEFAULT_TTL_SECONDS,
            clock: Callable[[], float] = time.time,
    ) -> None:
        self._inner = inner
        self._dir = Path(cache_dir)
        self._ttl = ttl_seconds
        self._clock = clock

    def fetch_snapshot(self, ref: RepoRef) -> RepoSnapshot:
        path = self._path_for(ref)
        cached = self._read(path, ref)
        if cached is not None:
            return cached

        snapshot = self._inner.fetch_snapshot(ref)
        self._write(path, snapshot)
        return snapshot

    def _path_for(self, ref: RepoRef) -> Path:
        # GitHub names are case-insensitive, so the key is lowercased. Hashing keeps
        # the filename safe whatever the owner or repository name contains.
        key = hashlib.sha256(ref.full_name.lower().encode("utf-8")).hexdigest()
        return self._dir / f"{key}.json"

    def _read(self, path: Path, ref: RepoRef) -> RepoSnapshot | None:
        try:
            entry = json.loads(path.read_text(encoding="utf-8"))
            if self._clock() - entry["cached_at"] > self._ttl:
                return None
            return _snapshot_from_dict(ref, entry["snapshot"])
        except FileNotFoundError:
            return None
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _write(self, path: Path, snapshot: RepoSnapshot) -> None:
        entry = {"cached_at": self._clock(), "snapshot": _snapshot_to_dict(snapshot)}
        tmp_name: str | None = None
        try:
            self._dir.mkdir(parents=True, exist_ok=True)
            # Write to a temporary file and rename it, so a crash never leaves a
            # half-written entry behind.
            fd, tmp_name = tempfile.mkstemp(dir=self._dir, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(entry, handle)
            os.replace(tmp_name, path)
        except OSError:
            if tmp_name is not None and os.path.exists(tmp_name):
                os.unlink(tmp_name)


def _snapshot_to_dict(snapshot: RepoSnapshot) -> dict[str, Any]:
    return {
        "description": snapshot.description,
        "stars": snapshot.stars,
        "forks": snapshot.forks,
        "open_issues": snapshot.open_issues,
        "default_branch": snapshot.default_branch,
        "created_at": snapshot.created_at.isoformat(),
        "pushed_at": snapshot.pushed_at.isoformat() if snapshot.pushed_at else None,
        "languages": snapshot.languages,
    }


def _snapshot_from_dict(ref: RepoRef, data: dict[str, Any]) -> RepoSnapshot:
    return RepoSnapshot(
        ref=ref,
        description=data["description"],
        stars=int(data["stars"]),
        forks=int(data["forks"]),
        open_issues=int(data["open_issues"]),
        default_branch=str(data["default_branch"]),
        created_at=datetime.fromisoformat(data["created_at"]),
        pushed_at=datetime.fromisoformat(data["pushed_at"]) if data["pushed_at"] else None,
        languages={str(k): int(v) for k, v in data["languages"].items()},
    )
