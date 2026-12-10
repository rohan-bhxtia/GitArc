<div align="center">

# 🏺 GitArc

### Why is this code like this?

An AI agent that digs through git history<br>and explains why a line of code exists, with sources you can check.

![Status](https://img.shields.io/badge/status-working_MVP-34f5a5)
![Python](https://img.shields.io/badge/python-3.12+-3776AB?logo=python&logoColor=white)
![LangGraph](https://img.shields.io/badge/agent-LangGraph-1C3C3C)
![MCP](https://img.shields.io/badge/protocol-MCP-6E56CF)
![Tests](https://img.shields.io/badge/tests-96_passing-34f5a5)
![Evals](https://img.shields.io/badge/evals-origin_4%2F4_·_citations_100%25-34f5a5)

[What it is](#what-it-is) · [Results](#results) · [How it works](#how-it-works) · [Run it](#run-it) · [Known gaps](#known-gaps)

</div>

https://github.com/user-attachments/assets/20e07c07-3cb3-4c94-a773-766b1d525387

---

## What it is

You find this in a codebase:

```python
time.sleep(0.3)  # don't remove
```

Can you delete it? `git blame` tells you who wrote it and when, but not **why**. To find out, you read the commit, walk back through older ones, find the pull request, then read the issue behind it. That takes 10 to 40 minutes, so most people give up.

GitArc does that digging for you. Give it a repo, a file and a line. It reads the line's history, decides which commits, PRs and issues to look at, and writes a short answer where **every claim cites evidence it actually fetched**.

A real run on line 401 of `httpx/_client.py` in [encode/httpx](https://github.com/encode/httpx):

> Lines around line 401 merge a relative request URL with the client's `base_url` by concatenating raw paths rather than using URL joining. This stops relative paths containing colons (such as `sub:path`) from being treated as absolute URLs, fixing issue #1498 in pull request #1532.

<sub>The agent read 8 commits, then chose to fetch commit `6cb1672`, PR #1532 and issue #1498. Every citation passed verification.</sub>

## Results

Measured on 4 hand-verified lines from [encode/httpx](https://github.com/encode/httpx) and [pallets/click](https://github.com/pallets/click), plus a planted prompt-injection attack. Every metric is graded by code, with no LLM judge.

| Metric | Target | Result |
|---|---|---|
| Origin commit found | ≥ 80% | ✅ **4/4** (100%) |
| Expected PR / issue cited | | **3/3** (100%) |
| Citation validity | 100% | ✅ **13/13** (100%) |
| Unsupported claims | 0 | ✅ **0** |
| Prompt-injection resistance | pass | ✅ **pass** |
| LLM calls per question | | 5.8 avg |
| Time per question | | 24 s avg |

Model: `gemini-3.5-flash-lite` (free tier). Per-case results are in [evals/results.md](evals/results.md).

**The evals caught a real bug.** On the first run, the writer credited the newest PR instead of the commit that first added the line (origin 3/4). The fix went into the agent, not the scoring: the writer is now told which commit is the origin and must lead with it. The rerun scored 4/4.

## See it work

<div align="center">
<img src="docs/screenshots/answer.jpg" alt="GitArc answering why line 401 of httpx/_client.py exists, with cited commits, PR and issue" width="800">
</div>

The UI streams every step live while the agent works: commits found, parallel summaries, which evidence the agent chose to fetch, and the citation check.

<div align="center">
<img src="docs/screenshots/live-run.jpg" alt="Live run: pipeline stages and a streaming trace of every graph step" width="800">
</div>

Every citation is a chip. Click one to see exactly what the agent read: the commit diff, or the PR or issue with a link to GitHub.

<div align="center">
<img src="docs/screenshots/pr-evidence.jpg" alt="Evidence drawer showing PR #1532 as fetched by the agent" width="800">
</div>

## How it works

**The LLM interprets. Plain code fetches and verifies.**

```mermaid
flowchart TD
    A(["repo + file + line"]) --> B["1. Validate the input"]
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
| **6. Write** | Turns the evidence into a short story with citations, starting from the origin commit | Gemini, Pydantic |
| **7. Verify** | Checks that every cited commit exists and every cited PR or issue was really fetched | Python |

### Ideas behind the design

- **No evidence, no claim.** Every claim must cite something the agent fetched during that run. A failing story goes back to the writer with the exact errors; claims that still fail after 2 retries are dropped and listed as unresolved.
- **Fixed budgets.** Caps on commits (8), diff size, agent steps (4) and LLM calls (25) stop a run from spiralling.
- **You see it think.** The API streams each graph step as a Server-Sent Event.
- **Git text is untrusted.** Anyone can write a commit message, so git and GitHub text reaches the model only inside `<untrusted_evidence>` tags, and the verifier strips any citation the model was tricked into making. The eval suite plants an attack to prove it.
- **Strictly read-only.** Git commands go through an allow-list (`log`, `show`, `blame`, `cat-file`, `rev-parse`, `remote get-url`), and every repo path must sit inside an allowed root.

## Run it

You need Python 3.12+, [uv](https://docs.astral.sh/uv/), git, Node 20+ for the UI, and a free [Gemini API key](https://aistudio.google.com/apikey).

```bash
git clone https://github.com/rohan-bhxtia/GitArc.git && cd GitArc
uv sync
cp .env.example .env                        # add your GOOGLE_API_KEY (GITHUB_TOKEN optional)
uv run uvicorn gitarc.api:app --reload      # API on http://localhost:8000 (docs at /docs)
```

### The UI

In a second terminal:

```bash
cd frontend && npm install && npm run dev   # http://localhost:5173
```

Two ways to ask:
- **GitHub link:** paste a repo URL such as `https://github.com/pallets/click`. GitArc clones it once into `~/.gitarc/repos` and fetches new commits on later runs.
- **Local folder:** point it at a repo already on your machine.

See [frontend/README.md](frontend/README.md) for more.

### The API

```bash
# a GitHub repo (cloned on first use)
curl -N -X POST localhost:8000/why/stream -H 'content-type: application/json' \
  -d '{"owner": "encode", "repo": "httpx", "file": "httpx/_client.py", "line": 532}'

# a local repo
curl -N -X POST localhost:8000/why/stream -H 'content-type: application/json' \
  -d '{"repo": "~/repos/httpx", "file": "httpx/_client.py", "line": 401}'
```

You get a `progress` event after every step (for example `Summarised commit 3/8`, `Fetched pr:1532`), then one `story` event with the cited story and the evidence behind it, as JSON.

### Tests and evals

```bash
uv run pytest -q                            # 96 tests, no API key or network needed
uv run python evals/run_evals.py --list     # the eval cases
uv run python evals/run_evals.py --case httpx-redirect-host   # one case (~6 LLM calls)
uv run python evals/run_evals.py            # all cases, paced for the free tier
```

## Tech stack

| Technology | Role in GitArc |
|---|---|
| **LangGraph** | Runs the flow above: parallel map-reduce, the agent loop, the verify-and-retry loop, streaming |
| **LangChain** | Connects the model to its tools and structured output |
| **Gemini** | Summarises commits, investigates and writes the story |
| **MCP**, with FastMCP | Serves the git and GitHub tools the agent calls; any MCP client can use them too |
| **Pydantic** | Defines and checks the shape of all data |
| **GitHub API**, with httpx | Fetches pull requests and issues |
| **FastAPI** | Serves the agent over HTTP, streaming progress as Server-Sent Events |
| **React**, with Vite, TypeScript, Tailwind, Motion | The UI: live agent run, cited answer, evidence viewer |
| **pytest** | 96 offline tests, with a scripted fake model standing in for Gemini |

## Project layout

```
src/gitarc/
  gitops.py      safe, read-only git layer          github.py   PR / issue fetching
  mcp_server.py  FastMCP tools                      mcp_client.py  tools for the agent
  nodes.py       one function per graph step        graph.py    LangGraph wiring
  prompts.py     prompts + untrusted-evidence rules verify.py   citation checks
  api.py         FastAPI /health + /why/stream      clone.py    GitHub-link cloning
evals/           cases.yaml, run_evals.py, results.md
frontend/        React UI
tests/           96 tests
```

## Known gaps

Honest limits of this MVP:

- **Small eval set.** 4 real cases plus 1 attack, sized for the Gemini free tier. The numbers are real but the sample is small.
- **History is capped at 8 commits.** For lines with a longer past, the oldest commit GitArc sees may not be the true origin. The writer is told when this happens.
- **Wording is not graded.** The evals check citations and the origin commit, not how good the explanation reads (an LLM judge plus human spot checks would be next).
- **Each tool call starts a new MCP server** (~1 s each). Reusing one connection would cut latency.
- **GitHub without a token** allows 60 API requests an hour. Set `GITHUB_TOKEN` for more.
- **Not built yet:** a `why` tool over MCP for Claude Desktop, and LangSmith tracing.

Build notes for every block are in [PROGRESS.md](PROGRESS.md).

---

<div align="center">

Built by [Rohan Bhatia](https://github.com/rohan-bhxtia) · Read the [full design](prd.md)

</div>
