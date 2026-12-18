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
