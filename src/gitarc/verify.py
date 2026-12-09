"""B5: citation checks. Pure code, no LLM (PRD FR7).

The LLM proposes the story; this file checks every citation is real:
- every evidence id a claim cites was fetched in this run (FR7.1)
- every commit SHA written in the text exists in the repo (FR7.2)
- every PR/issue number written in the text was fetched in this run (FR7.3)
"""

from __future__ import annotations

import re

from gitarc import gitops

# A 7-40 char hex word with at least one digit and one letter a-f, e.g. "6cb1672459b0".
# (Needs both so plain words like "defaced" or numbers like "2024010" don't count.)
SHA_IN_TEXT = re.compile(r"\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}\b")

# "#1532", "PR 1532", "PR #1532", "issue 1498", "pull request #12".
NUMBER_REF = re.compile(r"(?:#|\bPR\s*#?|\bissue\s*#?|\bpull request\s*#?)(\d{1,7})\b", re.I)


# Checks one piece of text (a claim or the summary) for made-up SHAs and PR/issue numbers.
# Returns a list of problems; an empty list means the text is fine.
def text_errors(text: str, evidence: dict, repo: str) -> list[str]:
    errors = []
    for sha in sorted(set(SHA_IN_TEXT.findall(text))):
        if not gitops.commit_exists(repo, sha):
            errors.append(f"commit {sha} does not exist in the repo")
    for n in sorted(set(NUMBER_REF.findall(text)), key=int):
        if f"pr:{n}" not in evidence and f"issue:{n}" not in evidence:
            errors.append(f"#{n} was never fetched (no pr:{n} or issue:{n} evidence)")
    return errors


# Checks one claim: its evidence ids, then its text.
def claim_errors(claim: dict, evidence: dict, repo: str) -> list[str]:
    errors = [f"evidence id {eid!r} does not exist"
              for eid in claim["evidence_ids"] if eid not in evidence]
    return errors + text_errors(claim["text"], evidence, repo)


# Checks the whole story. Each error says where it is, so the writer can fix it on retry.
# Used by nodes.verify_citations.
def check_story(story: dict, evidence: dict, repo: str) -> list[str]:
    errors = [f"summary: {e}" for e in text_errors(story["summary"], evidence, repo)]
    for i, claim in enumerate(story["claims"], 1):
        errors += [f"claim {i} ({claim['text'][:60]!r}): {e}"
                   for e in claim_errors(claim, evidence, repo)]
    return errors


# Last resort after the retries run out (FR7.5): keep the claims that pass,
# move the failing ones to `unresolved`, and blank a summary that fails.
def drop_unverified(story: dict, evidence: dict, repo: str) -> dict:
    kept, unresolved = [], list(story["unresolved"])
    for claim in story["claims"]:
        if claim_errors(claim, evidence, repo):
            unresolved.append(f"Unverified claim removed: {claim['text']}")
        else:
            kept.append(claim)
    summary = story["summary"]
    if text_errors(summary, evidence, repo):
        summary = "Summary removed: it cited sources that could not be verified. See the claims below."
    return {**story, "summary": summary, "claims": kept, "unresolved": unresolved}