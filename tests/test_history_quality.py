from gitarc import llm, nodes
from gitarc.history_quality import rate_history
from tests.fakes import FakeModel


def s(sha, date, explains=False, prs=(), issues=()):
    return {"sha": sha * 40, "date": date, "explains_why": explains,
            "referenced_prs": list(prs), "referenced_issues": list(issues)}


def test_no_commits_is_none():
    assert rate_history([])["level"] == "none"


def test_nothing_explains_why_is_weak():
    q = rate_history([s("b", "2024-02-01"), s("a", "2024-01-01")])
    assert q["level"] == "weak"
    assert len(q["weak_shas"]) == 2
    assert "can't explain" in q["reason"]


def test_origin_explains_why_is_strong():
    # the origin is the OLDEST commit, whatever order the list is in
    q = rate_history([s("b", "2024-02-01"), s("a", "2024-01-01", explains=True)])
    assert q["level"] == "strong"


def test_only_a_later_commit_explains_is_weak():
    q = rate_history([s("b", "2024-02-01", explains=True), s("a", "2024-01-01")])
    assert q["level"] == "weak"


def test_pr_link_is_strong():
    # the PR may hold the reason, so the investigator should go and read it
    q = rate_history([s("a", "2024-01-01", prs=[301])])
    assert q["level"] == "strong"


async def test_summary_explains_why_needs_a_stated_reason():
    # the LLM can't say "explains why" without saying what the reason is
    def fake(schema, msgs):
        return schema(what_changed="changed x", stated_reason=None, explains_why=True)
    llm.set_model(FakeModel(on_structured=fake))
    commit = {"sha": "a" * 40, "author": "t", "date": "2024-01-01", "subject": "wip",
              "body": "", "diff": ""}
    out = await nodes.summarize_commit({"commit": commit, "file": "app.py"})
    assert out["summaries"][0]["explains_why"] is False


def test_build_timeline_adds_rating():
    out = nodes.build_timeline({"summaries": [
        {**s("a", "2024-01-01"), "what_changed": "x", "stated_reason": None}]})
    assert out["history_quality"]["level"] == "weak"
