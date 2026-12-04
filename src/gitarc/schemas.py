"""Pydantic v2 schemas shared by git ops, the MCP server and the graph."""

from __future__ import annotations  # treat type hints as text, so classes can be referenced before they're defined
from typing import Literal  # restrict a field to a fixed set of values
from pydantic import BaseModel, Field  # BaseModel validates data; Field adds defaults and rules


# What: one commit from git history.
# Why: gives every step the same commit shape instead of raw git text.
class CommitRef(BaseModel):
    """One commit that touched the target lines."""

    sha: str  # commit hash, its unique ID
    author: str  # who wrote it
    date: str  # when, in ISO 8601
    subject: str  # first line of the commit message
    body: str = ""  # rest of the message, often empty
    diff: str = Field("", description="Hunks for the target lines only, truncated")  # the code change itself
    diff_truncated: bool = False  # True if the diff was cut short


# What: a GitHub repo's owner and name.
# Why: needed to fetch PRs and issues from the GitHub API.
class GitHubRepo(BaseModel):
    owner: str  # user or org, e.g. "langchain-ai"
    repo: str  # repo name, e.g. "langgraph"


# What: the LLM's summary of one commit.
# Why: forces structured output, so code can read it without parsing prose.
class CommitSummary(BaseModel):
    """LLM output for one commit."""

    sha: str  # which commit this summarises
    what_changed: str  # the change in plain words
    stated_reason: str | None = None  # why, if the commit says so; else None
    referenced_prs: list[int] = Field(default_factory=list)  # PR numbers mentioned, to fetch later
    referenced_issues: list[int] = Field(default_factory=list)  # issue numbers mentioned, to fetch later


# What: one event in the code's history.
# Why: summaries are merged into a list of these, in date order.
class TimelineEntry(BaseModel):
    sha: str  # commit behind the event
    date: str  # when it happened
    event: str  # what happened
    evidence_ids: list[str] = Field(default_factory=list)  # IDs of supporting Evidence


# What: one commit, PR or issue the agent fetched.
# Why: citations are checked against these, so the LLM can't invent sources.
class Evidence(BaseModel):
    """Anything the agent actually retrieved. Claims must cite these."""

    id: str  # unique ID that claims cite, e.g. "commit:a3f9c1e12345", "pr:212", "issue:198"
    kind: Literal["commit", "pr", "issue"]  # source type, only these three allowed
    ref: str  # full SHA, or the number as a string
    content: str  # raw text as fetched (untrusted)


# What: one statement in the final story.
# Why: ties each statement to the evidence behind it.
class Claim(BaseModel):
    text: str  # the statement
    evidence_ids: list[str] = Field(min_length=1)  # at least one ID: no evidence, no claim


# What: the finished answer to "why is this code like this?".
# Why: one shape for both the CLI and the MCP server to return.
class Story(BaseModel):
    """Final output."""

    summary: str  # short answer
    claims: list[Claim] = Field(default_factory=list)  # cited statements
    timeline: list[TimelineEntry] = Field(default_factory=list)  # history in date order
    unresolved: list[str] = Field(default_factory=list)  # what couldn't be answered or verified
