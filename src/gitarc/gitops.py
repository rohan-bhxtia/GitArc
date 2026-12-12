# Lets us write modern type hints without Python running them.
from __future__ import annotations

# re: check text patterns (like a commit SHA).
# subprocess: run git from Python.
# Path: work with file and folder paths safely.
import re
import subprocess
from pathlib import Path

# config: our limits (max commits, timeout, allowed folder).
# CommitRef, GitHubRepo: the shapes we return data in.
from gitarc import config
from gitarc.schemas import CommitRef, GitHubRepo


# What it is: our own error type for bad input or a failed git command.
# Why we need it: other code can catch it and show the user a clear message.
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

# 1. checks whether the format of SHA is right or not ( it doesnt go to git for that)
def check_sha(sha: str) -> str:
    sha = (sha or "").strip().lower()
    if not SHA_RE.fullmatch(sha):
        raise GitOpsError(f"Invalid commit SHA: {sha!r}")
    return sha


# 2. What it does: security block checks the repo folder is allowed or not.
# Why we need it: keeps the tool from reading folders it shouldn't.
# How it works: check the folder is allowed -> check it's a git repo -> find its top folder.
def resolve_repo(repo: str | Path) -> Path:
    """Must be inside the allowed root, and must be a git repo."""
    root = config.allowed_root()
    path = Path(repo).expanduser().resolve()
    # gitarc's own clone folder is always allowed, so GitHub clones work even
    # when GITARC_ALLOWED_ROOT points somewhere else.
    clones = config.clone_dir()
    if clones == path or clones in path.parents:
        root = clones
    if path != root and root not in path.parents:
        raise GitOpsError(f"Repo path {path} is outside the allowed root {root}")
    if not path.is_dir():
        raise GitOpsError(f"Repo path {path} is not a directory")
    out = _run_raw(path, ["rev-parse", "--is-inside-work-tree"], check=False)
    if out.returncode != 0 or out.stdout.strip() != "true":
        raise GitOpsError(f"{path} is not a git repository")
    top = Path(_run_raw(path, ["rev-parse", "--show-toplevel"]).stdout.strip()).resolve()
    if top != root and root not in top.parents:
        raise GitOpsError(f"Repo top level {top} is outside the allowed root {root}")
    return top


# 3. What it does: checks a file is inside the repo, and returns its path from the repo's top folder.
# Why we need it: blocks tricks like "../../secrets.txt".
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


# 4. What it does: counts the lines in a file.
# Why we need it: so we can refuse "line 500" when the file has only 100 lines.
def count_lines(repo: Path, rel_file: str) -> int:
    with open(repo / rel_file, "rb") as fh:
        return sum(1 for _ in fh)


# 5. What it does: runs all the checks together: repo, file and line numbers.
# Why we need it: bad input fails right away, before we spend any AI calls.
def validate_target(repo: str | Path, file: str, start: int, end: int | None = None):
    """Validate everything up front. Returns (repo_path, rel_file, start, end)."""
    repo_path = resolve_repo(repo)
    rel = resolve_file(repo_path, file)
    end = start if end is None else end
    if start < 1 or end < start:
        raise GitOpsError(f"Invalid line range {start}-{end}")
    if end - start + 1 > config.MAX_RANGE_LINES:
        raise GitOpsError(f"Range too large: max {config.MAX_RANGE_LINES} lines")
    n = count_lines(repo_path, rel)
    if end > n:
        raise GitOpsError(f"Line {end} is past the end of {rel} ({n} lines)")
    return repo_path, rel, start, end


# ------------------------------------------------- the one place git runs

# 6. What it does: checks a git command is on the ALLOWED list.
# Why we need it: it's the guard at the door. Not on the list, not allowed in.
def _check_allowed(args: list[str]) -> None:
    if not args:
        raise GitOpsError("Empty git command")
    if (args[0],) in ALLOWED:
        return
    if len(args) > 1 and (args[0], args[1]) in ALLOWED:
        return
    raise GitOpsError(f"git subcommand not allowed: {args[0]!r}")


# 7. What it does: actually runs git and returns the result.
# Why we need it: one shared runner, so the guard and timeout are never forgotten.
# check=True: raise an error if git fails. check=False: let the caller decide.
# How it works: ask the guard -> build the command -> run it with a time limit -> report any error.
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
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired as e:
        raise GitOpsError(f"git {args[0]} timed out after {config.SUBPROCESS_TIMEOUT_S}s") from e
    if check and proc.returncode != 0:
        raise GitOpsError(f"git {args[0]} failed: {proc.stderr.strip()[:300]}")
    return proc


# 8. What it does: checks the repo, runs one allowed git command, and returns its text.
# Why we need it: the version other files can use, since _run_raw doesn't check the repo.
def run_git(repo: str | Path, args: list[str]) -> str:
    """Public entry point: validate the repo, then run an allow-listed command."""
    return _run_raw(resolve_repo(repo), args).stdout


# ---------------------------------------------------------------- operations

# 9. What it does: cuts long text, and tells us whether it was cut.
# Why we need it: huge diffs cost too much to send to the AI.
def _truncate(text: str, max_lines: int) -> tuple[str, bool]:
    lines = text.splitlines()
    if len(lines) <= max_lines:
        return text, False
    kept = lines[:max_lines] + [f"... [truncated {len(lines) - max_lines} lines]"]
    return "\n".join(kept), True


# 10. What it does: finds the commits that changed the given lines, newest first.
# Why we need it: this is the heart of the tool. The whole story starts from this list.
# How it works: check input -> run git log on those lines -> split the text into commits.
def line_history(repo: str | Path, file: str, start: int, end: int | None = None,
                 max_commits: int = config.MAX_COMMITS,
                 max_lines: int = config.MAX_DIFF_LINES) -> list[CommitRef]:
    """Commits that touched lines start..end of file, newest first."""
    repo_path, rel, start, end = validate_target(repo, file, start, end)
    max_commits = max(1, min(int(max_commits), config.MAX_COMMITS))
    fmt = _RECORD + _FIELD.join(["%H", "%an", "%aI", "%s", "%b"]) + _FIELD
    out = _run_raw(repo_path, ["log", f"-n{max_commits}", f"--format={fmt}",
                               f"-L{start},{end}:{rel}"]).stdout
    commits: list[CommitRef] = []
    for rec in out.split(_RECORD):
        if not rec.strip():
            continue
        parts = rec.split(_FIELD)
        if len(parts) < 6:
            continue
        sha, author, date, subject, body = parts[:5]
        diff, truncated = _truncate(_FIELD.join(parts[5:]).strip("\n"), max_lines)
        commits.append(CommitRef(sha=sha.strip(), author=author, date=date, subject=subject,
                                 body=body.strip(), diff=diff, diff_truncated=truncated))
    return commits


# 11. What it does: same safety checks as resolve_file, but the file may be deleted by now.
# Why we need it: old commits often touch files that no longer exist.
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
def show_commit(repo: str | Path, sha: str, file: str | None = None,
                max_lines: int = config.MAX_DIFF_LINES) -> dict:
    """Commit metadata + message + truncated diff (optionally one file only)."""
    repo_path = resolve_repo(repo)
    sha = check_sha(sha)
    args = ["show", "--no-ext-diff", "--stat", "-p",
            "--format=commit %H%nAuthor: %an%nDate: %aI%n%n%B", sha]
    if file:
        args += ["--", resolve_file_any_rev(repo_path, file)]
    out = _run_raw(repo_path, args).stdout
    text, truncated = _truncate(out, max(1, min(int(max_lines), 2000)))
    full_sha = _run_raw(repo_path, ["rev-parse", "--verify", "--quiet",
                                    f"{sha}^{{commit}}"]).stdout.strip()
    return {"sha": full_sha, "text": text, "truncated": truncated}


# 13. What it does: answers yes or no: is this a real commit in this repo?
# Why we need it: the AI can make up SHAs, and this catches the fake ones.
def commit_exists(repo: str | Path, sha: str) -> bool:
    """Does this SHA name a real commit? (used by the citation verifier)"""
    try:
        sha = check_sha(sha)
    except GitOpsError:
        return False
    proc = _run_raw(resolve_repo(repo), ["cat-file", "-e", f"{sha}^{{commit}}"], check=False)
    return proc.returncode == 0


_GH_RE = re.compile(r"github\.com[:/]+([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$")


# 14. What it does: finds which GitHub repo this folder is linked to.
# Why we need it: we need the owner and repo name to fetch PRs and issues.
def github_remote(repo: str | Path) -> GitHubRepo | None:
    """owner/repo from `origin`, if it is a GitHub remote."""
    proc = _run_raw(resolve_repo(repo), ["remote", "get-url", "origin"], check=False)
    if proc.returncode != 0:
        return None
    m = _GH_RE.search(proc.stdout.strip())
    return GitHubRepo(owner=m.group(1), repo=m.group(2)) if m else None
