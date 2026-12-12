"""The FastAPI app, with the fake LLM and the in-memory MCP server."""

import json

import pytest
from fastapi.testclient import TestClient

from gitarc import llm
from gitarc.api import app
from tests.fakes import FakeModel, ai, call
from tests.test_graph import fake_structured

client = TestClient(app)


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setenv("GITARC_MCP_TRANSPORT", "memory")   # MCP server in-process
    llm.set_model(FakeModel(fake_structured, on_tools=lambda m: ai(call("finish", resolved=True))))


def body(repo, line=4):
    return {"repo": str(repo), "file": "app.py", "line": line}


def test_health():
    res = client.get("/health")
    assert res.status_code == 200 and res.json()["status"] == "ok"


def test_bad_body_is_422():
    assert client.post("/why/stream", json={"repo": "x", "file": "a.py", "line": 0}).status_code == 422


def test_cors_allows_react_dev_server():
    res = client.options("/why/stream", headers={"Origin": "http://localhost:5173",
                                                 "Access-Control-Request-Method": "POST"})
    assert res.headers["access-control-allow-origin"] == "http://localhost:5173"


def sse_events(text):
    """Parse an SSE body into [(event, data_json_string)]."""
    out = []
    for block in text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        out.append((lines.get("event"), lines.get("data")))
    return out


def test_stream_reports_progress_then_story(toy_repo):
    with client.stream("POST", "/why/stream", json=body(toy_repo)) as res:
        assert res.headers["content-type"].startswith("text/event-stream")
        events = sse_events(res.read().decode())
    names = [e for e, _ in events]
    assert names[-1] == "story" and names.count("progress") >= 7
    text = " ".join(d for _, d in events)
    assert "Found 3 commits" in text and "Summarised commit 3/3" in text
    story = json.loads(events[-1][1])
    assert len(story["story"]["timeline"]) == 3 and len(story["evidence_ids"]) == 4  # 3 commits + 1 code
    # The UI opens citations from here: full records keyed by id, plus the GitHub owner/repo.
    assert set(story["evidence"]) == set(story["evidence_ids"]) and "github" in story
    assert all(e["kind"] in ("commit", "code") and e["content"] for e in story["evidence"].values())


def test_stream_bad_line_sends_error(toy_repo):
    with client.stream("POST", "/why/stream", json=body(toy_repo, line=99)) as res:
        events = sse_events(res.read().decode())
    assert events[-1][0] == "error" and "past the end" in events[-1][1]
