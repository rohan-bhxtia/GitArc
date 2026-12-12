"""B5: the citation verifier catches made-up SHAs, ids and PR numbers (PRD FR7)."""

from gitarc import verify

EVIDENCE = {"commit:aaaaaaaaaaaa": {}, "pr:212": {}, "issue:198": {}}


def story(*claims, summary="The sleep fixes a race."):
    return {"summary": summary, "unresolved": [], "timeline": [],
            "claims": [{"text": t, "evidence_ids": ids} for t, ids in claims]}


def first_sha(toy_repo, git):
    return git(toy_repo, "log", "--format=%H", "--reverse").splitlines()[1]  # the #212 commit


def test_good_story_passes(toy_repo, git):
    sha = first_sha(toy_repo, git)[:10]
    s = story((f"Added in {sha} to fix a race (PR #212, issue 198)", ["pr:212"]))
    assert verify.check_story(s, EVIDENCE, str(toy_repo)) == []


def test_unknown_evidence_id_caught(toy_repo):
    errors = verify.check_story(story(("Fixes a race", ["pr:999"])), EVIDENCE, str(toy_repo))
    assert errors == ["claim 1 ('Fixes a race'): evidence id 'pr:999' does not exist"]


def test_fake_sha_caught(toy_repo):
    errors = verify.check_story(story(("Added in deadbeef1234", ["pr:212"])), EVIDENCE, str(toy_repo))
    assert len(errors) == 1 and "commit deadbeef1234 does not exist" in errors[0]


def test_unfetched_pr_caught_in_summary(toy_repo):
    s = story(summary="Added in PR #301.")
    assert verify.check_story(s, EVIDENCE, str(toy_repo)) == [
        "summary: #301 was never fetched (no pr:301 or issue:301 evidence)"]


def test_plain_words_and_dates_are_not_shas(toy_repo):
    s = story(("A defaced cache from 2024-01-02, id 20240102", ["pr:212"]))
    assert verify.check_story(s, EVIDENCE, str(toy_repo)) == []


def test_drop_unverified_keeps_good_claims(toy_repo):
    s = story(("Fixes a race", ["pr:212"]), ("Broke in deadbeef1234", ["commit:aaaaaaaaaaaa"]),
              summary="See PR #301.")
    out = verify.drop_unverified(s, EVIDENCE, str(toy_repo))
    assert [c["text"] for c in out["claims"]] == ["Fixes a race"]
    assert out["unresolved"] == ["Unverified claim removed: Broke in deadbeef1234"]
    assert out["summary"].startswith("Summary removed")
    assert verify.check_story(out, EVIDENCE, str(toy_repo)) == []

# --- C6: two sections stay apart, and file:line citations must be real

CODE_EV = {**EVIDENCE, "code:app.py:3-4": {"kind": "code"}}


def code_story(*claims):
    s = story()
    s["code"] = {"what_it_does": [{"text": t, "evidence_ids": ids} for t, ids in claims],
                 "if_removed": [], "importance": "high", "importance_reasons": []}
    return s


def test_good_code_claim_passes(toy_repo):
    s = code_story(("app.py:4 waits before refresh", ["code:app.py:3-4"]))
    assert verify.check_story(s, CODE_EV, str(toy_repo)) == []


def test_code_claim_cannot_cite_history(toy_repo):
    errors = verify.check_story(code_story(("Waits", ["pr:212"])), CODE_EV, str(toy_repo))
    assert errors == ["what_it_does 1 ('Waits'): evidence id 'pr:212' belongs to the other section"]


def test_history_claim_cannot_cite_code(toy_repo):
    errors = verify.check_story(story(("Added to wait", ["code:app.py:3-4"])), CODE_EV, str(toy_repo))
    assert "belongs to the other section" in errors[0]


def test_fake_file_line_caught(toy_repo):
    s = code_story(("See app.py:99 and nope.py:1", ["code:app.py:3-4"]))
    errors = verify.check_story(s, CODE_EV, str(toy_repo))
    assert any("app.py:99 is past the end" in e for e in errors)
    assert any("nope.py does not exist" in e for e in errors)


def test_drop_unverified_cleans_code_section(toy_repo):
    s = code_story(("Good", ["code:app.py:3-4"]), ("Bad", ["pr:212"]))
    out = verify.drop_unverified(s, CODE_EV, str(toy_repo))
    assert [c["text"] for c in out["code"]["what_it_does"]] == ["Good"]
    assert verify.check_story(out, CODE_EV, str(toy_repo)) == []
