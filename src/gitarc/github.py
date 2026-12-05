# github.py acts as a bridge between GitHub and GitArc, retrieving PR and 
# Issue information and converting it into clean Python dictionaries that the rest of 
# GitArc can use.

# Lets us write modern type hints without Python running them.
from __future__ import annotations

# re: check text patterns (like owner/repo names and "#123" links).
# time: wait a little before retrying when GitHub says "slow down".
import re
import time

# httpx: talk to the GitHub API over the internet.
# config: our settings (GitHub token, timeout, max body size).
import httpx
from pydantic import ValidationError

from gitarc import config
from gitarc.schemas import GitHubRef

# The base address for every GitHub API call.
API = "https://api.github.com"
# Finds issue links in text, like "fixes #12", "closes #7", or just "#3".
_LINKED_RE = re.compile(r"(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#(\d+)|#(\d+)", re.IGNORECASE)


# What it is: our own error type for bad input or a failed GitHub call.
# Why we need it: other code can catch it and show the user a clear message.
class GitHubError(RuntimeError):
    pass


# --------------------------------------------------------------- validation

# 1. What it does: checks the owner, repo name and PR/issue number look valid.
# Why we need it: stops weird input (like "../" or "-5") from ending up in the URL.
# How it works: build a GitHubRef (pydantic checks the names and number >= 1) -> turn a ValidationError into GitHubError.
def _check(owner: str, repo: str, number: int) -> int:
    try:
        return GitHubRef(owner=owner, repo=repo, number=number).number
    except ValidationError as e:
        raise GitHubError("Invalid owner/repo/number") from e


# 2. What it does: cuts long text and adds a note saying how much was cut.
# Why we need it: huge PR/issue descriptions cost too much to send to the AI.
def _truncate(text: str | None, limit: int = config.MAX_BODY_CHARS) -> str:
    text = text or ""  # treat a missing body as empty text
    return text if len(text) <= limit else text[:limit] + f"\n... [truncated {len(text) - limit} chars]"


# ------------------------------------------- the one place GitHub is called

# 3. What it does: sends one GET request to GitHub and returns the JSON answer.
# Why we need it: one shared caller, so headers, token, timeout and error handling are never forgotten.
# How it works: build headers -> add token if we have one -> make the request
#               -> if rate-limited, wait and try once more -> turn bad status codes into GitHubError.
def _get(path: str, client: httpx.Client | None = None) -> dict:
    # Headers GitHub expects: JSON format, API version, and who is calling.
    headers = {"Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28",
               "User-Agent": "gitarc"}
    # With a token we get higher rate limits and can read private repos.
    if config.GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {config.GITHUB_TOKEN}"
    own = client is None  # tests pass in a fake client
    # If no client was given, make our own (and remember to close it later).
    client = client or httpx.Client(base_url=API, timeout=config.HTTP_TIMEOUT_S)
    try:
        # Try at most twice: the first try, plus one retry if rate-limited.
        for attempt in range(2):
            try:
                r = client.get(path, headers=headers)
            except httpx.HTTPError as e:
                # Network problem (timeout, no connection, etc.).
                raise GitHubError(f"GitHub request failed: {type(e).__name__}") from e
            # 403/429 = "too many requests". Wait (max 5s) then retry once.
            if r.status_code in (403, 429) and attempt == 0:
                time.sleep(min(float(r.headers.get("retry-after", 2) or 2), 5.0))
                continue
            if r.status_code == 404:
                raise GitHubError("Not found")
            if r.status_code >= 400:
                raise GitHubError(f"GitHub returned HTTP {r.status_code}")
            return r.json()
        # Still rate-limited after the retry: give up.
        raise GitHubError("GitHub rate limit hit")
    finally:
        # Only close the client if we created it here.
        if own:
            client.close()


# ---------------------------------------------------------------- operations

# 4. What it does: finds every issue number mentioned in some text, sorted, no repeats.
# Why we need it: a PR often says "fixes #12", which tells us WHY the change was made.
# How it works: find all matches -> take whichever group matched -> turn into ints -> remove repeats -> sort.
def linked_issues(text: str) -> list[int]:
    return sorted({int(a or b) for a, b in _LINKED_RE.findall(text or "")})


# 5. What it does: fetches one Pull Request and returns only the fields we care about.
# Why we need it: a PR explains a commit: its title, description and linked issues.
# How it works: check input -> call GitHub -> cut long body -> pick fields -> find linked issues.
def fetch_pr(owner: str, repo: str, number: int, client: httpx.Client | None = None) -> dict:
    n = _check(owner, repo, number)
    d = _get(f"/repos/{owner}/{repo}/pulls/{n}", client)
    body = d.get("body") or ""
    return {
        "number": n,
        "title": d.get("title", ""),
        "body": _truncate(body),
        "state": d.get("state"),
        "merged_at": d.get("merged_at"),
        "merge_commit_sha": d.get("merge_commit_sha"),
        "url": d.get("html_url"),
        # Skip the PR's own number, in case its body mentions itself.
        "linked_issues": [i for i in linked_issues(body) if i != n],
    }


# 6. What it does: fetches one Issue and returns only the fields we care about.
# Why we need it: issues describe the bug or feature request behind a change.
# How it works: check input -> call GitHub -> cut long body -> pick fields.
def fetch_issue(owner: str, repo: str, number: int, client: httpx.Client | None = None) -> dict:
    n = _check(owner, repo, number)
    d = _get(f"/repos/{owner}/{repo}/issues/{n}", client)
    return {
        "number": n,
        "title": d.get("title", ""),
        "body": _truncate(d.get("body")),
        "state": d.get("state"),
        # GitHub treats PRs as issues too; this flag tells us if it's really a PR.
        "is_pull_request": "pull_request" in d,
        "url": d.get("html_url"),
    }
