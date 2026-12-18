"""Adapter: fetches repository facts from the GitHub REST API."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any

import httpx

from github_repo_analyser.domain.errors import (
    RateLimitExceeded,
    RemoteServiceError,
    RepositoryNotFound,
)
from github_repo_analyser.domain.models import Commit, RepoRef, RepoSnapshot

API_BASE_URL = "https://api.github.com"
COMMITS_PAGE_SIZE = 100  # GitHub's maximum per page


class GitHubGateway:
    def __init__(self, token: str | None = None, client: httpx.Client | None = None) -> None:
        token = token or os.environ.get("GITHUB_TOKEN")
        self._authenticated = bool(token)
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "github-repo-analyser",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        # Renamed or transferred repositories answer with a 301; follow it to the new location.
        self._client = client or httpx.Client(
            base_url=API_BASE_URL, headers=headers, timeout=10.0, follow_redirects=True
        )

    def fetch_snapshot(self, ref: RepoRef) -> RepoSnapshot:
        repo = self._get_json(f"/repos/{ref.owner}/{ref.name}", ref)
        languages = self._get_json(f"/repos/{ref.owner}/{ref.name}/languages", ref)
        try:
            return RepoSnapshot(
                ref=ref,
                description=repo.get("description"),
                stars=repo["stargazers_count"],
                forks=repo["forks_count"],
                open_issues=repo["open_issues_count"],
                default_branch=repo["default_branch"],
                created_at=_parse_timestamp(repo["created_at"]),
                pushed_at=_parse_timestamp(repo["pushed_at"]) if repo.get("pushed_at") else None,
                languages=dict(languages),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise RemoteServiceError(f"unexpected repository data from GitHub: {exc!r}") from exc

    def fetch_commits(self, ref: RepoRef, max_commits: int) -> list[Commit]:
        commits: list[Commit] = []
        page = 1
        while len(commits) < max_commits:
            batch = self._get_json(
                f"/repos/{ref.owner}/{ref.name}/commits",
                ref,
                params={"per_page": COMMITS_PAGE_SIZE, "page": page},
                ok_statuses=(409,),  # 409: the repository is empty and has no commits
            )
            if not batch:
                break
            try:
                commits.extend(_parse_commit(item) for item in batch)
            except (KeyError, TypeError, ValueError) as exc:
                raise RemoteServiceError(f"unexpected commit data from GitHub: {exc!r}") from exc
            if len(batch) < COMMITS_PAGE_SIZE:
                break
            page += 1
        return commits[:max_commits]

    def _get_json(
        self,
        path: str,
        ref: RepoRef,
        params: dict[str, int] | None = None,
        ok_statuses: tuple[int, ...] = (),
    ) -> Any:
        try:
            response = self._client.get(path, params=params)
        except httpx.HTTPError as exc:
            raise RemoteServiceError(f"Could not reach GitHub: {exc}") from exc

        if response.status_code in ok_statuses:
            return []
        if response.status_code == 404:
            raise RepositoryNotFound(f"Repository not found: {ref.full_name}")
        if _is_rate_limited(response):
            raise _rate_limit_error(response, authenticated=self._authenticated)
        if response.status_code >= 400:
            raise RemoteServiceError(
                f"GitHub returned {response.status_code} for {path}: {response.text[:200]}"
            )
        try:
            return response.json()
        except ValueError as exc:  # e.g. an HTML page from a proxy, sent with a 200 status
            raise RemoteServiceError(
                f"GitHub returned a response that is not JSON for {path} "
                f"(status {response.status_code}, content type "
                f"{response.headers.get('content-type', 'unknown')})"
            ) from exc


def _is_rate_limited(response: httpx.Response) -> bool:
    if response.status_code not in (403, 429):
        return False
    return response.headers.get("x-ratelimit-remaining") == "0" or "retry-after" in response.headers


def _rate_limit_error(response: httpx.Response, authenticated: bool) -> RateLimitExceeded:
    reset = response.headers.get("x-ratelimit-reset")
    retry_after = response.headers.get("retry-after")
    if reset and reset.isdigit():
        retry_at = datetime.fromtimestamp(int(reset), tz=timezone.utc)
        when = f"try again after {retry_at:%H:%M} UTC"
    elif retry_after and retry_after.isdigit():
        retry_at = None
        when = f"wait {retry_after} seconds before retrying"
    else:
        retry_at = None
        when = "try again later"
    hint = "" if authenticated else " Pass --token or set GITHUB_TOKEN for a higher limit."
    return RateLimitExceeded(f"GitHub API rate limit reached; {when}.{hint}", retry_at=retry_at)


def _parse_commit(item: dict[str, Any]) -> Commit:
    commit = item["commit"]
    git_author = commit["author"]
    login = (item.get("author") or {}).get("login")
    return Commit(
        sha=item["sha"],
        message=commit["message"],
        author=git_author.get("name") or login or "unknown",
        authored_at=_parse_timestamp(git_author["date"]),
    )


def _parse_timestamp(value: str) -> datetime:
    # GitHub uses ISO 8601 with a trailing "Z", which fromisoformat accepts from 3.11+.
    return datetime.fromisoformat(value)
