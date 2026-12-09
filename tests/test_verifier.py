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