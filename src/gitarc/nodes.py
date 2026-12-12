# all your actual work functions are written here
 
from __future__ import annotations

import json
import re

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.types import Send
from pydantic import BaseModel, Field

from gitarc import codeintel, config, gitops, llm, mcp_client, prompts, verify
from gitarc.history_quality import rate_history
from gitarc.schemas import Claim, CodeAnalysis, CommitSummary, Story
from gitarc.state import State, SummaryTask


# Matches "#123"-style PR/issue numbers in commit messages.
REF_RE = re.compile(r"#(\d{1,7})\b")


# Makes the evidence id for a commit, e.g. 'commit:6cb1672459b0'.
# Used everywhere a commit is stored or cited: line_history, summarize_commit,
# build_timeline and _to_evidence.
def commit_eid(sha: str) -> str:
    return f"commit:{sha[:12]}"


# ---------------------------------------------------------------- 1. validate (no LLM)

# First node of the graph. Checks the repo, file and line range are valid
# (gitops.validate_target) and finds the GitHub remote if there is one.
# Sets up the starting state: step budget, counters and flags.
# On a bad target it returns an error and route_after_validate ends the run.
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


# Router after validate_target: stop if there was an error, else go to line_history.
def route_after_validate(state: State) -> str:
    return "end" if state.get("error") else "line_history"


# ---------------------------------------------------------------- 2. line history (no LLM)

# Formats one commit (header, message, diff) as plain text like `git show`.
# Used for evidence content in line_history and as LLM input in summarize_commit.
def commit_text(c: dict) -> str:
    return (f"commit {c['sha']}\nAuthor: {c['author']}\nDate: {c['date']}\n\n"
            f"{c['subject']}\n\n{c['body']}\n\n{c['diff']}").strip()

# Finds all commits that touched the target lines (gitops.line_history, `git log -L`).
# Stores them in state and records each one as citable evidence.
# Next step: fan_out sends each commit to summarize_commit.
def line_history(state: State) -> dict:
    commits = [c.model_dump() for c in
               gitops.line_history(state["repo"], state["file"], state["start"], state["end"])]
    # Every commit we fetched becomes citable evidence.
    evidence = {commit_eid(c["sha"]): {"id": commit_eid(c["sha"]), "kind": "commit",
                                       "ref": c["sha"], "content": commit_text(c)}
                for c in commits}
    return {"commits": commits, "evidence": evidence}


# Map step: starts one parallel summarize_commit branch per commit (LangGraph Send).
# With no commits it skips straight to build_timeline.
def fan_out(state: State):
    if not state.get("commits"):
        return "build_timeline"
    return [Send("summarize_commit", {"commit": c, "file": state["file"]})
            for c in state["commits"]]


# ---------------------------------------------------------------- 3. summarize (LLM, parallel)

# What we ask Gemini to fill in for one commit (structured output).
# summarize_commit turns it into a CommitSummary (schemas.py).
class SummaryOut(BaseModel):
    what_changed: str
    stated_reason: str | None = None
    # C2: does the message (subject/body) say WHY, not just WHAT? Judged by the LLM, no word lists.
    explains_why: bool = False
    referenced_prs: list[int] = Field(default_factory=list)
    referenced_issues: list[int] = Field(default_factory=list)


# Runs in parallel, once per commit (started by fan_out).
# Asks the LLM (llm.py) what the commit changed and why, using prompts.SUMMARIZE_SYSTEM.
# Keeps only PR/issue numbers that really appear in the commit message.
# If the LLM fails, it falls back to the commit subject.
# Results are merged into state["summaries"] and read by build_timeline.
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
                            explains_why=out.explains_why and bool(out.stated_reason),
                            referenced_prs=prs, referenced_issues=issues)
    return {"summaries": [summary.model_dump() | {"date": c["date"]}],
            "llm_calls": 1, "notes": notes}


# ---------------------------------------------------------------- 4. timeline (reduce, no LLM)

# Reduce step: runs after all summarize_commit branches finish.
# Sorts the summaries oldest first and turns each into one timeline event,
# with its stated reason and PR/issue references.
# The timeline is shown to the investigator in _first_question.
# C2: also rates the whole history (strong / weak / none) with history_quality.rate_history.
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
    return {"timeline": timeline, "history_quality": rate_history(state.get("summaries", []))}


# Formats the timeline as one line per commit for the LLM prompt.
# Used by _first_question.
def timeline_text(timeline: list[dict]) -> str:
    return "\n".join(f"- {t['date'][:10]} {t['sha'][:12]}: {t['event']}" for t in timeline) or "(no commits)"




# ---------------------------------------------------------------- 4b. code context (no LLM)

# Makes the evidence id for code, e.g. 'code:src/app.py:10-24' or 'code:src/app.py:42'.
def code_eid(path: str, start: int, end: int | None = None) -> str:
    return f"code:{path}:{start}" if end in (None, start) else f"code:{path}:{start}-{end}"


# C4: reads the code around the target lines (codeintel.code_context) and saves it
# as citable evidence: the enclosing block (with the file's imports) and every usage.
def code_context(state: State) -> dict:
    try:
        ctx = codeintel.code_context(state["repo"], state["file"], state["start"], state["end"])
    except gitops.GitOpsError as e:
        return {"notes": [f"Code context failed: {e}"]}
    b = ctx["block"]
    evidence = {code_eid(ctx["file"], b["start"], b["end"]): {
        "kind": "code", "ref": f"{ctx['file']}:{b['start']}-{b['end']}",
        "content": "Imports:\n" + ("\n".join(ctx["imports"]) or "(none)")
                   + f"\n\nEnclosing block:\n{b['text']}"}}
    for name, usages in ctx["usages"].items():
        for u in usages:
            evidence[code_eid(u["file"], u["line"])] = {
                "kind": "code", "ref": f"{u['file']}:{u['line']}",
                "content": f"Uses {name}:\n{u['line']:>5} | {u['text']}"}
    for eid, ev in evidence.items():
        ev["id"] = eid
    return {"evidence": evidence}


# ---------------------------------------------------------------- 5. investigator (LLM, ReAct)

EVIDENCE_CHARS = 6000  # how much of one tool result Gemini sees


# Builds the investigator's opening message: the question, whether GitHub is
# available, the remaining step budget, and the timeline.
# Used by investigator on its first round only.
def _first_question(state: State) -> HumanMessage:
    gh = state.get("github")
    q = state.get("history_quality") or {"level": "none", "reason": ""}
    code = [e["id"] for e in state.get("evidence", {}).values() if e["kind"] == "code"]
    return HumanMessage(
        f"Question: why do lines {state['start']}-{state['end']} of {state['file']} exist?\n"
        f"GitHub: {'available' if gh else 'not available (local git only)'}\n"
        f"History quality: {q['level']}. {q['reason']}\n"
        f"Code already read: {', '.join(code) or '(none)'}\n"
        f"Step budget: {state['step_budget'] - state.get('steps_used', 0)} tool rounds.\n\n"
        "Timeline (oldest first), derived from untrusted commit text:\n"
        + prompts.wrap("timeline", timeline_text(state.get("timeline", []))))


# The agent node (ReAct loop). Gets the allowed tools from mcp_client.list_agent_tools
# and asks the LLM what to look at next.
# If the LLM calls finish, or answers with no tool calls, it marks the run done.
# Otherwise its tool calls are run by the tools node.
# Stops early if the LLM call cap (config.MAX_LLM_CALLS) is reached or the call fails.
async def investigator(state: State) -> dict:
    # Keep 1 LLM call in reserve for write_story.
    if state.get("llm_calls", 0) >= config.MAX_LLM_CALLS - 1:
        return {"done": True, "resolved": False, "notes": ["Investigation stopped: LLM call cap reached."]}
    tools = await mcp_client.list_agent_tools(has_github=bool(state.get("github")))
    new_msgs = [] if state.get("messages") else [_first_question(state)]
    history = [SystemMessage(prompts.INVESTIGATOR_SYSTEM), *state.get("messages", []), *new_msgs]
    try:
        ai: AIMessage = await llm.get_model().bind_tools(tools).ainvoke(history)
    except Exception as e:  # rate limit, timeout... write the story with what we have
        return {"messages": new_msgs, "done": True, "resolved": False, "llm_calls": 1,
                "notes": [f"Investigator LLM call failed ({type(e).__name__}); used the timeline only."]}

    update = {"messages": [*new_msgs, ai], "llm_calls": 1,
              "steps_used": state.get("steps_used", 0) + 1}
    calls = ai.tool_calls or []
    fin = next((c for c in calls if c["name"] == "finish"), None)
    if fin:
        note = fin["args"].get("note")
        update |= {"done": True, "resolved": bool(fin["args"].get("resolved")),
                   "notes": [f"Investigator: {note}"] if note else []}
        # Answer every call so the message history stays valid for Gemini.
        update["messages"] += [ToolMessage("ok" if c is fin else "skipped: finished",
                                           tool_call_id=c["id"]) for c in calls]
    elif not calls:  # plain text answer = it thinks it's done
        update |= {"done": True, "resolved": True}
    return update


# Router after investigator: go to write_story when done, else run the tools.
def route_after_investigator(state: State) -> str:
    return "write_story" if state.get("done") else "tools"


# ---------------------------------------------------------------- 6. tools (MCP, no LLM)

# Turns one tool result into an evidence record with a citable id
# (commit:<sha>, pr:<n> or issue:<n>). Used by the tools node.
def _to_evidence(name: str, data: dict) -> dict:
    if name == "show_commit":
        return {"id": commit_eid(data["sha"]), "kind": "commit", "ref": data["sha"],
                "content": data["text"]}
    if name == "read_code":  # C4
        eid = code_eid(data["file"], data["start"], data["end"])
        return {"id": eid, "kind": "code", "ref": eid[5:], "content": data["text"]}
    if name == "find_usages":  # C4
        eid = f"code:usages:{data['name']}"
        return {"id": eid, "kind": "code", "ref": data["name"],
                "content": "\n".join(f"{u['file']}:{u['line']}: {u['text']}" for u in data["usages"])
                           or "(no usages)"}
    kind = "pr" if name == "fetch_pr" else "issue"
    return {"id": f"{kind}:{data['number']}", "kind": kind, "ref": str(data["number"]),
            "content": json.dumps(data, indent=1)}


# Runs the investigator's tool calls on the MCP server (mcp_server.py).
# Uses mcp_client: make_client to connect, inject for safe arguments, call to run.
# Each result is saved as evidence and sent back to the LLM as a ToolMessage;
# errors are sent back as text so the agent can try something else.
async def tools(state: State) -> dict:
    ai = state["messages"][-1]
    out_msgs, evidence = [], {}
    async with mcp_client.make_client() as client:
        for call in ai.tool_calls:
            try:
                args = mcp_client.inject(call["name"], call["args"], state)
                data = await mcp_client.call(client, call["name"], args)
            except Exception as e:  # unknown tool, bad number...
                data = {"error": f"{type(e).__name__}: {e}"}
            if "error" in data:
                out_msgs.append(ToolMessage(f"Tool error: {data['error']}", tool_call_id=call["id"]))
                continue
            ev = _to_evidence(call["name"], data)
            evidence[ev["id"]] = ev
            out_msgs.append(ToolMessage(prompts.wrap(ev["id"], ev["content"][:EVIDENCE_CHARS]),
                                        tool_call_id=call["id"]))
    return {"messages": out_msgs, "evidence": evidence}


# Router after tools: back to investigator while there is step budget left,
# else go to write_story.
def route_after_tools(state: State) -> str:
    # B6 will add "dig deeper?" here instead of stopping.
    return "investigator" if state.get("steps_used", 0) < state["step_budget"] else "write_story"


# ---------------------------------------------------------------- 7. write_story (LLM, structured)

# What we ask Gemini to fill in for the final answer (structured output).
# write_story turns it into a Story (schemas.py); each Claim must cite evidence ids.
class WriterOut(BaseModel):
    summary: str
    claims: list[Claim] = Field(default_factory=list)       # "Why it exists (from history)"
    # C5: "What it does (from code)". Not optional: Gemini rejects anyOf/null schemas.
    code: CodeAnalysis = Field(default_factory=CodeAnalysis)
    unresolved: list[str] = Field(default_factory=list)


# Backup story built without the LLM: one claim per timeline entry, each citing its commit.
# Used by write_story when the LLM call cap is reached or the writer call fails.
def _fallback_story(state: State, why: str) -> dict:
    claims = [{"text": f"{t['date'][:10]}: commit {t['sha'][:10]}: {t['event']}",
               "evidence_ids": t["evidence_ids"]} for t in state.get("timeline", [])]
    return {"summary": f"No written story ({why}). Commit timeline only.", "claims": claims,
            "unresolved": ["Why these lines exist was not synthesised."]}


# Final node. Reached from route_after_investigator or route_after_tools.
# Gives the LLM (prompts.WRITER_SYSTEM) the timeline, investigator notes and all
# evidence collected so far, and asks for a summary with cited claims.
# Falls back to _fallback_story if the LLM can't be used, adds an "unresolved"
# note if the investigator didn't confirm the reason, and returns the Story.
async def write_story(state: State) -> dict:
    evidence = state.get("evidence", {})
    ev_text = "\n\n".join(prompts.wrap(e["id"], e["content"][:EVIDENCE_CHARS])
                          for e in evidence.values())
    q = state.get("history_quality") or {"level": "none", "reason": ""}
    msgs = [SystemMessage(prompts.WRITER_SYSTEM), HumanMessage("\n\n".join([
        f"Explain why lines {state['start']}-{state['end']} of {state['file']} exist.",
        f"History quality: {q['level']}. {q['reason']}",
        f"Valid evidence ids: {', '.join(evidence) or '(none)'}",
        origin_text(state.get("commits", [])),
        "Timeline (oldest first):\n" + prompts.wrap("timeline", timeline_text(state.get("timeline", []))),
        "Investigator notes:\n" + ("\n".join(state.get("notes", [])) or "(none)"),
        "Evidence:\n" + (ev_text or "(none)"),
    ]))]
    if state.get("verify_errors"):  # B5: a retry. Tell the writer exactly what failed.
        msgs.append(HumanMessage("Your previous story failed the citation check:\n- "
                                 + "\n- ".join(state["verify_errors"])
                                 + "\nWrite it again. Fix or remove every claim listed above."))    
    calls = 0
    if state.get("llm_calls", 0) >= config.MAX_LLM_CALLS:
        story = _fallback_story(state, "LLM call cap reached")
    else:
        calls = 1
        try:
            story = (await llm.get_model().with_structured_output(WriterOut).ainvoke(msgs)).model_dump()
        except Exception as e:  # rate limit, bad JSON...
            story = _fallback_story(state, f"writer failed: {type(e).__name__}")
            story["unresolved"].append(f"Writer error: {str(e)[:300]}")  # the real reason, for debugging
    if not state.get("resolved"):
        story["unresolved"].append("The investigator did not confirm the reason with evidence.")
    story["timeline"] = state.get("timeline", [])
    story["history_quality"] = state.get("history_quality")
       # Story() checks the shape (e.g. every claim cites at least one id). verify_citations checks the ids are real.
    return {"story": Story(**story).model_dump(), "llm_calls": calls}


# B8: names the origin, the oldest commit line_history found, for the writer.
# Evals showed the writer sometimes credited the newest PR and skipped the origin.
# If the history hit MAX_COMMITS, the real origin may be older, so it says so.
def origin_text(commits: list[dict]) -> str:
    if not commits:
        return "Origin: unknown (no commits found)."
    c = commits[-1]  # line_history is newest first
    capped = len(commits) >= config.MAX_COMMITS
    return (f"Origin: {commit_eid(c['sha'])} ({c['date'][:10]}) is the oldest commit that "
            f"touched these lines{' that we fetched; older history was cut off' if capped else ''}.")


# ---------------------------------------------------------------- 8. verify_citations (no LLM)

# Runs after write_story. Checks every citation with verify.check_story.
# Pass -> END. Fail -> back to write_story with the errors (max MAX_VERIFY_RETRIES times).
# Still failing after that -> drop the bad claims into `unresolved` and END.
def verify_citations(state: State) -> dict:
    story, evidence = state["story"], state.get("evidence", {})
    errors = verify.check_story(story, evidence, state["repo"])
    if not errors:
        return {"verify_errors": []}
    retries = state.get("retries", 0)
    if retries < config.MAX_VERIFY_RETRIES and state.get("llm_calls", 0) < config.MAX_LLM_CALLS:
        return {"verify_errors": errors, "retries": retries + 1}
    return {"story": verify.drop_unverified(story, evidence, state["repo"]), "verify_errors": []}


# Router after verify_citations: errors left means "try again", else we're done.
def route_after_verify(state: State) -> str:
    return "write_story" if state.get("verify_errors") else "end"