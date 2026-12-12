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

# C6: "src/app.py:42" or "url.js:1-6" written in a claim.
FILE_LINE = re.compile(r"([\w./-]+\.\w+):(\d+)")

# C6: which evidence each section may cite. History never cites code, code never cites history.
HISTORY_KINDS = ("commit", "pr", "issue")
CODE_KINDS = ("code",)
CODE_PARTS = ("what_it_does", "if_removed", "importance_reasons")


# C6: every file:line in the text must be a real file and a real line.
def file_line_errors(text: str, repo: str) -> list[str]:
    errors, root = [], gitops.resolve_repo(repo)
    for path, line in sorted(set(FILE_LINE.findall(text))):
        try:
            n = gitops.count_lines(root, gitops.resolve_file(root, path))
        except gitops.GitOpsError:
            errors.append(f"file {path} does not exist in the repo")
            continue
        if not 1 <= int(line) <= n:
            errors.append(f"{path}:{line} is past the end of the file ({n} lines)")
    return errors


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
    return errors + file_line_errors(text, repo)


# Checks one claim: its evidence ids, that they belong to its section (C6), then its text.
def claim_errors(claim: dict, evidence: dict, repo: str, kinds=HISTORY_KINDS) -> list[str]:
    errors = []
    for eid in claim["evidence_ids"]:
        if eid not in evidence:
            errors.append(f"evidence id {eid!r} does not exist")
        elif evidence[eid].get("kind", eid.split(":")[0]) not in kinds:
            errors.append(f"evidence id {eid!r} belongs to the other section")
    return errors + text_errors(claim["text"], evidence, repo)


# The claims of a story, each with its label and the evidence kinds it may cite.
def sections(story: dict):
    yield "claim", story["claims"], HISTORY_KINDS
    for part in CODE_PARTS:
        yield part, (story.get("code") or {}).get(part, []), CODE_KINDS


# Checks the whole story. Each error says where it is, so the writer can fix it on retry.
# Used by nodes.verify_citations.
def check_story(story: dict, evidence: dict, repo: str) -> list[str]:
    errors = [f"summary: {e}" for e in text_errors(story["summary"], evidence, repo)]
    for label, claims, kinds in sections(story):
        for i, claim in enumerate(claims, 1):
            errors += [f"{label} {i} ({claim['text'][:60]!r}): {e}"
                       for e in claim_errors(claim, evidence, repo, kinds)]
    return errors


# Last resort after the retries run out (FR7.5): keep the claims that pass,
# move the failing ones to `unresolved`, and blank a summary that fails.
def drop_unverified(story: dict, evidence: dict, repo: str) -> dict:
    story = {**story, "unresolved": list(story["unresolved"])}
    if story.get("code"):
        story["code"] = dict(story["code"])
    for label, claims, kinds in list(sections(story)):
        kept = []
        for claim in claims:
            if claim_errors(claim, evidence, repo, kinds):
                story["unresolved"].append(f"Unverified claim removed: {claim['text']}")
            else:
                kept.append(claim)
        if label == "claim":
            story["claims"] = kept
        elif story.get("code"):
            story["code"][label] = kept
    if text_errors(story["summary"], evidence, repo):
        story["summary"] = "Summary removed: it cited sources that could not be verified. See the claims below."
    return story