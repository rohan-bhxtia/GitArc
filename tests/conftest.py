import os
import subprocess
from pathlib import Path

import pytest


def _git(repo: Path, *args: str) -> str:
    env = {**os.environ,
           "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "t@example.com",
           "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "t@example.com"}
    return subprocess.run(["git", "-C", str(repo), *args], check=True,
                          capture_output=True, text=True, env=env).stdout.strip()


@pytest.fixture
def allowed_root(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    monkeypatch.setenv("GITARC_ALLOWED_ROOT", str(root))
    return root


@pytest.fixture
def toy_repo(allowed_root):
    """Line 4 of app.py has a 3-commit history."""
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


@pytest.fixture
def git():
    return _git