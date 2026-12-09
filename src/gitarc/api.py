"""HTTP API for the React UI. GET /health, and POST /why/stream:
live progress as Server-Sent Events, then the story."""

from __future__ import annotations

from collections.abc import AsyncIterable

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel, Field

from gitarc import config
from gitarc.graph import build_graph

app = FastAPI(title="gitarc", version="0.1.0")
# Lets the React dev server (another origin) call this API from the browser.
app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS,
                   allow_methods=["GET", "POST"], allow_headers=["*"])

RUN_CONFIG = {"max_concurrency": config.MAX_PARALLEL_LLM, "recursion_limit": 50}


# The request body. FastAPI validates it before any git or LLM work.
class WhyRequest(BaseModel):
    repo: str = Field(examples=["~/repos/httpx"])
    file: str = Field(examples=["httpx/_client.py"])
    line: int = Field(ge=1, examples=[401])
    end_line: int | None = Field(None, ge=1)


# Request -> the graph's starting state.
def to_inputs(req: WhyRequest) -> dict:
    return {"repo": req.repo, "file": req.file, "start": req.line, "end": req.end_line,
            "llm_calls": 0}


# Final graph state -> what the UI gets back.
def to_result(out: dict) -> dict:
    return {"story": out["story"], "evidence_ids": list(out.get("evidence", {})),
            "notes": out.get("notes", []), "llm_calls": out.get("llm_calls", 0),
            "steps_used": out.get("steps_used", 0), "retries": out.get("retries", 0)}


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "model": config.MODEL_NAME}


# One short, human line per graph step, for the UI's progress list.
def progress(node: str, update: dict, n_commits: int, n_done: int) -> str:
    if node == "validate_target":
        return update.get("error") or "Target checked"
    if node == "line_history":
        return f"Found {len(update.get('commits', []))} commits that touched these lines"
    if node == "summarize_commit":
        return f"Summarised commit {n_done}/{n_commits} ({update['summaries'][0]['sha'][:10]})"
    if node == "build_timeline":
        return f"Built a timeline of {len(update.get('timeline', []))} events"
    if node == "investigator":
        msg = (update.get("messages") or [None])[-1]
        calls = [c for c in (getattr(msg, "tool_calls", None) or []) if c["name"] != "finish"]
        if calls:
            return "Investigator asks for " + ", ".join(
                f"{c['name']}({', '.join(str(v) for v in c['args'].values())})" for c in calls)
        return "Investigator finished"
    if node == "tools":
        got = list(update.get("evidence", {}))
        return "Fetched " + ", ".join(got) if got else "Tool call failed"
    if node == "write_story":
        return "Wrote the story"
    if node == "verify_citations":
        errors = update.get("verify_errors")
        return f"{len(errors)} citation problem(s), rewriting" if errors else "Citations checked"
    return node


# Runs the graph and streams it: a "progress" event after every graph step,
# then one "story" event (or an "error" event). The UI reads it with fetch().
@app.post("/why/stream", response_class=EventSourceResponse)
async def why_stream(req: WhyRequest) -> AsyncIterable[ServerSentEvent]:
    n_commits = n_done = 0
    final: dict = {}
    try:
        async for mode, chunk in build_graph().astream(
                to_inputs(req), RUN_CONFIG, stream_mode=["updates", "values"]):
            if mode == "values":            # full state after each step; keep the last one
                final = chunk
                continue
            for node, update in chunk.items():
                update = update or {}
                if node == "line_history":
                    n_commits = len(update.get("commits", []))
                if node == "summarize_commit":
                    n_done += 1
                yield ServerSentEvent(event="progress", data={
                    "node": node, "message": progress(node, update, n_commits, n_done)})
    except Exception as e:  # never leave the UI hanging
        yield ServerSentEvent(event="error", data={"detail": f"{type(e).__name__}: {e}"})
        return
    if final.get("error"):
        yield ServerSentEvent(event="error", data={"detail": final["error"]})
    else:
        yield ServerSentEvent(event="story", data=to_result(final))
