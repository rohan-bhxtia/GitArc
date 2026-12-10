# clone.py gets a public GitHub repo onto disk so the agent can read its history.
# First run: git clone into config.clone_dir()/<owner>/<repo>.
# Later runs: git fetch + reset, so the copy follows the default branch.
# The API calls ensure_repo() before the graph starts; the graph then treats
# the clone like any local repo.

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

from gitarc import config, github

# A GitHub owner or repo name. Same characters GitHub allows; "." and ".." are
# blocked separately so a name can never walk out of the clone folder.
NAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")

# One lock per repo, so two requests for the same repo don't clone it twice.
_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


# What it is: our own error for a bad name or a failed clone.
# Why we need it: the API turns it into a clear "error" event for the user.
class CloneError(ValueError):
    pass


# 1. What it does: checks an owner and repo name look like real GitHub names.
# Why we need it: the names become a URL and a folder path, so nothing odd may get through.
def check_name(name: str, what: str) -> str:
    name = (name or "").strip()
    if not NAME_RE.fullmatch(name) or name in {".", ".."} or name.startswith("-"):
        raise CloneError(f"Invalid GitHub {what} name: {name!r}")
    return name.removesuffix(".git") if what == "repo" else name


# 2. What it does: where the clone of owner/repo lives on disk.
def repo_dir(owner: str, repo: str) -> Path:
    return config.clone_dir() / check_name(owner, "owner") / check_name(repo, "repo")


# 3. What it does: True if we already have a working clone of owner/repo.
def is_cloned(owner: str, repo: str) -> bool:
    return (repo_dir(owner, repo) / ".git").is_dir()


# 4. What it does: the URL git clones from. A function so tests can point it at a local repo.
def clone_url(owner: str, repo: str) -> str:
    return f"https://github.com/{owner}/{repo}.git"


# 5. What it does: asks GitHub how big the repo is, in MB, and whether it exists.
# Why we need it: refuse huge repos before spending minutes cloning them.
# How it works: GET /repos/{owner}/{repo} -> "size" is in KB. A 404 means missing or
# private, so stop. Any other GitHub problem (rate limit...) returns None and the
# clone's timeout still protects us.
def repo_size_mb(owner: str, repo: str) -> float | None:
    try:
        return github._get(f"/repos/{owner}/{repo}").get("size", 0) / 1024
    except github.GitHubError as e:
        if "Not found" in str(e):
            raise CloneError(f"GitHub repo {owner}/{repo} not found (or it is private)") from e
        return None


# 6. What it does: runs one git command with a time limit, never asking for a password.
# Why it is separate from gitops._run_raw: clone/fetch/reset write to disk, and gitops
# only allows read-only commands. This runner is only ever used inside the clone folder.
def _git(args: list[str], cwd: Path | None = None) -> None:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}   # private repo: fail fast, don't hang
    try:
        proc = subprocess.run(["git", *args], cwd=cwd, env=env, shell=False, capture_output=True,
                              text=True, timeout=config.CLONE_TIMEOUT_S, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired as e:
        raise CloneError(f"git {args[0]} timed out after {config.CLONE_TIMEOUT_S}s") from e
    if proc.returncode != 0:
        raise CloneError(f"git {args[0]} failed: {proc.stderr.strip()[:300]}")


# 7. What it does: makes sure owner/repo is on disk and up to date. Returns (path, how),
# where how is "cloned", "updated" or "cached" (update failed, using the old copy).
# How it works: check names -> lock this repo -> if there's a clone, fetch + reset it;
# otherwise check the size, clone into a temp folder and move it into place, so a
# failed or killed clone never leaves half a repo behind.
def ensure_repo(owner: str, repo: str) -> tuple[Path, str]:
    dest = repo_dir(owner, repo)
    owner, repo = dest.parent.name, dest.name
    with _locks_guard:
        lock = _locks.setdefault(str(dest), threading.Lock())
    with lock:
        if (dest / ".git").is_dir():
            try:
                _git(["fetch", "--quiet", "--no-tags", "origin"], cwd=dest)
                _git(["reset", "--quiet", "--hard", "FETCH_HEAD"], cwd=dest)
                return dest, "updated"
            except CloneError:
                return dest, "cached"   # offline or rate-limited: the old copy still works

        size = repo_size_mb(owner, repo)
        if size is not None and size > config.MAX_CLONE_MB:
            raise CloneError(f"{owner}/{repo} is {size:.0f} MB; the limit is {config.MAX_CLONE_MB} MB "
                             f"(GITARC_MAX_CLONE_MB)")
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(prefix=f".{repo}-", dir=dest.parent))
        try:
            _git(["clone", "--quiet", "--single-branch", "--no-tags", "--",
                  clone_url(owner, repo), str(tmp)])
            tmp.rename(dest)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        return dest, "cloned"
