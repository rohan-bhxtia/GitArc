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


# --- C4: graph node and agent tools

from gitarc import mcp_client, nodes


def test_code_context_node_saves_code_evidence(code_repo):
    out = nodes.code_context({"repo": str(code_repo), "file": "url.js", "start": 2, "end": 4})
    assert set(out["evidence"]) == {"code:url.js:1-6", "code:main.js:1"}
    assert out["evidence"]["code:url.js:1-6"]["kind"] == "code"


async def test_agent_gets_code_tools(monkeypatch):
    monkeypatch.setenv("GITARC_MCP_TRANSPORT", "memory")
    names = {t["function"]["name"] for t in await mcp_client.list_agent_tools(has_github=False)}
    assert {"read_code", "find_usages"} <= names


async def test_read_code_tool_stays_in_repo(code_repo, monkeypatch):
    monkeypatch.setenv("GITARC_MCP_TRANSPORT", "memory")
    state = {"repo": str(code_repo)}
    async with mcp_client.make_client() as c:
        ok = await mcp_client.call(c, "read_code", mcp_client.inject(
            "read_code", {"path": "url.js", "start": 1, "end": 2, "repo": "/etc"}, state))
        bad = await mcp_client.call(c, "read_code", mcp_client.inject(
            "read_code", {"path": "../../etc/passwd", "start": 1, "end": 2}, state))
    assert ok["text"].startswith("    1 | export function")
    assert "error" in bad


def test_find_usages_skips_binary_files(code_repo, git):
    (code_repo / "logo.bin").write_bytes(b"parseUrl\x00\x01")  # binary file that contains the name
    git(code_repo, "add", ".")
    git(code_repo, "commit", "-qm", "add binary")
    assert {u["file"] for u in codeintel.find_usages(code_repo, "parseUrl")} == {"url.js", "main.js"}
