"""B5: the verify_citations node and the write_story -> verify -> write_story retry loop."""

import pytest

from gitarc import gitops, llm, nodes
from gitarc.graph import build_graph
from gitarc.schemas import Claim
from tests.fakes import FakeModel, ai, call


@pytest.fixture(autouse=True)
def memory(monkeypatch):
    monkeypatch.setenv("GITARC_MCP_TRANSPORT", "memory")   # MCP server in-process


def story_state(toy_repo, text, ids, retries=0):
    return {"repo": str(toy_repo), "evidence": {"pr:212": {}}, "retries": retries, "llm_calls": 5,
            "story": {"summary": "s", "timeline": [], "unresolved": [],
                      "claims": [{"text": text, "evidence_ids": ids}]}}


def test_node_passes_good_story(toy_repo):
    state = story_state(toy_repo, "Fixed in PR #212", ["pr:212"])
    out = nodes.verify_citations(state)
    assert out == {"verify_errors": []}
    assert nodes.route_after_verify({**state, **out}) == "end"


def test_node_asks_for_retry(toy_repo):
    state = story_state(toy_repo, "Fixed in PR #999", ["pr:999"])
    out = nodes.verify_citations(state)
    assert out["retries"] == 1 and len(out["verify_errors"]) == 2   # bad id + unfetched #999
    assert nodes.route_after_verify({**state, **out}) == "write_story"


def test_node_gives_up_after_max_retries(toy_repo):
    state = story_state(toy_repo, "Fixed in PR #999", ["pr:999"], retries=2)
    out = nodes.verify_citations(state)
    assert out["verify_errors"] == []                     # stop retrying...
    assert out["story"]["claims"] == []                   # ...and drop the bad claim
    assert nodes.route_after_verify({**state, **out}) == "end"


async def test_retry_fixes_the_story(toy_repo):
    newest = gitops.line_history(str(toy_repo), "app.py", 4)[0].sha
    real_id = nodes.commit_eid(newest)                    # evidence line_history really stored

    def writer(schema, msgs):
        if schema.__name__ == "SummaryOut":
            return schema(what_changed="changed the line", stated_reason=None)
        if "failed the citation check" in msgs[-1].content:   # 2nd try: told what failed
            return schema(summary="The delay was raised.",
                          claims=[Claim(text="The delay was raised", evidence_ids=[real_id])])
        return schema(summary="Added in deadbeef1234.",     # 1st try: a made-up SHA
                      claims=[Claim(text="Added in deadbeef1234", evidence_ids=["commit:deadbeef1234"])])

    model = FakeModel(writer, on_tools=lambda m: ai(call("finish", resolved=True)))
    llm.set_model(model)
    out = await build_graph().ainvoke({"repo": str(toy_repo), "file": "app.py", "start": 4,
                                       "end": None, "llm_calls": 0})
    assert out["retries"] == 1                            # one retry was enough
    assert out["story"]["claims"][0]["evidence_ids"] == [real_id]
    writer_calls = [c for c in model.calls if c[0] == "WriterOut"]
    assert len(writer_calls) == 2
    assert "deadbeef1234" in writer_calls[1][1][-1].content   # the errors were sent back