"""Cloning GitHub repos for {owner, repo} requests. No network: a local repo plays GitHub."""

import json

import pytest
from fastapi.testclient import TestClient

from gitarc import clone, gitops, llm
from gitarc.api import app
from tests.fakes import FakeModel, ai, call
from tests.test_api import sse_events
from tests.test_graph import fake_structured


@pytest.fixture
def clone_dir(tmp_path, monkeypatch):
    d = tmp_path / "clones"
    monkeypatch.setenv("GITARC_CLONE_DIR", str(d))
    return d


@pytest.fixture
def fake_github(toy_repo, monkeypatch):
    """Clones come from the local toy repo; GitHub says it is 1 MB."""
    monkeypatch.setattr(clone, "clone_url", lambda owner, repo: str(toy_repo))
    monkeypatch.setattr(clone, "repo_size_mb", lambda owner, repo: 1.0)
    return toy_repo


@pytest.mark.parametrize("name", ["", "..", ".", "-rf", "a/b", "a b", "x" * 101, "../../etc"])
def test_bad_names_are_refused(name):
    with pytest.raises(clone.CloneError):
        clone.check_name(name, "owner")


def test_clone_then_update(clone_dir, fake_github, git):
    path, how = clone.ensure_repo("acme", "toy")
    assert how == "cloned" and path == clone_dir / "acme" / "toy" and (path / "app.py").is_file()
    # A new upstream commit shows up on the next run.
    (fake_github / "app.py").write_text("import time\n\ndef refresh():\n    time.sleep(1)  # don't remove\n")
    git(fake_github, "commit", "-qam", "Even slower networks (#350)")
    path, how = clone.ensure_repo("acme", "toy")
    assert how == "updated" and "time.sleep(1)" in (path / "app.py").read_text()


def test_too_big_repo_is_refused(clone_dir, fake_github, monkeypatch):
    monkeypatch.setattr(clone, "repo_size_mb", lambda owner, repo: 10_000.0)
    with pytest.raises(clone.CloneError, match="limit"):
        clone.ensure_repo("acme", "toy")
    assert not (clone_dir / "acme" / "toy").exists()


def test_clone_dir_is_allowed_outside_allowed_root(clone_dir, fake_github):
    path, _ = clone.ensure_repo("acme", "toy")
    assert gitops.resolve_repo(path) == path.resolve()   # allowed root is elsewhere (tmp/root)


def test_stream_with_owner_clones_then_answers(clone_dir, fake_github, monkeypatch):
    monkeypatch.setenv("GITARC_MCP_TRANSPORT", "memory")
    llm.set_model(FakeModel(fake_structured, on_tools=lambda m: ai(call("finish", resolved=True))))
    client = TestClient(app)
    with client.stream("POST", "/why/stream",
                       json={"owner": "acme", "repo": "toy", "file": "app.py", "line": 4}) as res:
        events = sse_events(res.read().decode())
    assert events[0] == ("progress", json.dumps({"node": "clone", "message": "Cloning acme/toy from GitHub"}))
    assert "Cloned acme/toy" in events[1][1]
    assert events[-1][0] == "story"


def test_stream_bad_owner_is_422():
    res = TestClient(app).post("/why/stream", json={"owner": "..", "repo": "x", "file": "a", "line": 1})
    assert res.status_code == 422
