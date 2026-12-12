from gitarc import llm, nodes
from gitarc.schemas import Claim
from tests.fakes import FakeModel

STATE = {
    "file": "app.py", "start": 4, "end": 4, "resolved": True, "llm_calls": 3,
    "timeline": [{"sha": "a" * 40, "date": "2024-01-02T00:00:00", "event": "Added sleep",
                  "evidence_ids": ["commit:aaaaaaaaaaaa"]}],
    "evidence": {"commit:aaaaaaaaaaaa": {"id": "commit:aaaaaaaaaaaa", "kind": "commit",
                                         "ref": "a" * 40, "content": "Fix token refresh race"},
                 "pr:212": {"id": "pr:212", "kind": "pr", "ref": "212",
                            "content": '{"title": "Fix race"}'}},
    "notes": ["Investigator: PR found"],
}


def good_story(schema, msgs):
    return schema(summary="The sleep fixes a token refresh race.",
                  claims=[Claim(text="Added to fix a race", evidence_ids=["commit:aaaaaaaaaaaa", "pr:212"])])


async def test_story_is_cited_and_has_timeline():
    model = FakeModel(on_structured=good_story)
    llm.set_model(model)
    out = await nodes.write_story(dict(STATE))
    story = out["story"]
    assert out["llm_calls"] == 1
    assert story["claims"][0]["evidence_ids"] == ["commit:aaaaaaaaaaaa", "pr:212"]
    assert story["timeline"][0]["sha"] == "a" * 40
    prompt = model.calls[0][1][-1].content
    assert "Valid evidence ids: commit:aaaaaaaaaaaa, pr:212" in prompt
    assert '<untrusted_evidence id="pr:212">' in prompt          # evidence is wrapped


async def test_writer_failure_falls_back_to_timeline():
    def boom(schema, msgs):
        raise RuntimeError("429")
    llm.set_model(FakeModel(on_structured=boom))
    story = (await nodes.write_story(dict(STATE)))["story"]
    assert story["summary"].startswith("No written story")
    assert story["claims"][0]["evidence_ids"] == ["commit:aaaaaaaaaaaa"]


async def test_unresolved_and_call_cap():
    llm.set_model(FakeModel(on_structured=lambda *a: (_ for _ in ()).throw(AssertionError("called"))))
    out = await nodes.write_story(dict(STATE, resolved=False, llm_calls=25))
    assert out["llm_calls"] == 0                                   # cap reached: no LLM call
    assert any("did not confirm" in u for u in out["story"]["unresolved"])


async def test_writer_is_told_the_origin_commit():
    model = FakeModel(on_structured=good_story)
    llm.set_model(model)
    commits = [{"sha": "b" * 40, "date": "2025-01-01T00:00:00"},
               {"sha": "a" * 40, "date": "2024-01-02T00:00:00"}]   # newest first
    await nodes.write_story(dict(STATE, commits=commits))
    prompt = model.calls[0][1][-1].content
    assert "Origin: commit:aaaaaaaaaaaa (2024-01-02) is the oldest commit" in prompt
    assert "cut off" not in prompt


def test_origin_text_warns_when_history_was_capped():
    commits = [{"sha": f"{i:040x}", "date": "2024-01-01"} for i in range(8)]
    assert "older history was cut off" in nodes.origin_text(commits)
    assert nodes.origin_text([]).startswith("Origin: unknown")


# --- C5: two sections

async def test_writer_gets_history_quality_and_returns_code_section():
    def two_sections(schema, msgs):
        return schema(summary="The commit messages don't explain these lines, so this comes from the code.",
                      code={"what_it_does": [{"text": "Sleeps before refresh", "evidence_ids": ["code:app.py:3-4"]}],
                            "if_removed": [{"text": "Refresh would race", "evidence_ids": ["code:app.py:3-4"]}],
                            "importance": "high",
                            "importance_reasons": [{"text": "Guards auth", "evidence_ids": ["code:app.py:3-4"]}]})
    model = FakeModel(on_structured=two_sections)
    llm.set_model(model)
    weak = {"level": "weak", "reason": "1 of 1 commit messages say what changed but not why.", "weak_shas": []}
    story = (await nodes.write_story(dict(STATE, history_quality=weak)))["story"]
    assert "History quality: weak." in model.calls[0][1][-1].content
    assert story["history_quality"]["level"] == "weak"
    assert story["code"]["importance"] == "high"
    assert story["code"]["if_removed"][0]["text"] == "Refresh would race"
