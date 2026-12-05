import httpx
import pytest

from gitarc import github


def _mock_client(routes):
    def handler(req: httpx.Request):
        status, body = routes.get(req.url.path, (404, {}))
        return httpx.Response(status, json=body)
    return httpx.Client(base_url=github.API, transport=httpx.MockTransport(handler))


def test_fetch_pr_parses_and_truncates():
    c = _mock_client({"/repos/acme/toy/pulls/212": (200, {
        "title": "Fix race", "body": "Fixes #198\n" + "x" * 10000, "state": "closed",
        "merged_at": "2025-03-01T00:00:00Z", "merge_commit_sha": "a" * 40, "html_url": "u"})})
    pr = github.fetch_pr("acme", "toy", 212, client=c)
    assert pr["linked_issues"] == [198]
    assert pr["merged_at"] and "truncated" in pr["body"]


def test_fetch_issue_not_found_and_bad_names():
    c = _mock_client({})
    with pytest.raises(github.GitHubError, match="Not found"):
        github.fetch_issue("acme", "toy", 1, client=c)
    with pytest.raises(github.GitHubError):
        github.fetch_issue("../evil", "toy", 1, client=c)


def test_rate_limit_retries_once(monkeypatch):
    monkeypatch.setattr(github.time, "sleep", lambda s: None)  # don't actually wait
    calls = []
    def handler(req):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, headers={"retry-after": "1"})
        return httpx.Response(200, json={"title": "ok"})
    c = httpx.Client(base_url=github.API, transport=httpx.MockTransport(handler))
    assert github.fetch_issue("a", "b", 1, client=c)["title"] == "ok"
    assert len(calls) == 2
