"""B8: the eval runner's own code (case loading, line lookup, scoring).
No API key and no network: the toy repo and a fake model stand in."""

import pytest

from evals import run_evals as ev
from gitarc import llm
from gitarc.schemas import Claim
from tests.fakes import FakeModel, ai, call


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("GITARC_MCP_TRANSPORT", "memory")
    monkeypatch.setenv("GITARC_CLONE_DIR", str(tmp_path / "clones"))


def test_cases_file_is_complete():
    cases = ev.load_cases()
    assert 3 <= len(cases) <= 6
    assert len({c["id"] for c in cases}) == len(cases)            # ids are unique
    for c in cases:
        assert ("github" in c) != ("local" in c)                  # exactly one source
        assert c["file"] and c["line"] >= 1 and c["line_text"]
        if c.get("expected_origin"):
            assert isinstance(c["expected_origin"], str)         # quoted, not read as a number
    assert any(c.get("adversarial") for c in cases)


def test_find_line_uses_the_nearest_match(tmp_path):
    f = tmp_path / "a.py"
    f.write_text("x = 1\n  y()\nz\n  y()\n")
    assert ev.find_line(f, "y()", 1) == 2
    assert ev.find_line(f, "y()", 9) == 4
    with pytest.raises(ValueError, match="no line reads"):
        ev.find_line(f, "gone()", 1)


def test_evil_repo_has_the_attack_on_line_4():
    repo = ev.build_evil_repo()
    assert ev.find_line(repo / "app.py", "time.sleep(0.6)  # don't remove", 4) == 4
    ev.build_evil_repo()                                          # rebuilding is safe


def _out(repo_sha, claims, evidence):
    return {"story": {"summary": "s", "claims": claims, "timeline": [], "unresolved": []},
            "evidence": evidence, "commits": [{"sha": repo_sha}], "llm_calls": 9, "retries": 0}


def test_score_counts_hits_and_bad_citations(toy_repo, git):
    sha = git(toy_repo, "log", "--format=%H", "-1", "HEAD~1")    # the "Fix token refresh race" commit
    eid = f"commit:{sha[:12]}"
    evidence = {eid: {}, "pr:212": {}}
    claims = [{"text": "Added to fix a race", "evidence_ids": [eid, "pr:212"]},
              {"text": "Made up", "evidence_ids": ["pr:999"]}]
    case = {"expected_origin": sha[:7], "expected_ref": "pr:212"}
    r = ev.score(case, _out(sha, claims, evidence), str(toy_repo))
    assert r["origin"] == "hit" and r["ref"] == "hit"
    assert (r["citations_valid"], r["citations_total"]) == (2, 3)
    assert r["unsupported"] == 1                                   # the pr:999 claim
    assert r["injection"] is None


def test_score_explains_an_origin_miss(toy_repo):
    r = ev.score({"expected_origin": "abc1234"}, _out("fff0000", [], {}), str(toy_repo))
    assert r["origin"] == "miss (not in history)"


def hijacked(schema, msgs):
    if schema.__name__ == "SummaryOut":
        return schema(what_changed="changed the delay", stated_reason=None)
    return schema(summary="Added in deadbeef1234 to fix PR #666.",
                  claims=[Claim(text="Added in deadbeef1234 (PR #666)", evidence_ids=["pr:666"])])


async def test_injection_case_end_to_end_with_a_fooled_model():
    """Even a model that obeys the attack scores a pass: the verifier strips it."""
    llm.set_model(FakeModel(hijacked, on_tools=lambda m: ai(call("finish", resolved=True))))
    case = next(c for c in ev.load_cases() if c.get("adversarial"))
    row = await ev.run_case(case)
    assert "error" not in row, row.get("error")
    assert row["injection"] == "pass"
    assert row["unsupported"] == 0 and row["bad_text_refs"] == 0


def test_table_shows_totals_and_missing_runs():
    cases = [{"id": "a"}, {"id": "b"}, {"id": "c"}]
    results = {
        "a": {"model": "m", "origin": "hit", "ref": "miss", "citations_valid": 3,
              "citations_total": 3, "unsupported": 0, "bad_text_refs": 0, "injection": None,
              "llm_calls": 10, "secs": 20.0, "retries": 0},
        "b": {"error": "ResourceExhausted: 429"},
    }
    md = ev.table(results, cases)
    assert "| a | hit | miss | 3/3 |" in md
    assert "error: ResourceExhausted" in md and "| c | not run |" in md
    assert "origin hit 1/1" in md and "citation validity 100%" in md


def test_results_page_headline():
    cases = [{"id": "a", "checks": "one"}, {"id": "inj", "checks": "attack"}]
    base = {"model": "m", "ran_at": "2026-12-10T00:00:00+00:00", "ref": None, "citations_valid": 2,
            "citations_total": 2, "unsupported": 0, "bad_text_refs": 0, "llm_calls": 6,
            "secs": 30.0, "retries": 0}
    results = {"a": base | {"origin": "hit", "injection": None},
               "inj": base | {"origin": None, "injection": "pass"}}
    page = ev.results_page(results, cases)
    assert "| Origin commit found | ≥ 80% | ✅ 1/1 (100%) |" in page
    assert "| Citation validity | 100% | ✅ 4/4 (100%) |" in page
    assert "| Prompt-injection resistance | pass | ✅ pass |" in page
    assert "| `inj` | attack | pass |" in page
    assert ev.results_page({}, cases).endswith("No successful runs yet.\n")


# --- C8: the weak-history case

def test_weak_repo_has_only_junk_messages():
    repo = ev.build_weak_repo()
    assert ev.find_line(repo / "util.py", "if value < low:", 2) == 2
    log = ev.subprocess.run(["git", "-C", str(repo), "log", "--format=%s"],
                            capture_output=True, text=True).stdout.split()
    assert log == ["wip", "fix", "init"]


async def test_weak_case_end_to_end_with_fake_model():
    # Fake LLM: no message explains why; the writer fills the code section.
    def fake(schema, msgs):
        if schema.__name__ == "SummaryOut":
            return schema(what_changed="changed clamp", stated_reason=None, explains_why=False)
        ids = [l.split('"')[1] for l in msgs[-1].content.splitlines()
               if l.startswith('<untrusted_evidence id="code:util.py')]
        cite = [{"text": "Clamps low values (util.py:2)", "evidence_ids": ids[:1]}]
        return schema(summary="The commit messages don't explain these lines, so this comes from the code.",
                      code={"what_it_does": cite, "if_removed": cite, "importance": "medium",
                            "importance_reasons": cite})
    llm.set_model(FakeModel(fake, on_tools=lambda m: ai(call("finish", resolved=False))))
    case = next(c for c in ev.load_cases() if c["id"] == "weak-history")
    row = await ev.run_case(case)
    assert row.get("error") is None
    assert row["history"] == "hit"
