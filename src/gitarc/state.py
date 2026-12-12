# defines what information the agent carries during a run, 
# and how updates to each piece get combined.

from __future__ import annotations

from operator import add
from typing import Annotated, Any, TypedDict

from langgraph.graph.message import add_messages


def merge(a: dict | None, b: dict | None) -> dict:
    """Reducer for `evidence`: writers add keys, never wipe."""
    return {**(a or {}), **(b or {})}


class State(TypedDict, total=False):
    
    # input
    repo: str
    file: str
    start: int
    end: int
    interactive: bool
    error: str | None

    # history (B3)
    github: dict | None
    commits: list[dict]
    summaries: Annotated[list[dict], add]       # parallel branches append safely
    timeline: list[dict]
    history_quality: dict | None                 # C2: {level: strong|weak|none, reason, weak_shas}
    evidence: Annotated[dict[str, dict], merge]

    # investigation (B4-B6)
    messages: Annotated[list[Any], add_messages]
    steps_used: int
    step_budget: int
    extended: bool
    done: bool
    resolved: bool
    notes: Annotated[list[str], add]
    llm_calls: Annotated[int, add]              # each LLM node returns 1

    # output (B4-B5)
    story: dict | None
    verify_errors: list[str]
    retries: int


class SummaryTask(TypedDict):
    """Payload sent to each parallel summarize_commit branch."""

    commit: dict
    file: str