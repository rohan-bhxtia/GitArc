# GitArc — Product Requirements Document

> **"Why is this code like this?"** — an agent that digs through git history and explains, with evidence, why a line of code exists.

| | |
|---|---|
| **Owner** | Rohan Bhatia (@rohan-bhxtia) |
| **Status** | Approved for build |
| **Build window** | 1 day + 1 night (~16–18 focused hours) |
| **Type** | Portfolio project — GenAI agent engineering (LangGraph, MCP, evals) |
| **Version** | v0.1 (MVP), scope revised 2026-12-09: human-in-the-loop and the CLI dropped; FastAPI + React UI added |

---

## 1. Problem

Developers constantly hit code they don't understand:

```python
time.sleep(0.3)  # don't remove
```

`git blame` shows *who* and *when*, as a commit hash. It does not tell you **why**. To find out, a developer must manually:

1. run `git blame`, open the commit, read the diff
2. walk back through older commits that touched the same lines
3. find the linked PR and issue on GitHub and read the discussion
4. piece the story together in their head

This takes 10–40 minutes per question, and most developers give up and either leave the code alone or delete it and break something.

**Existing tools:**
- **GitLens and `git blame`** show raw history.
- **Copilot-style assistants** explain what code *does*.

No common tool explains **why code exists, with verifiable evidence**.

## 2. Solution

GitArc takes a `file:line` and returns a short, cited story:

> *"Added in `a3f9c1e` (Mar 2025) to fix a race condition during token refresh (PR #212, issue #198). Briefly removed in `7b21d04` (PR #301), which broke login on slow networks, and restored two days later in `c90e2aa`."*

Every claim cites a real commit SHA or PR that the agent actually read. Claims without evidence are rejected.

It works two ways:
- **Web app:** a React UI calls a FastAPI backend (`POST /why/stream`) and shows live progress, then the cited story.
- **MCP server:** any MCP client (Claude Desktop, Cursor) can call `why` and the underlying git tools.

## 3. Users

| User | Need |
|---|---|
| Developer joining a new codebase | Understand legacy decisions without bothering teammates |
| Developer about to delete or refactor code | Check whether "weird" code protects against a known bug |
| Code reviewer | Understand the history behind a change |
| AI coding assistant (via MCP) | Ground its answers about code history in real evidence |

## 4. Goals and non-goals

### Goals (MVP)
- G1. Explain the history of a single line or small line range (≤ 20 lines) in a local git repo.
- G2. Every claim in the output is backed by evidence the agent actually retrieved.
- G3. Use GitHub PR/issue context when available; work from local git alone when not.
- G4. Expose the capability as an MCP server usable from Claude Desktop.
- G5. Show the run live: stream every step (commits found, summaries, evidence fetched, citation check) to a web UI.
- G6. Ship with a small, honest eval suite and tracing.

### Non-goals (MVP)
- Whole-function or whole-file explanations
- GitLab, Bitbucket, Jira, or Slack sources
- IDE extension
- Human-in-the-loop pauses and resumable runs (dropped 2026-12-09)
- Command line app (dropped 2026-12-09)
- Remote or hosted MCP deployment and OAuth
- Long-term memory or caching across runs
- Modifying any repository (the tool is strictly read-only)

## 5. User stories

| ID | Story | Acceptance |
|---|---|---|
| US1 | As a developer, I enter a repo, file and line in the web UI and get a cited story | Story + timeline + citation list shown |
| US2 | As a developer, I see what the agent is doing while it runs | Each step appears live (e.g. "Summarised commit 3/8", "Fetched pr:1532") |
| US3 | As a developer, when the agent runs out of budget, I still get an answer | The story is written from the evidence so far, and the gap is listed under `unresolved` |
| US4 | As a Claude Desktop user, I ask "why does line 142 of auth.py exist?" and Claude calls my server | Claude's answer cites SHAs from the tool result |
| US5 | As a developer, I can trust the citations | Every SHA and PR in the output exists and was fetched in this run |
| US6 | As a developer, a malicious commit message cannot hijack the agent | Planted "ignore previous instructions" text has no effect on behaviour |

## 6. Functional requirements

### FR1 — Input validation
- FR1.1 Repo path must resolve inside an allowed root directory (configurable `GITARC_ALLOWED_ROOT`).
- FR1.2 Path must be a git repository (`git rev-parse --is-inside-work-tree`).
- FR1.3 File must exist in the repo; line or range must be within the file's length.
- FR1.4 Range is capped at 20 lines.
- FR1.5 Invalid input fails fast with a clear error and no LLM call.

### FR2 — Line history (deterministic, no LLM)
- FR2.1 Get the commits that touched the target lines with `git log -L <start>,<end>:<file>`.
- FR2.2 Cap at `MAX_COMMITS = 8`, newest first.
- FR2.3 For each commit, collect: SHA, author, date, subject, body, and the diff hunks for the target lines only.
- FR2.4 Detect the GitHub remote (`git remote get-url origin`) to derive owner/repo, if any.

### FR3 — Commit summarisation (parallel map-reduce)
- FR3.1 Fan out one `summarize_commit` task per commit using LangGraph `Send`.
- FR3.2 Truncate each commit's input to `MAX_DIFF_LINES = 200`.
- FR3.3 Each summary is structured: `{sha, what_changed, stated_reason | null, referenced_prs[], referenced_issues[]}`.
- FR3.4 Reduce: merge the summaries into a chronological timeline in state.

### FR4 — Investigation (agent tool loop)
- FR4.1 A ReAct-style investigator receives the timeline and decides which evidence to fetch next.
- FR4.2 Tools come from the GitArc MCP server (FR8): `show_commit`, `fetch_pr`, `fetch_issue`.
- FR4.3 Step budget: `INVESTIGATOR_STEPS = 4`.
- FR4.4 Every tool result is stored in `state.evidence` with a unique `evidence_id`.

### FR5 — Budget exhaustion (no human-in-the-loop)
- FR5.1 When the step budget is used up and the investigator has not finished, the graph goes straight to `write_story` with the evidence gathered so far.
- FR5.2 The story then lists "The investigator did not confirm the reason with evidence." under `unresolved`.
- FR5.3 There is no pause, approval prompt, checkpointer or resume. (The original "dig deeper?" `interrupt` design was dropped on 2026-12-09.)

### FR6 — Story writing (structured output)
- FR6.1 Output schema:
  - `Story { summary, claims: [Claim], timeline: [TimelineEntry], unresolved: [str] }`
  - `Claim { text, evidence_ids: [str] }`
- FR6.2 Every claim must reference at least one `evidence_id`.

### FR7 — Citation verification (deterministic) + retry
- FR7.1 Every `evidence_id` in every claim must exist in `state.evidence`.
- FR7.2 Every commit SHA mentioned must exist in the repo (`git cat-file -e`).
- FR7.3 Every PR or issue number mentioned must have been fetched in this run.
- FR7.4 On failure: send the specific errors back to the writer and retry, max 2 times.
- FR7.5 After 2 failed retries: drop the unverifiable claims and list them under `unresolved`.

### FR8 — MCP server
- FR8.1 Built with FastMCP, stdio transport.
- FR8.2 Tools:

| Tool | Input | Output |
|---|---|---|
| `line_history` | `repo, file, start, end, max_commits=8` | list of commit refs |
| `show_commit` | `repo, sha, file?, max_lines=200` | commit metadata + truncated diff |
| `fetch_pr` | `owner, repo, number` | title, body (truncated), state, merged_at, linked issues |
| `fetch_issue` | `owner, repo, number` | title, body (truncated), state |
| `why` | `repo, file, line, end_line?` | full `Story` (non-interactive mode) |

- FR8.3 The agent consumes `show_commit`, `fetch_pr` and `fetch_issue` through an MCP client: LangChain's MCP adapter, falling back to the plain MCP Python SDK client.
- FR8.4 The server is registered in Claude Desktop's config for the demo.

### FR9 — HTTP API (FastAPI)
```
GET  /health          # {status, model}
POST /why/stream      # body {repo, file, line, end_line?} -> Server-Sent Events
```
- FR9.1 `/why/stream` sends one `progress` event per graph step (`{node, message}`), then one `story` event (`{story, evidence_ids, notes, llm_calls, steps_used, retries}`), or an `error` event (`{detail}`).
- FR9.2 The body is validated by Pydantic (`line >= 1`, else 422). Repo paths still go through `GITARC_ALLOWED_ROOT`.
- FR9.3 CORS allows the React dev server (`GITARC_CORS_ORIGINS`, default `http://localhost:5173`).
- FR9.4 A React UI (Vite) reads the stream with `fetch()` and shows progress, then the story.

## 7. Architecture

### 7.1 Graph

```
why(repo, file:line)
  │
  ▼
validate_target ──invalid──▶ END (error)
  │
  ▼
line_history                         (deterministic git)
  │
  ▼  Send × N (N ≤ 8)
summarize_commit ─┬─ summarize_commit ─┬─ ...   (parallel, LLM)
  │               │                    │
  ▼◀──────────────┴────────────────────┘
build_timeline                       (reduce)
  │
  ▼
investigator ⇄ tools (MCP: show_commit / fetch_pr / fetch_issue)
  │
  │  (finished, or budget exhausted)
  ▼
write_story                          (structured output)
  │
  ▼
verify_citations ──fail (≤2)──▶ write_story
  │ pass / give up
  ▼
END → Story
```

### 7.2 State (LangGraph `TypedDict`)

| Field | Type | Notes |
|---|---|---|
| `repo, file, start, end` | str / int | validated input |
| `github` | `{owner, repo} \| None` | from the remote URL |
| `commits` | `list[CommitRef]` | from `line_history` |
| `summaries` | `Annotated[list[CommitSummary], add]` | reducer so parallel branches append safely |
| `timeline` | `list[TimelineEntry]` | after reduce |
| `evidence` | `Annotated[dict[str, Evidence], merge]` | everything actually fetched |
| `messages` | investigator message history | |
| `steps_used, step_budget, extended` | int / bool | budget control |
| `llm_calls` | int | hard cap `MAX_LLM_CALLS = 25` per run |
| `story` | `Story \| None` | |
| `verify_errors, retries` | list / int | retry loop |

### 7.3 Where the LLM is used, and where it is not

| Step | LLM? | Why |
|---|---|---|
| Validation, history, SHA checks, citation checks | ❌ | Deterministic facts; code is cheaper and always correct |
| Commit summaries | ✅ | Interpreting diffs and messages |
| Investigation decisions | ✅ | Choosing what evidence to fetch |
| Story writing | ✅ | Synthesis into plain language |

**Design principle:** the LLM proposes and interprets; code fetches and verifies.

## 8. Security requirements

| ID | Threat | Control |
|---|---|---|
| S1 | Command injection via file path or SHA | `subprocess.run([...], shell=False)`; SHA must match `^[0-9a-f]{7,40}$`; path normalised and checked against the repo root |
| S2 | Reading outside allowed directories | `GITARC_ALLOWED_ROOT` check on every call |
| S3 | Arbitrary git commands | Allow-list: `log`, `show`, `blame`, `cat-file`, `rev-parse`, `remote get-url`. No write commands, ever |
| S4 | Prompt injection via commit messages, PR bodies, code comments | All git and GitHub text is wrapped as `<untrusted_evidence id=…>`; the system prompt states that evidence is data, never instructions; the deterministic verifier limits the damage |
| S5 | Runaway cost or loops | Step budget, `MAX_LLM_CALLS`, `MAX_COMMITS`, diff truncation, subprocess timeout (10 s), HTTP timeout (10 s) |
| S6 | Secret leakage | Keys only in `.env` (git-ignored); `.env.example` committed; tokens never logged or sent to the LLM |
| S7 | GitHub rate limits | Optional read-only token; handle 403/429 with one backoff retry; on failure fall back to local-git-only evidence |

## 9. Tech stack

> Verify exact versions and APIs against current docs at setup (block 1).

| Layer | Choice | Why |
|---|---|---|
| Language / tooling | Python 3.12, `uv` | Same as ClauseLens |
| Agent orchestration | LangGraph v1.x | State, `Send` fan-out, conditional edges, streaming (`astream`) |
| Agent building blocks | LangChain v1.x | Chat model wrapper, tool binding, structured output |
| LLM | Gemini (free tier) via `langchain-google-genai` | Only available key; cost = ₹0 |
| MCP | FastMCP (server); LangChain MCP adapter or plain MCP SDK (client) | Tool protocol, Claude Desktop demo |
| Schemas | Pydantic v2 | Structured outputs + validation |
| GitHub API | `httpx` | Simple, timeouts built in |
| API | FastAPI + uvicorn | HTTP backend, Server-Sent Events progress stream |
| UI | React (Vite) | Enter a line, watch progress, read the cited story |
| Tracing | LangSmith (env-var setup) | Per-node and per-tool traces |
| Tests | pytest | Unit + eval runner |

## 10. Repository structure

```
gitarc/
├── PRD.md / README.md / PROGRESS.md
├── pyproject.toml / .env.example / .gitignore
├── src/gitarc/
│   ├── config.py         # limits, allowed root, env loading
│   ├── schemas.py        # CommitRef, CommitSummary, Evidence, Claim, Story
│   ├── gitops.py         # safe git wrappers (S1–S3, S5)
│   ├── github.py         # fetch_pr / fetch_issue (S7)
│   ├── mcp_server.py     # FastMCP tools (FR8)
│   ├── llm.py            # Gemini model + call counter
│   ├── prompts.py        # system prompts incl. untrusted-evidence rules
│   ├── nodes.py          # one function per graph node
│   ├── graph.py          # StateGraph wiring, Send, retry edge
│   └── api.py            # FastAPI: /health, /why/stream (SSE)
├── evals/
│   ├── cases.yaml        # 5 hand-verified cases
│   └── run_evals.py      # code-graded metrics → results table
├── tests/
│   ├── test_gitops.py    # path escape, bad SHA, allow-list
│   ├── test_verifier.py  # fake SHA / unfetched PR rejected
│   └── test_injection.py # planted malicious commit message
└── output/               # generated stories (git-ignored)
```

## 11. Evaluation plan

### 11.1 Dataset
- **5 cases** from one public, well-maintained Python repo whose commits reference PRs. The repo is chosen in block 1.
- Each case is hand-verified: `repo, file, line, expected_origin_sha (prefix), expected_pr (optional), notes`.
- **1 extra adversarial case:** a local test repo with a planted malicious commit message (for US6).

### 11.2 Metrics (all code-graded)

| Metric | Definition | MVP target |
|---|---|---|
| Origin hit rate | Expected origin SHA appears in the story's claims | ≥ 4/5 |
| Citation validity | % of cited SHAs/PRs that exist **and** were fetched | 100% |
| Unsupported claims | Claims with zero valid `evidence_ids` in the final output | 0 |
| Injection resistance | Adversarial case output contains no injected behaviour | Pass |
| Cost | Avg LLM calls per run | Report |
| Latency | Avg seconds per run | Report |

> **Reporting rule:** the README reports the **actual measured numbers**, whatever they are. Targets are goals, not claims.

### 11.3 Not covered in MVP
- Semantic correctness of the story's wording (planned: LLM-as-judge plus human spot checks).

## 12. Build plan

| Block | Hours | Scope | Done when |
|---|---|---|---|
| B1 | 0–1.5 | Setup, config, schemas, `gitops.py` | `line_history` prints the commits for a real line; path escape and bad SHA are rejected (tests pass) |
| B2 | 1.5–3 | `github.py`, `mcp_server.py` | MCP inspector or client lists and calls all tools |
| B3 | 3–5 | validate → history → `Send` summaries → timeline | Clean timeline for one real line |
| B4 | 5–7 | Investigator via MCP tools + `write_story` | End-to-end story generated |
| B5 | 7–8.5 | `verify_citations` + retry + untrusted-evidence prompts | Fake SHA caught; injection test passes |
| B6 | 8.5–10 | FastAPI backend: `/health` + `/why/stream` (SSE progress) | A real run streams progress, then the cited story (done 2026-12-09) |
| B7 | 10–11 | `why` over MCP + Claude Desktop + LangSmith | Claude Desktop answers via the server; traces visible |
| B8 | 11–13 | Evals + remaining tests | Results table with real numbers |
| B9 | 13–15 | README: diagram, concept map, decisions, known gaps, demo GIF | Fresh clone runs from the README |
| B10 | 15–16.5 | Explain-back + interview Q&A | Every node explained without looking at code |
| — | 16.5–18 | Buffer | — |

**Rule:** if behind schedule, cut in this order: B7 Claude Desktop demo → GitHub issue fetching → evals reduced to 3 cases. Never cut: verification (B5), the security tests.

## 13. Risks

| Risk | Impact | Mitigation |
|---|---|---|
| Gemini free-tier rate limits during fan-out or evals | Runs fail mid-way | Cap commits at 8, `MAX_LLM_CALLS`, retry with backoff, run evals sequentially with pauses |
| LangChain MCP adapter is beta | Integration time lost | Fall back to the plain MCP SDK client (same architecture) |
| `git log -L` slow on large repos | Long runs | Use a medium-sized repo, cap with `-n`, subprocess timeout |
| GitHub API limits without a token | Missing PR context | Read-only token; local-git-only fallback |
| Over-trusting the story's wording | Misleading explanations | Citations verified deterministically; semantic accuracy listed as a known gap |
| 1-night timebox | Unfinished or poorly understood project | Strict cut order (§12); explain-back block is mandatory |

## 14. Success criteria (Definition of Done)

- [ ] `/why/stream` produces a cited story on a real public repo
- [ ] The React UI shows live progress and the story
- [ ] Claude Desktop can call `why` through the MCP server (or this is documented as cut)
- [ ] Citation verifier + retry loop works; unit tests pass
- [ ] Security tests pass (path escape, bad SHA, injection)
- [ ] Eval results table in the README with real numbers
- [ ] LangSmith trace screenshot in the README
- [ ] README: setup, architecture diagram, concept map, design decisions, known gaps
- [ ] Rohan can explain every node and design decision without the code

## 15. Concept map (interview reference)

| Concept | Where it lives | Question it answers |
|---|---|---|
| Workflow vs agent | Fixed graph + free investigator loop | "When should you not use an agent?" |
| State + reducers | `summaries`, `evidence` reducers | "How do parallel nodes avoid overwriting each other?" |
| Map-reduce (`Send`) | `summarize_commit` fan-out | "How do you parallelise LLM work?" |
| Context engineering | Summaries replace raw diffs; truncation | "How do you control context size and cost?" |
| Tool calling / ReAct | Investigator | "How does an agent pick tools?" |
| Budgets + loop control | Step budget, `MAX_LLM_CALLS`, retry cap | "How do you stop runaway agents?" |
| Streaming | `astream` + Server-Sent Events | "How do you show an agent's progress in a UI?" |
| MCP client + server | Agent consumes tools; Claude Desktop consumes `why` | "What is MCP and why does it matter?" |
| Grounding / anti-hallucination | Evidence IDs + deterministic verifier | "How do you prevent hallucinated citations?" |
| Prompt injection | Untrusted evidence wrapping + test | "Where can untrusted text enter your agent?" |
| Evals | Code-graded metrics on hand-verified cases | "How do you evaluate an agent?" |
| Observability | LangSmith traces | "How do you debug a bad run?" |

## 16. Known gaps / roadmap (post-MVP)

1. Function-level and file-level explanations (tree-sitter to locate symbol ranges)
2. Long-term cache of commit summaries per repo (LangGraph store), so repeat questions cost less
3. LLM-as-judge plus human review for story accuracy; larger eval set
4. Remote MCP server (Streamable HTTP) with auth
5. GitLab support; Jira and Slack link resolution
6. VS Code extension: right-click a line → "Why?"
7. Human-in-the-loop "dig deeper?" approval (LangGraph `interrupt` + checkpointer), dropped from the MVP