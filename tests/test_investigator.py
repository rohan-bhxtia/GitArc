# testing nodes 

import pytest

from gitarc import gitops, llm, nodes
from tests.fakes import FakeModel, ai, call


@pytest.fixture(autouse=True)
def memory(monkeypatch):
    monkeypatch.setenv("GITARC_MCP_TRANSPORT", "memory")   # MCP server in-process


def start_state(repo, github=True):
    s = {"repo": str(repo), "file": "app.py", "start": 4, "end": 4,
         "github": {"owner": "acme", "repo": "toy"} if github else None,
         "timeline": [], "evidence": {}, "messages": [],
         "step_budget": 4, "steps_used": 0, "llm_calls": 0}
    commits = gitops.line_history(repo, "app.py", 4, 4)
    s["shas"] = [c.sha for c in commits]                    # newest first
    return s


async def test_tool_call_becomes_wrapped_evidence(toy_repo):
    state = start_state(toy_repo)
    race = state["shas"][1]
    model = FakeModel(on_tools=lambda msgs: ai(call("show_commit", sha=race[:8])))
    llm.set_model(model)

    upd = await nodes.investigator(state)
    assert upd["steps_used"] == 1 and upd["llm_calls"] == 1
    assert "<untrusted_evidence" in upd["messages"][0].content   # timeline is wrapped
    state["messages"] = upd["messages"]
    assert nodes.route_after_investigator(state) == "tools"

    out = await nodes.tools(state)
    eid = nodes.commit_eid(race)
    assert out["evidence"][eid]["kind"] == "commit"
    assert "race" in out["evidence"][eid]["content"]
    assert out["messages"][0].content.startswith(f'<untrusted_evidence id="{eid}">')


async def test_finish_stops_the_loop(toy_repo):
    llm.set_model(FakeModel(on_tools=lambda m: ai(call("finish", resolved=True, note="PR found"))))
    upd = await nodes.investigator(start_state(toy_repo))
    assert upd["done"] and upd["resolved"]
    assert upd["notes"] == ["Investigator: PR found"]
    assert nodes.route_after_investigator(upd) == "write_story"


async def test_no_github_hides_pr_tools(toy_repo):
    model = FakeModel(on_tools=lambda m: ai(call("finish", resolved=False)))
    llm.set_model(model)
    await nodes.investigator(start_state(toy_repo, github=False))
    assert {t["function"]["name"] for t in model.bound_tools} == {"show_commit", "read_code", "find_usages", "finish"}


async def test_fetch_pr_goes_through_mcp(toy_repo, monkeypatch):
    from gitarc import mcp_server
    seen = {}

    def fake_fetch_pr(owner, repo, number):
        seen.update(owner=owner, repo=repo, number=number)
        return {"number": number, "title": "Fix token refresh race", "body": "Fixes #198"}
    monkeypatch.setattr(mcp_server.github, "fetch_pr", fake_fetch_pr)

    state = start_state(toy_repo)
    state["messages"] = [ai(call("fetch_pr", number=212))]
    out = await nodes.tools(state)
    assert seen == {"owner": "acme", "repo": "toy", "number": 212}   # owner/repo injected
    assert "pr:212" in out["evidence"]


async def test_bad_sha_is_a_tool_error_not_a_crash(toy_repo):
    state = start_state(toy_repo)
    state["messages"] = [ai(call("show_commit", sha="HEAD; rm -rf /"))]
    out = await nodes.tools(state)
    assert out["evidence"] == {}
    assert out["messages"][0].content.startswith("Tool error")


async def test_budget_and_llm_failure(toy_repo):
    state = start_state(toy_repo)
    state["steps_used"] = 4
    assert nodes.route_after_tools(state) == "write_story"

    def boom(msgs):
        raise RuntimeError("429")
    llm.set_model(FakeModel(on_tools=boom))
    upd = await nodes.investigator(start_state(toy_repo))
    assert upd["done"] and not upd["resolved"]
    assert "failed" in upd["notes"][0]