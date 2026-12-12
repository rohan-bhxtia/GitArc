"""C2: is the commit history good enough to explain WHY the lines exist?

No word lists. While summarising each commit (summarize_commit, an LLM call we
already make), the LLM also answers one question: does this message explain
WHY the change was made, or only WHAT changed? That works for any wording and
any language. This file turns those per-commit answers into one rating for
the whole history. Pure code, no extra LLM call.
"""

from __future__ import annotations


# Rates the history of the target lines from the commit summaries.
#   none   - no commits found (e.g. a file that isn't committed yet)
#   weak   - the origin commit doesn't explain why, and no commit links a PR/issue
#            (a linked PR/issue may hold the reason, so that still counts as strong)
#   strong - otherwise
def rate_history(summaries: list[dict]) -> dict:
    if not summaries:
        return {"level": "none", "weak_shas": [],
                "reason": "No commits touched these lines, so there is no history to explain them."}
    ordered = sorted(summaries, key=lambda s: s["date"])      # oldest (origin) first
    weak_shas = [s["sha"] for s in ordered if not s.get("explains_why")]
    origin_explains = bool(ordered[0].get("explains_why"))
    has_links = any(s["referenced_prs"] or s["referenced_issues"] for s in ordered)
    n, k = len(ordered), len(weak_shas)
    if not origin_explains and not has_links:
        return {"level": "weak", "weak_shas": weak_shas,
                "reason": (f"{k} of {n} commit message{'s' if n > 1 else ''} for these lines "
                           "say what changed but not why, and none links a PR or issue. "
                           "The history alone can't explain why this code exists.")}
    return {"level": "strong", "weak_shas": weak_shas,
            "reason": f"{n - k} of {n} commit messages explain the change"
                      + (", and the history links PRs/issues." if has_links else ".")}
