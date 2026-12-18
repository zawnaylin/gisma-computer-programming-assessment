import json

import httpx

from github_repo_analyser.domain.models import RepoRef
from github_repo_analyser.infrastructure.github_gateway import COMMITS_PAGE_SIZE, GitHubGateway

REF = RepoRef("octocat", "Hello-World")


def _item(index: int, login: str | None = "octo") -> dict:
    return {
        "sha": f"{index:040x}",
        "commit": {
            "message": f"commit {index}",
            "author": {"name": "Octo Cat", "date": "2026-12-14T09:30:00Z"},
        },
        "author": {"login": login} if login else None,
    }


def _gateway(handler) -> GitHubGateway:
    client = httpx.Client(
        base_url="https://api.github.com", transport=httpx.MockTransport(handler)
    )
    return GitHubGateway(token="", client=client)


def test_fetch_commits_follows_pages_until_a_short_page():
    requests: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        page = int(request.url.params["page"])
        requests.append({"page": page, "per_page": request.url.params["per_page"]})
        count = COMMITS_PAGE_SIZE if page == 1 else 7
        start = (page - 1) * COMMITS_PAGE_SIZE
        return httpx.Response(200, json=[_item(start + i) for i in range(count)])

    commits = _gateway(handler).fetch_commits(REF, max_commits=500)

    assert len(commits) == COMMITS_PAGE_SIZE + 7
    assert [r["page"] for r in requests] == [1, 2]
    assert requests[0]["per_page"] == str(COMMITS_PAGE_SIZE)


def test_fetch_commits_stops_at_the_limit_and_truncates():
    def handler(request: httpx.Request) -> httpx.Response:
        page = int(request.url.params["page"])
        return httpx.Response(200, json=[_item((page - 1) * 100 + i) for i in range(100)])

    commits = _gateway(handler).fetch_commits(REF, max_commits=150)

    assert len(commits) == 150
    assert commits[-1].message == "commit 149"


def test_empty_repository_gives_no_commits():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(409, json={"message": "Git Repository is empty."})

    assert _gateway(handler).fetch_commits(REF, max_commits=50) == []


def test_missing_repository_raises_not_found():
    import pytest

    from github_repo_analyser.domain.errors import RepositoryNotFound

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"message": "Not Found"})

    with pytest.raises(RepositoryNotFound):
        _gateway(handler).fetch_commits(REF, max_commits=10)


def test_author_falls_back_to_login_then_unknown():
    def handler(request: httpx.Request) -> httpx.Response:
        no_name = _item(1, login="octo")
        no_name["commit"]["author"]["name"] = ""
        anonymous = _item(2, login=None)
        return httpx.Response(200, content=json.dumps([no_name, anonymous]))

    first, second = _gateway(handler).fetch_commits(REF, max_commits=2)

    assert first.author == "octo"
    assert second.author == "Octo Cat"
    assert first.authored_at.tzinfo is not None


def _repo_json(**overrides) -> dict:
    data = {
        "stargazers_count": 1,
        "forks_count": 2,
        "open_issues_count": 3,
        "default_branch": "main",
        "created_at": "2020-01-01T00:00:00Z",
        "pushed_at": "2026-01-01T00:00:00Z",
        "description": "demo",
    }
    data.update(overrides)
    return data


def test_renamed_repository_is_followed_to_its_new_location():
    from github_repo_analyser.infrastructure.github_gateway import GitHubGateway

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/repos/octocat/old-name":
            return httpx.Response(
                301, headers={"Location": "https://api.github.com/repos/octocat/Hello-World"}
            )
        if request.url.path == "/repos/octocat/Hello-World":
            return httpx.Response(200, json=_repo_json())
        return httpx.Response(200, json={"Python": 10})

    client = httpx.Client(
        base_url="https://api.github.com", transport=httpx.MockTransport(handler), follow_redirects=True
    )
    gateway = GitHubGateway(token="", client=client)
    snapshot = gateway.fetch_snapshot(RepoRef("octocat", "old-name"))

    assert snapshot.stars == 1


def test_html_body_with_200_status_raises_remote_service_error():
    import pytest

    from github_repo_analyser.domain.errors import RemoteServiceError

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>proxy login</html>", headers={"content-type": "text/html"})

    with pytest.raises(RemoteServiceError, match="not JSON"):
        _gateway(handler).fetch_commits(REF, max_commits=10)


def test_exhausted_rate_limit_raises_rate_limit_error_with_reset_time():
    from datetime import datetime, timezone

    import pytest

    from github_repo_analyser.domain.errors import RateLimitExceeded

    reset = int(datetime(2026, 12, 18, 12, 30, tzinfo=timezone.utc).timestamp())

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            403,
            json={"message": "API rate limit exceeded"},
            headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(reset)},
        )

    with pytest.raises(RateLimitExceeded, match="12:30 UTC") as info:
        _gateway(handler).fetch_commits(REF, max_commits=10)
    assert info.value.retry_at == datetime(2026, 12, 18, 12, 30, tzinfo=timezone.utc)


def test_plain_403_is_not_reported_as_rate_limit():
    import pytest

    from github_repo_analyser.domain.errors import RateLimitExceeded, RemoteServiceError

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"message": "Forbidden"})

    with pytest.raises(RemoteServiceError) as info:
        _gateway(handler).fetch_commits(REF, max_commits=10)
    assert not isinstance(info.value, RateLimitExceeded)


def test_snapshot_with_missing_fields_raises_remote_service_error():
    import pytest

    from github_repo_analyser.domain.errors import RemoteServiceError

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/languages"):
            return httpx.Response(200, json={})
        return httpx.Response(200, json={"message": "moved"})

    with pytest.raises(RemoteServiceError, match="unexpected repository data"):
        _gateway(handler).fetch_snapshot(REF)
