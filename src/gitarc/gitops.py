from __future__ import annotations
import re
import subprocess
from pathlib import Path

from gitarc import config
from gitarc.schemas import CommitRef, GitHubRepo

#our own custon error 
#to classify other errors and git related errors
class GitOpsError(ValueError):
    """Invalid input or a failed git call. Message is safe to show users."""


SHA_RE = re.compile(r"^[0-9a-f]{7,40}$")

ALLOWED = {
    ("log",),
    ("show",),
    ("blame",),
    ("cat-file",),
    ("rev-parse",),
    ("remote", "get-url"),
    ("grep",),        # C3: find where a name is used (codeintel.find_usages)
}

_FIELD = "\x1f"   # separates fields inside one commit
_RECORD = "\x1e"  # separates commits


# --------------------------------------------------------------- validation

# checks SHA format
def check_sha(sha: str) -> str:
    sha = (sha or "").strip().lower()
    if not SHA_RE.fullmatch(sha):
        raise GitOpsError(f"Invalid commit SHA: {sha!r}")
    return sha


# checks that:
# 1. The project folder exists on your computer.
# 2. It is inside an allowed directory.
# 3. It is a valid Git repository.
def resolve_repo(repo: str | Path) -> Path:
    root = config.allowed_root()
    path = Path(repo).expanduser().resolve()
    clones = config.clone_dir()
    if path == clones or clones in path.parents:
        root = clones
    if path != root and root not in path.parents:
        raise GitOpsError(f"Repo path {path} is outside the allowed root {root}")
    if not path.is_dir():
        raise GitOpsError(f"Repo path {path} is not a directory")
    result = _run_raw(
        path,
        ["rev-parse", "--is-inside-work-tree"],
        check=False
    )
    if result.returncode != 0:
        raise GitOpsError(f"{path} is not a git repository")
    if result.stdout.strip() != "true":
        raise GitOpsError(f"{path} is not a git repository")
    repo_root = _run_raw(path, ["rev-parse", "--show-toplevel"])
    top = Path(repo_root.stdout.strip()).resolve()
    if top != root and root not in top.parents:
        raise GitOpsError(f"Repo top level {top} is outside the allowed root {root}") 
    return top


#checks a file is inside the repo, and returns its path from the repo's top folder.
def resolve_file(repo: Path, file: str) -> str:
    """Path relative to the repo; refuses anything outside it."""
    if not file or "\x00" in file:
        raise GitOpsError("Empty or invalid file path")
    if file.startswith("-"):
        raise GitOpsError(f"Invalid file path: {file!r}")
    
    full = (repo / file).resolve()  # resolve() follows symlinks and ".."
    if repo not in full.parents:
        raise GitOpsError(f"File {file!r} is outside the repository")
    if not full.is_file():
        raise GitOpsError(f"File {file!r} does not exist in the repository")
    return full.relative_to(repo).as_posix()


# counts the lines in a file.
def count_lines(repo: Path, rel_file: str) -> int:
    with open(repo / rel_file, "rb") as fh:
        return sum(1 for _ in fh)


# runs all the checks together: repo, file and line numbers.
def validate_target(repo: str | Path, file: str, start: int, end: int | None = None):
    repo_path = resolve_repo(repo)
    rel = resolve_file(repo_path, file)
    if end is None:
        end = start
    if start < 1:
        raise GitOpsError(f"Invalid line range {start}-{end}")
    if end < start:
        raise GitOpsError(f"Invalid line range {start}-{end}")
    total_lines = end - start + 1
    if total_lines > config.MAX_RANGE_LINES:
        raise GitOpsError(f"Range too large: max {config.MAX_RANGE_LINES} lines")
    file_lines = count_lines(repo_path, rel)
    if end > file_lines:
        raise GitOpsError(f"Line {end} is past the end of {rel} ({file_lines} lines)")
    return repo_path, rel, start, end


# ------------------------------------------------- the one place git runs

#checks a git command is on the ALLOWED list.
def _check_allowed(args: list[str]) -> None:
    if not args:
        raise GitOpsError("Empty git command")
    if (args[0],) in ALLOWED:
        return
    if len(args) > 1 and (args[0], args[1]) in ALLOWED:
        return
    raise GitOpsError(f"git subcommand not allowed: {args[0]!r}")


# actually runs git and returns the result.
def _run_raw(repo: Path, args: list[str], check: bool = True) -> subprocess.CompletedProcess:
    _check_allowed(args)
    cmd = ["git", "-c", "core.pager=cat", "-c", "color.ui=false",
           "--no-optional-locks", "-C", str(repo), *args]
    try:
        proc = subprocess.run(
            cmd,
            shell=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=config.SUBPROCESS_TIMEOUT_S,
            stdin=subprocess.DEVNULL, # dont wait git for user inout
        )
    except subprocess.TimeoutExpired as e:
        raise GitOpsError(f"git {args[0]} timed out after {config.SUBPROCESS_TIMEOUT_S}s") from e
    if check and proc.returncode != 0:
        raise GitOpsError(f"git {args[0]} failed: {proc.stderr.strip()[:300]}")
    return proc


# checks the repo, runs one allowed git command, and returns its text.
def run_git(repo: str | Path, args: list[str]) -> str:
    """Public entry point: validate the repo, then run an allow-listed command."""
    return _run_raw(resolve_repo(repo), args).stdout


# ---------------------------------------------------------------- operations

# cuts long text, and tells us whether it was cut.
# huge diffs cost too much to send to the AI.
def _truncate(text: str, max_lines: int) -> tuple[str, bool]:
    lines = text.splitlines()
    if len(lines) <= max_lines:
        return text, False
    kept = lines[:max_lines] + [f"... [truncated {len(lines) - max_lines} lines]"]
    return "\n".join(kept), True


# 10. What it does: finds the commits that changed the given lines, newest first.
# Why we need it: this is the heart of the tool. The whole story starts from this list.
# How it works: check input -> run git log on those lines -> split the text into commits.
def line_history(
        repo: str | Path, 
        file: str, 
        start: int, 
        end: int | None = None,
        max_commits: int = config.MAX_COMMITS,
        max_lines: int = config.MAX_DIFF_LINES ) -> list[CommitRef]:
    
    """Commits that touched lines start..end of file, newest first."""
    repo_path, rel, start, end = validate_target(repo, file, start, end)
    max_commits = int(max_commits)

    if max_commits > config.MAX_COMMITS:
        max_commits = config.MAX_COMMITS
    if max_commits < 1:
        max_commits = 1
    fmt = f"{_RECORD}%H{_FIELD}%an{_FIELD}%aI{_FIELD}%s{_FIELD}%b{_FIELD}"
    out = _run_raw(
        repo_path, 
        [
            "log", 
            f"-n{max_commits}", 
            f"--format={fmt}",
            f"-L{start},{end}:{rel}"
            ]
    ).stdout
    commits: list[CommitRef] = []

    records = out.split(_RECORD)

    for rec in records:
        if not rec.strip():
            continue
        parts = rec.split(_FIELD)
        if len(parts) < 6:
            continue
        sha = parts[0]
        author = parts[1]
        date = parts[2]
        subject = parts[3]
        body = parts[4]
        diff_text = _FIELD.join(parts[5:]).strip("\n")
        diff, truncated = _truncate(diff_text, max_lines)
        commit = CommitRef(
            sha=sha.strip(),
            author=author,
            date=date,
            subject=subject,
            body=body.strip(),
            diff=diff,
            diff_truncated=truncated
        )
        commits.append(commit)
    return commits


# same safety checks as resolve_file, but the file may be deleted by now.
# old commits often touch files that no longer exist.
def resolve_file_any_rev(repo: Path, file: str) -> str:
    """Like resolve_file, but the file may no longer exist today."""
    if not file or "\x00" in file or file.startswith("-"):
        raise GitOpsError(f"Invalid file path: {file!r}")
    full = (repo / file).resolve()
    if repo not in full.parents:
        raise GitOpsError(f"File {file!r} is outside the repository")
    return full.relative_to(repo).as_posix()


# 12. What it does: opens one commit and returns its message and code changes.
# Why we need it: the AI agent uses it to look closer at a commit.
# How it works: check input -> run git show -> cut it if too long -> return it with the full SHA.

def show_commit(repo: str | Path,
                sha: str, file: str | None = None,
                max_lines: int = config.MAX_DIFF_LINES) -> dict:
    repo_path = resolve_repo(repo)
    sha = check_sha(sha)

    args = [
        "show","--no-ext-diff","--stat","-p",
        "--format=commit %H%nAuthor: %an%nDate: %aI%n%n%B",
        sha
    ]

    if file:
        safe_file = resolve_file_any_rev(repo_path, file)
        args.extend(["--", safe_file])

    out = _run_raw(repo_path, args).stdout #executes whatever command is constructed 

    limit = int(max_lines)

    if limit < 1:
        limit = 1
    elif limit > 2000:
        limit = 2000
    text, truncated = _truncate(out, limit)
    full_sha_command = [
        "rev-parse",
        "--verify",
        "--quiet",
        f"{sha}^{{commit}}"
    ]
    full_sha = _run_raw(repo_path, full_sha_command).stdout.strip()
    return {
        "sha": full_sha,
        "text": text,
        "truncated": truncated
    }


# 13. What it does: answers yes or no: is this a real commit in this repo?
# Why we need it: the AI can make up SHAs, and this catches the fake ones.
def commit_exists(repo: str | Path, 
                  sha: str) -> bool:
    """Does this SHA name a real commit? (used by the citation verifier)"""
    try:
        sha = check_sha(sha)
    except GitOpsError:
        return False
    proc = _run_raw(
        resolve_repo(repo), 
        ["cat-file", "-e", 
        f"{sha}^{{commit}}"], 
        check=False)
    return proc.returncode == 0

# pattern to extract the GitHub owner and repository name from a GitHub URL.
_GH_RE = re.compile(r"github\.com[:/]+([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$")


# finds which GitHub repo this folder is linked to.
# we need the owner and repo name to fetch PRs and issues.
def github_remote(repo: str | Path) -> GitHubRepo | None:
    proc = _run_raw(
        resolve_repo(repo),
        ["remote", "get-url", "origin"],
        check=False
    )
    if proc.returncode != 0:
        return None
    remote_url = proc.stdout.strip()
    match = _GH_RE.search(remote_url)
    if not match:
        return None
    owner = match.group(1)
    repo_name = match.group(2)
    return GitHubRepo(owner=owner, repo=repo_name)
