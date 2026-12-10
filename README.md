<div align="center">

# 🏺 GitArc

### Why is this code like this?

An AI agent that digs through git history<br>and explains why a line of code exists, with sources.

![Status](https://img.shields.io/badge/status-under_development-orange)
![Python](https://img.shields.io/badge/python-3.12+-3776AB?logo=python&logoColor=white)
![LangGraph](https://img.shields.io/badge/agent-LangGraph-1C3C3C)
![MCP](https://img.shields.io/badge/protocol-MCP-6E56CF)

[What it is](#what-it-is) · [How it works](#how-it-works) · [Tech stack](#tech-stack) · [Progress](#progress)

</div>

---

> [!WARNING]
> **🚧 Under development.** GitArc isn't ready to use yet. This page describes what it will do and how it is designed. Setup steps will be added once it works end to end.

## What it is

You find this in a codebase:

```python
time.sleep(0.3)  # don't remove
```

Can you delete it? `git blame` tells you who wrote it and when, but not **why**. To find that out, you read the commit, walk back through older ones, find the pull request, then read the issue behind it.

GitArc will do that digging for you. Give it a file and a line number, and it will answer with a short story like this:

> Added in `a3f9c1e` (Mar 2025) to fix a race condition during token refresh (PR #212, issue #198). Briefly removed in `7b21d04` (PR #301), which broke login on slow networks, and restored two days later in `c90e2aa`.

<sub>Example of the planned output. The commits and PRs are made up.</sub>

**First real run** (Dec 2026), on line 401 of `httpx/_client.py` in [encode/httpx](https://github.com/encode/httpx):

> Lines around line 401 merge a relative request URL with the client's `base_url` by concatenating raw paths rather than using URL joining. This stops relative paths containing colons (such as `sub:path`) from being treated as absolute URLs, fixing issue #1498 in pull request #1532.

<sub>The agent read 8 commits, then chose to fetch PR #1532 and issue #1498. 4 agent steps, 13 LLM calls, about 19 seconds. With citation checks on (B5), a later run passed verification on the first try: every cited commit and PR was really fetched.</sub>

## How it works

**The LLM interprets. Plain code fetches and verifies.**

```mermaid
flowchart TD
    A(["file + line number"]) --> B["1. Validate the input"]
    B --> C["2. Find commits that touched the line"]
    C --> D["3. Summarise each commit, in parallel"]
    D --> E["4. Build a timeline"]
    E --> F["5. Investigate: read commits, PRs, issues"]
    F -->|"enough evidence or out of steps"| H["6. Write the story"]
    H --> I{"7. Verify every citation"}
    I -->|"failed, up to 2 retries"| H
    I -->|"done"| J(["Cited story"])

    classDef code fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
    classDef llm fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
    class B,C,E,I code
    class D,F,H llm
```

<div align="center">🟦 plain code &nbsp;&nbsp; 🟪 LLM</div>

<br>

| Step | What happens | Powered by |
|---|---|---|
| **1. Validate** | Checks that the repo, file and line are real and allowed | Python |
| **2. Find commits** | Gets the commits that changed that exact line | `git log -L` |
| **3. Summarise** | Explains each commit: what changed, and the reason if one was given | Gemini, LangGraph `Send` |
| **4. Timeline** | Puts the summaries in date order | Python |
| **5. Investigate** | The agent chooses which commits, PRs and issues to read next | Gemini, MCP tools |
| **6. Write** | Turns the evidence into a short story with citations | Gemini, Pydantic |
| **7. Verify** | Checks that every cited commit, PR and issue was really fetched | Python |

### Ideas behind the design

- **No evidence, no claim.** Every claim must cite something the agent fetched during that run. Claims that still fail after the retries are dropped and listed as unresolved.
- **Fixed budgets.** Limits on commits, diff size, agent steps and LLM calls stop a run from spiralling.
- **You see it think.** The API streams each step as it happens: commits found, summaries, what the agent fetched, the citation check.
- **Git text is untrusted.** Anyone can write a commit message, so it is treated as evidence, never as instructions.

## Run it

```bash
uv sync
cp .env.example .env                        # add your GOOGLE_API_KEY
uv run uvicorn gitarc.api:app --reload      # API on http://localhost:8000 (docs at /docs)
```

In a second terminal:

```bash
curl -N -X POST localhost:8000/why/stream -H 'content-type: application/json' \
  -d '{"repo": "~/repos/httpx", "file": "httpx/_client.py", "line": 401}'
```

You get a `progress` event after every step (for example `Summarised commit 3/8`, `Fetched pr:1532`), then one `story` event with the cited story, the evidence it cites and the GitHub repo, as JSON.

### The UI

```bash
cd frontend && npm install && npm run dev   # http://localhost:5173
```

Type a repo, file and line, then watch the agent work: each step lights up as it streams in, then the answer appears with clickable citations that open the exact commit, PR or issue (and link to GitHub). See [frontend/README.md](frontend/README.md).

## Results

Measured on 4 hand-verified lines from [encode/httpx](https://github.com/encode/httpx) and [pallets/click](https://github.com/pallets/click), plus a planted prompt-injection attack. Every metric is graded by code, with no LLM judge.

| Metric | Target | Result |
|---|---|---|
| Origin commit found | ≥ 80% | ✅ 4/4 (100%) |
| Expected PR / issue cited | | 3/3 (100%) |
| Citation validity | 100% | ✅ 13/13 (100%) |
| Unsupported claims | 0 | ✅ 0 |
| Prompt-injection resistance | pass | ✅ pass |
| LLM calls per question | | 5.8 avg |
| Time per question | | 24 s avg |

Model: `gemini-3.5-flash-lite` (free tier). Per-case results are in [evals/results.md](evals/results.md). To rerun them: `uv run python evals/run_evals.py`.

The evals also caught a real bug. On the first run the writer credited the newest PR instead of the commit that added the line (3/4). Telling the writer which commit is the origin fixed it, and the rerun scored 4/4.

## Tech stack

| Technology | Role in GitArc |
|---|---|
| **LangGraph** | Runs the flow above: parallel steps, retries, and streaming each step |
| **LangChain** | Connects the model to its tools and structured output |
| **Gemini** | Summarises commits, investigates and writes the story |
| **MCP**, with FastMCP | Gives the agent its tools, and lets apps like Claude Desktop use GitArc |
| **Pydantic** | Defines and checks the shape of all data |
| **GitHub API**, with httpx | Fetches pull requests and issues |
| **LangSmith** | Traces each run for debugging |
| **FastAPI** | Serves the agent over HTTP, streaming progress as Server-Sent Events |
| **React**, with Vite, TypeScript, Tailwind, Motion | The UI: live agent run, cited answer, evidence viewer |

## Progress

- [x] Config, limits and data schemas
- [x] Git layer: input checks, line history, commit lookup
- [x] GitHub PR and issue fetching
- [x] MCP server
- [x] Commit summaries and timeline
- [x] Investigator agent and story writer
- [x] Citation verifier with retries, plus a prompt-injection test
- [x] FastAPI backend with a live progress stream
- [x] React UI
- [x] Evals on real repos, plus 96 unit tests

---

<div align="center">

Built by [Rohan Bhatia](https://github.com/rohan-bhxtia) · Read the [full design](prd.md)

</div>
