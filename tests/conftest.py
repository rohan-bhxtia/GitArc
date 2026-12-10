import os
import subprocess
from pathlib import Path

import pytest


# Runs a git command inside `repo` and returns its output. A fixed author and
# committer are set so commits work on machines with no git identity
# configured (CI, fresh laptops). Fixtures use it to build repos, and tests
# get it through the `git` fixture below.
def _git(repo: Path, *args: str) -> str:
    env = {**os.environ,
           "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "t@example.com",
           "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "t@example.com"}
    return subprocess.run(["git", "-C", str(repo), *args], check=True,
                          capture_output=True, text=True, env=env).stdout.strip()


# A temp folder that gitarc treats as the only place repos may live.
# config.py reads GITARC_ALLOWED_ROOT and gitops.py refuses paths outside it,
# so tests can't touch real repos in your home directory. It also lets tests
# check that paths outside the root are rejected.
@pytest.fixture
def allowed_root(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    monkeypatch.setenv("GITARC_ALLOWED_ROOT", str(root))
    return root


# A small real git repo with a known history, used as the target for "why is
# this line here?" questions. Line 4 of app.py changes in 3 commits, and the
# messages reference PR #212, issue #198 and PR #301, so tests can check that
# blame, log and PR/issue extraction find them. The origin remote points at
# acme/toy on GitHub so GitHub-remote detection has something to parse.
@pytest.fixture
def toy_repo(allowed_root):
    repo = allowed_root / "toy"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    f = repo / "app.py"
    f.write_text("import time\n\ndef refresh():\n    return token()\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "Initial commit")
    f.write_text("import time\n\ndef refresh():\n    time.sleep(0.3)  # don't remove\n")
    _git(repo, "commit", "-qam", "Fix token refresh race (#212)\n\nFixes #198. Wait for the auth server.")
    f.write_text("import time\n\ndef refresh():\n    time.sleep(0.5)  # don't remove\n")
    _git(repo, "commit", "-qam", "Increase refresh delay for slow networks (#301)")
    _git(repo, "remote", "add", "origin", "git@github.com:acme/toy.git")
    return repo


# Gives tests the _git helper, so they can add commits or read the repo's
# state without repeating the subprocess setup.
@pytest.fixture
def git():
    return _git