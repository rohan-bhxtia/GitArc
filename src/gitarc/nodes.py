# all your actual work functions are written here
 
from __future__ import annotations

import re

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.types import Send
from pydantic import BaseModel, Field

from gitarc import config, gitops, llm, prompts
from gitarc.schemas import CommitSummary
from gitarc.state import State, SummaryTask

REF_RE = re.compile(r"#(\d{1,7})\b")


def commit_eid(sha: str) -> str:
    """Evidence id for a commit, e.g. 'commit:6cb1672459b0'."""
    return f"commit:{sha[:12]}"


# ---------------------------------------------------------------- 1. validate (no LLM)

def validate_target(state: State) -> dict:
    try:
        repo, rel, start, end = gitops.validate_target(
            state["repo"], state["file"], state["start"], state.get("end"))
        gh = gitops.github_remote(repo)
    except gitops.GitOpsError as e:
        return {"error": str(e)}
    return {
        "repo": str(repo), "file": rel, "start": start, "end": end, "error": None,
        "github": gh.model_dump() if gh else None,
        "step_budget": state.get("step_budget") or config.INVESTIGATOR_STEPS,
        "steps_used": 0, "extended": False, "done": False, "resolved": False, "retries": 0,
    }


def route_after_validate(state: State) -> str:
    return "end" if state.get("error") else "line_history"


# ---------------------------------------------------------------- 2. line history (no LLM)

def commit_text(c: dict) -> str:
    return (f"commit {c['sha']}\nAuthor: {c['author']}\nDate: {c['date']}\n\n"
            f"{c['subject']}\n\n{c['body']}\n\n{c['diff']}").strip()

#inds all Git commits that modified a particular file and line range.
def line_history(state: State) -> dict:
    commits = [c.model_dump() for c in
               gitops.line_history(state["repo"], state["file"], state["start"], state["end"])]
    # Every commit we fetched becomes citable evidence.
    evidence = {commit_eid(c["sha"]): {"id": commit_eid(c["sha"]), "kind": "commit",
                                       "ref": c["sha"], "content": commit_text(c)}
                for c in commits}
    return {"commits": commits, "evidence": evidence}


def fan_out(state: State):
    """Map step: one parallel summarize_commit branch per commit."""
    if not state.get("commits"):
        return "build_timeline"
    return [Send("summarize_commit", {"commit": c, "file": state["file"]})
            for c in state["commits"]]


# ---------------------------------------------------------------- 3. summarize (LLM, parallel)

class SummaryOut(BaseModel):
    """What we ask Gemini to fill in for one commit (structured output)."""

    what_changed: str
    stated_reason: str | None = None
    referenced_prs: list[int] = Field(default_factory=list)
    referenced_issues: list[int] = Field(default_factory=list)


async def summarize_commit(task: SummaryTask) -> dict:
    c = task["commit"]
    # Numbers that really appear in the commit message. The LLM may not add others.
    real_refs = sorted({int(n) for n in REF_RE.findall(f"{c['subject']}\n{c['body']}")})
    msgs = [
        SystemMessage(prompts.SUMMARIZE_SYSTEM),
        HumanMessage(f"Target file: {task['file']}\n\n"
                     + prompts.wrap(commit_eid(c["sha"]), commit_text(c))),
    ]
    notes = []
    try:
        out = await llm.get_model().with_structured_output(SummaryOut).ainvoke(msgs)
    except Exception as e:  # rate limit, bad JSON... keep going without the LLM
        out = SummaryOut(what_changed=c["subject"])
        notes.append(f"summary for {c['sha'][:10]} fell back to the commit subject ({type(e).__name__})")

    prs = [n for n in out.referenced_prs if n in real_refs]
    issues = [n for n in out.referenced_issues if n in real_refs and n not in prs]
    if not prs and not issues:
        prs = real_refs  # e.g. "Fix x (#212)": assume a squash-merge PR number
    summary = CommitSummary(sha=c["sha"], what_changed=out.what_changed,
                            stated_reason=out.stated_reason,
                            referenced_prs=prs, referenced_issues=issues)
    return {"summaries": [summary.model_dump() | {"date": c["date"]}],
            "llm_calls": 1, "notes": notes}


# ---------------------------------------------------------------- 4. timeline (reduce, no LLM)

def build_timeline(state: State) -> dict:
    timeline = []
    for s in sorted(state.get("summaries", []), key=lambda s: s["date"]):  # oldest first
        event = s["what_changed"]
        if s.get("stated_reason"):
            event += f" Stated reason: {s['stated_reason']}"
        refs = [f"PR #{n}" for n in s["referenced_prs"]] + [f"issue #{n}" for n in s["referenced_issues"]]
        if refs:
            event += f" (references {', '.join(refs)})"
        timeline.append({"sha": s["sha"], "date": s["date"], "event": event,
                         "evidence_ids": [commit_eid(s["sha"])]})
    return {"timeline": timeline}


def timeline_text(timeline: list[dict]) -> str:
    return "\n".join(f"- {t['date'][:10]} {t['sha'][:12]}: {t['event']}" for t in timeline) or "(no commits)"