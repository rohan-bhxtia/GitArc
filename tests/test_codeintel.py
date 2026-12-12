import pytest

from gitarc import codeintel
from gitarc.gitops import GitOpsError

PY = """\
import os

def refresh(token):
    if not token:
        raise ValueError("no token")
    return token.strip()
"""

JS = """\
export function parseUrl(raw) {
  if (!raw) {
    return null
  }
  return new URL(raw)
}
"""


@pytest.fixture
def code_repo(allowed_root, git):
    repo = allowed_root / "code"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    (repo / "client.py").write_text(PY)
    (repo / "url.js").write_text(JS)
    (repo / "main.js").write_text("parseUrl(location.href)\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "wip")
    return repo


def test_block_python():
    assert codeintel.enclosing_block(PY.splitlines(), 4, 5) == (3, 6)


def test_block_js_keeps_closing_brace():
    assert codeintel.enclosing_block(JS.splitlines(), 2, 4) == (1, 6)


def test_code_context(code_repo):
    ctx = codeintel.code_context(code_repo, "url.js", 2, 4)
    assert ctx["block"]["start"] == 1
    assert ctx["usages"] == {"parseUrl": [{"file": "main.js", "line": 1, "text": "parseUrl(location.href)"}]}
    assert codeintel.code_context(code_repo, "client.py", 4, 5)["imports"] == ["1: import os"]


def test_unsafe_names_refused(code_repo):
    with pytest.raises(GitOpsError):
        codeintel.find_usages(code_repo, "-e")


def test_read_code(code_repo):
    assert codeintel.read_code(code_repo, "client.py", 5, 99)["text"].startswith("    5 |")
    with pytest.raises(GitOpsError):
        codeintel.read_code(code_repo, "../secret.txt", 1, 5)
