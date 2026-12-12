"""my local git investigator"""

import pytest

from gitarc import gitops
from gitarc.gitops import GitOpsError


def test_line_history_returns_commits_newest_first(toy_repo):
    commits = gitops.line_history(toy_repo, "app.py", 4)
    assert [c.subject for c in commits] == [
        "Increase refresh delay for slow networks (#301)",
        "Fix token refresh race (#212)",
        "Initial commit",
    ]
    assert "Fixes #198" in commits[1].body
    assert "time.sleep(0.3)" in commits[1].diff
    assert len(commits[0].sha) == 40


def test_line_history_caps_commits(toy_repo):
    assert len(gitops.line_history(toy_repo, "app.py", 4, max_commits=2)) == 2
    assert len(gitops.line_history(toy_repo, "app.py", 4, max_commits=999)) == 3  # can't exceed cap


def test_diff_truncation(toy_repo):
    commits = gitops.line_history(toy_repo, "app.py", 4, max_lines=2)
    assert commits[0].diff_truncated and "truncated" in commits[0].diff


# --- path escapes ----------------------------------------------------------

def test_repo_outside_allowed_root_rejected(toy_repo, tmp_path):
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    with pytest.raises(GitOpsError, match="outside the allowed root"):
        gitops.resolve_repo(outside)


def test_repo_dotdot_escape_rejected(toy_repo):
    with pytest.raises(GitOpsError, match="outside the allowed root"):
        gitops.resolve_repo(toy_repo / ".." / "..")


def test_file_path_escape_rejected(toy_repo):
    for bad in ["../../etc/passwd", "/etc/passwd", "../toy/../../x"]:
        with pytest.raises(GitOpsError):
            gitops.line_history(toy_repo, bad, 1)


def test_file_option_injection_rejected(toy_repo):
    with pytest.raises(GitOpsError):
        gitops.line_history(toy_repo, "--output=/tmp/pwned", 1)


def test_symlink_escape_rejected(toy_repo, tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("x\n")
    (toy_repo / "link.txt").symlink_to(secret)
    with pytest.raises(GitOpsError, match="outside the repository"):
        gitops.line_history(toy_repo, "link.txt", 1)


def test_not_a_git_repo(allowed_root):
    d = allowed_root / "plain"
    d.mkdir()
    with pytest.raises(GitOpsError, match="not a git repository"):
        gitops.resolve_repo(d)


# --- range checks ----------------------------------------------------------

@pytest.mark.parametrize("start,end", [(0, None), (5, None), (3, 2), (1, 25)])
def test_bad_ranges_rejected(toy_repo, start, end):
    with pytest.raises(GitOpsError):
        gitops.validate_target(toy_repo, "app.py", start, end)


def test_range_limit_is_100(toy_repo):
    with pytest.raises(GitOpsError, match="Range too large: max 100"):
        gitops.validate_target(toy_repo, "app.py", 1, 101)


def test_missing_file_rejected(toy_repo):
    with pytest.raises(GitOpsError, match="does not exist"):
        gitops.validate_target(toy_repo, "nope.py", 1)


# --- SHAs ------------------------------------------------------------------

@pytest.mark.parametrize("bad", ["", "HEAD", "abc", "zzzzzzz", "abc1234; rm -rf /",
                                 "--all", "a" * 41, "HEAD~1"])
def test_bad_sha_rejected(toy_repo, bad):
    with pytest.raises(GitOpsError, match="Invalid commit SHA"):
        gitops.show_commit(toy_repo, bad)


def test_show_commit_and_exists(toy_repo):
    sha = gitops.line_history(toy_repo, "app.py", 4)[1].sha
    out = gitops.show_commit(toy_repo, sha[:7], file="app.py")
    assert out["sha"] == sha and "Fix token refresh race" in out["text"]
    assert gitops.commit_exists(toy_repo, sha[:10])
    assert not gitops.commit_exists(toy_repo, "deadbeefdeadbeef")
    assert not gitops.commit_exists(toy_repo, "not-a-sha")


# --- allow-list ------------------------------------------------------------

@pytest.mark.parametrize("args", [["push"], ["commit", "-m", "x"], ["reset", "--hard"],
                                  ["remote", "add", "x", "y"], ["config", "x"], []])
def test_disallowed_git_commands(toy_repo, args):
    with pytest.raises(GitOpsError):
        gitops.run_git(toy_repo, args)


def test_github_remote(toy_repo, git):
    gh = gitops.github_remote(toy_repo)
    assert (gh.owner, gh.repo) == ("acme", "toy")
    git(toy_repo, "remote", "set-url", "origin", "https://github.com/pallets/flask.git")
    gh = gitops.github_remote(toy_repo)
    assert (gh.owner, gh.repo) == ("pallets", "flask")
    git(toy_repo, "remote", "set-url", "origin", "https://gitlab.com/a/b.git")
    assert gitops.github_remote(toy_repo) is None