import pytest

from gitarc import llm, mcp_server
from gitarc.graph import build_graph
from gitarc.schemas import Claim
from tests.fakes import FakeModel, ai, call


@pytest.fixture(autouse=True)
def memory(monkeypatch):
    monkeypatch.setenv("GITARC_MCP_TRANSPORT", "memory")   # MCP server in-process


def fake_summary(schema, msgs):
    text = msgs[-1].content
    return schema(
        what_changed="changed the refresh line",
        stated_reason="race during token refresh" if "race" in text else None,
        referenced_prs=[212, 999] if "#212" in text else [],  # 999 is a hallucination
        referenced_issues=[198] if "#198" in text else [],
    )


def fake_structured(schema, msgs):
    """Summaries in B3, the story in B4."""
    if schema.__name__ == "SummaryOut":
        return fake_summary(schema, msgs)
    return schema(summary="The sleep avoids a token refresh race.",
                  claims=[Claim(text="Added to fix a race", evidence_ids=["pr:212"])])


def inputs(repo, line=4):
    return {"repo": str(repo), "file": "app.py", "start": line, "end": None, "llm_calls": 0}


def summary_calls(model):
    return [c for c in model.calls if c[0] == "SummaryOut"]


async def test_invalid_input_makes_no_llm_call(toy_repo):
    llm.set_model(FakeModel(lambda *a: pytest.fail("LLM was called")))
    out = await build_graph().ainvoke(inputs(toy_repo, line=99))
    assert "past the end" in out["error"]
    assert out.get("llm_calls", 0) == 0


async def test_parallel_summaries_become_timeline(toy_repo):
    model = FakeModel(fake_structured, on_tools=lambda m: ai(call("finish", resolved=True)))
    llm.set_model(model)
    out = await build_graph().ainvoke(inputs(toy_repo))

    assert len(summary_calls(model)) == 3        # one LLM call per commit
    # 3 summaries + investigator + writer + 2 writer retries (B5): the fake story cites
    # pr:212, which was never fetched in this test, so the verifier rejects it twice...
    assert out["llm_calls"] == 3 + 1 + 1 + 2
    assert out["retries"] == 2
    assert out["story"]["claims"] == []          # ...then drops the claim
    assert out["story"]["unresolved"][-1] == "Unverified claim removed: Added to fix a race"
    assert len(out["summaries"]) == 3            # reducer appended, nothing overwritten
    dates = [t["date"] for t in out["timeline"]]
    assert dates == sorted(dates)                # oldest first
    race = next(s for s in out["summaries"] if s["stated_reason"])
    assert race["referenced_prs"] == [212]       # hallucinated 999 dropped
    assert race["referenced_issues"] == [198]
    commits = [e for e in out["evidence"].values() if e["kind"] == "commit"]
    assert len(commits) == 3                     # every commit is citable evidence
    assert "code:app.py:3-4" in out["evidence"]  # C4: the enclosing function too
    assert "<untrusted_evidence" in summary_calls(model)[0][1][-1].content  # wrapped


async def test_llm_failure_falls_back_to_subject(toy_repo):
    def boom(*a):
        raise RuntimeError("429")
    llm.set_model(FakeModel(boom, on_tools=boom))
    out = await build_graph().ainvoke(inputs(toy_repo))
    assert len(out["timeline"]) == 3
    assert any("fell back" in n for n in out["notes"])
    assert out["story"]["summary"].startswith("No written story")   # still an answer


async def test_end_to_end_story(toy_repo, monkeypatch):
    monkeypatch.setattr(mcp_server.github, "fetch_pr",
                        lambda o, r, n: {"number": n, "title": "Fix token refresh race"})
    script = iter([ai(call("fetch_pr", number=212)),            # round 1: fetch the PR
                   ai(call("finish", resolved=True, note="PR 212 explains it"))])
    model = FakeModel(fake_structured, on_tools=lambda m: next(script))
    llm.set_model(model)

    out = await build_graph().ainvoke(inputs(toy_repo), {"max_concurrency": 2})
    assert "pr:212" in out["evidence"]                    # fetched through MCP
    assert out["steps_used"] == 2 and out["resolved"]
    story = out["story"]
    assert story["claims"][0]["evidence_ids"] == ["pr:212"]
    assert len(story["timeline"]) == 3
    assert story["unresolved"] == []


async def test_budget_stops_the_loop(toy_repo):
    def always_dig(msgs):                                  # never calls finish
        return ai(call("show_commit", sha="0" * 7))        # bad SHA -> tool error, keeps going
    llm.set_model(FakeModel(fake_structured, on_tools=always_dig))
    out = await build_graph().ainvoke(inputs(toy_repo))
    assert out["steps_used"] == 4                          # INVESTIGATOR_STEPS
    assert out["story"] is not None
    assert any("did not confirm" in u for u in out["story"]["unresolved"])