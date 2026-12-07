import pytest

from gitarc import llm
from gitarc.graph import build_graph
from tests.fakes import FakeModel


def fake_summary(schema, msgs):
    text = msgs[-1].content
    return schema(
        what_changed="changed the refresh line",
        stated_reason="race during token refresh" if "race" in text else None,
        referenced_prs=[212, 999] if "#212" in text else [],  # 999 is a hallucination
        referenced_issues=[198] if "#198" in text else [],
    )


def inputs(repo, line=4):
    return {"repo": str(repo), "file": "app.py", "start": line, "end": None, "llm_calls": 0}


async def test_invalid_input_makes_no_llm_call(toy_repo):
    llm.set_model(FakeModel(lambda *a: pytest.fail("LLM was called")))
    out = await build_graph().ainvoke(inputs(toy_repo, line=99))
    assert "past the end" in out["error"]
    assert out.get("llm_calls", 0) == 0


async def test_parallel_summaries_become_timeline(toy_repo):
    model = FakeModel(fake_summary)
    llm.set_model(model)
    out = await build_graph().ainvoke(inputs(toy_repo))

    assert len(model.calls) == 3                 # one LLM call per commit
    assert out["llm_calls"] == 3                 # reducer summed the parallel branches
    assert len(out["summaries"]) == 3            # reducer appended, nothing overwritten
    dates = [t["date"] for t in out["timeline"]]
    assert dates == sorted(dates)                # oldest first
    race = next(s for s in out["summaries"] if s["stated_reason"])
    assert race["referenced_prs"] == [212]       # hallucinated 999 dropped
    assert race["referenced_issues"] == [198]
    assert len(out["evidence"]) == 3             # every commit is citable evidence
    assert "<untrusted_evidence" in model.calls[0][1][-1].content  # wrapped


async def test_llm_failure_falls_back_to_subject(toy_repo):
    def boom(schema, msgs):
        raise RuntimeError("429")
    llm.set_model(FakeModel(boom))
    out = await build_graph().ainvoke(inputs(toy_repo))
    assert len(out["timeline"]) == 3
    assert any("fell back" in n for n in out["notes"])