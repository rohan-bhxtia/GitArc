# GitArc — Build Progress

One section per build block. Branch: `v0.1.0`.

---

## B1: Foundation — ✅ done (2026-12-05)

- **Goal:** Set up the project and a safe, read-only git layer that can list the commits behind a line of code.
- **Files:**
  - `pyproject.toml` / `.python-version`: uv project, Python 3.12, `src/` layout, pytest config (`testpaths = ["tests"]`, `asyncio_mode = "auto"`).
  - `src/gitarc/config.py`: limits (`MAX_COMMITS=8`, `MAX_DIFF_LINES=200`, `MAX_RANGE_LINES=20`, `MAX_BODY_CHARS=4000`, LLM step and retry caps, 10s subprocess/HTTP timeouts), `allowed_root()`, and loading settings from `.env`.
  - `src/gitarc/schemas.py`: pydantic v2 models (`CommitRef`, `GitHubRepo`, `CommitSummary`, `TimelineEntry`, `Evidence`, `Claim` (needs ≥1 evidence id), `Story`).
  - `src/gitarc/gitops.py`: the safe git layer (`line_history` via `git log -L`, `show_commit`, path/SHA/flag checks, git command allowlist, `github_remote`).
  - `tests/conftest.py`: `allowed_root` fixture (temp root set through `GITARC_ALLOWED_ROOT`) and `toy_repo` fixture (line 4 of `app.py` has a 3-commit history and a GitHub remote).
  - `tests/test_gitops.py`: tests for the git layer.
- **How they connect:**
  - `gitops` checks every repo path against `config.allowed_root()` and limits output with the `config` caps.
  - `gitops` returns `schemas.CommitRef` / `GitHubRepo` objects, not raw git text.
  - Every git call goes through `_check_allowed`, which only permits `log`, `show`, `blame`, `cat-file`, `rev-parse` and `remote get-url`.
- **Commands run, and how to test:**
  ```bash
  uv sync
  uv run pytest -q tests/test_gitops.py
  ```
- **Result:** 30 passed (15 test functions, some parametrized).
- **Decisions / notes:**
  - `allowed_root()` reads the env var on every call, so tests can point it at a temp folder.
  - The B1 commit accidentally included `__pycache__/*.pyc` files. B2 removed them and added `.gitignore`.

---

## B2: GitHub + MCP — ✅ done (2026-12-05)

- **Goal:** Fetch PRs and issues from GitHub, and expose all four read-only tools through an MCP server.
- **Files:**
  - `.gitignore`: ignores `.env`, `.venv/`, `__pycache__/`, `.pytest_cache/`, `output/*` and `*.sqlite*`.
  - `.env.example`: template for `GOOGLE_API_KEY`, `GITARC_MODEL`, `GITARC_ALLOWED_ROOT`, `GITHUB_TOKEN` and the LangSmith settings.
  - `src/gitarc/github.py`: `fetch_pr`, `fetch_issue` and `linked_issues`, with a 10s timeout, one retry on 403/429 (waits at most 5s), bodies cut at 4000 chars, and `GitHubError`.
  - `src/gitarc/schemas.py` (refactored): adds `GitHubRef`, which validates owner and repo (`^[A-Za-z0-9_.-]{1,100}$`) and requires number ≥ 1.
  - `src/gitarc/mcp_server.py`: FastMCP server over stdio with 4 read-only tools (`line_history`, `show_commit`, `fetch_pr`, `fetch_issue`). Errors come back as `{"error": ...}`.
  - `tests/test_github.py`: 3 tests that use a fake HTTP client.
  - `tests/test_mcp_server.py`: 2 tests (lists the tools, and calls `line_history` and `show_commit`).
- **How they connect:**
  - `github._check` builds a `schemas.GitHubRef`, so owner, repo and number are validated before they go into the URL. This replaces the earlier validation code in `github.py`.
  - `mcp_server` is a thin wrapper around `gitops` and `github`. `_safe` turns `GitOpsError`, `GitHubError` and `ValueError` into `{"error": ...}` instead of raising.
  - All GitHub HTTP goes through one function, `github._get`, which sets the headers, adds the token and handles retries.
- **Commands run, and how to test:**
  ```bash
  uv run pytest -q                                   # full suite
  uv run python -m gitarc.mcp_server                 # start the MCP server (stdio)
  npx @modelcontextprotocol/inspector uv run python -m gitarc.mcp_server   # inspect the tools
  ```
- **Result:** 35 passed in total (30 gitops + 3 github + 2 mcp_server).
- **Decisions / notes:**
  - Live check: `fetch_pr("encode", "httpx", 1532)` worked against the real API, and the MCP Inspector listed and ran the tools.
  - `langchain-mcp-adapters` conflicts with fastmcp 4, so the agent will use `fastmcp.Client` instead.
  - The `fetch_pr` and `fetch_issue` MCP tools are marked `openWorldHint` because they call GitHub. The git tools are not.

---

## B3: Map-reduce over commits — ✅ done (2026-12-08)

- **Goal:** Given `file:line`, get its commits, have Gemini summarise each commit in parallel (LangGraph `Send`), then merge the summaries into a timeline.
- **Files:**
  - `src/gitarc/llm.py`: lazy `get_model()` (`ChatGoogleGenerativeAI`, model from `config.MODEL_NAME`, `max_retries=4`, `timeout=60`) and `set_model()` so tests can swap in a fake.
  - `src/gitarc/prompts.py`: `UNTRUSTED_RULES`, `wrap()` (puts git/GitHub text inside `<untrusted_evidence id=…>` and escapes fake closing tags), `SUMMARIZE_SYSTEM`.
  - `src/gitarc/state.py`: the graph `State` (TypedDict) with reducers: `summaries` and `notes` append (`add`), `evidence` merges (`merge`), `llm_calls` sums (`add`), `messages` uses `add_messages`. Also `SummaryTask`, the payload for each parallel branch. B4–B6 fields are declared already.
  - `src/gitarc/nodes.py`: `validate_target` and `line_history` (no LLM), `fan_out` (one `Send` per commit), `summarize_commit` (LLM, structured output `SummaryOut`), `build_timeline` (no LLM, oldest first), `timeline_text`.
  - `src/gitarc/graph.py`: `build_graph()`: START → validate_target → (error → END) → line_history → Send × N → summarize_commit → build_timeline → END.
  - `tests/__init__.py`, `tests/fakes.py` (`FakeModel` with `with_structured_output`), `tests/test_graph.py` (3 tests).
- **How they connect:**
  - `nodes` uses `gitops` (git), `llm` (model), `prompts` (wrap + system prompt), `schemas.CommitSummary` and `state`. `graph` wires the `nodes` functions together.
  - Every commit from `line_history` becomes citable evidence with id `commit:<first 12 chars of sha>`.
  - Commit text reaches Gemini only inside `<untrusted_evidence>` tags.
  - PR/issue numbers that Gemini returns are kept only if they really appear in the commit message (no hallucinated refs). If none are returned, numbers like `(#1532)` in the subject count as PRs.
  - If a Gemini call fails, `summarize_commit` falls back to the commit subject and adds a note, so the run never crashes.
  - Bad input stops at `validate_target` with zero LLM calls.
- **Commands run, and how to test:**
  ```bash
  uv run pytest -q                    # 38 passed (35 + 3 graph tests)
  uv run python -c "from gitarc.llm import get_model; print(get_model().invoke('Reply with just: gitarc ok').text)"
  git clone https://github.com/encode/httpx ~/repos/httpx
  uv run python -c "
  import asyncio, time
  from gitarc.graph import build_graph
  t = time.time()
  out = asyncio.run(build_graph().ainvoke({'repo': '~/repos/httpx', 'file': 'httpx/_client.py', 'start': 401, 'llm_calls': 0}, {'max_concurrency': 2}))
  for e in out['timeline']: print(e['date'][:10], e['sha'][:10], e['event'][:110])
  print(out['llm_calls'], 'LLM calls,', round(time.time()-t,1), 's; notes:', out.get('notes'))"
  ```
- **Result:** 38 tests pass. Real run on encode/httpx `httpx/_client.py:401`: 8 commits (2019-08-01 `9142a893ff` → 2021-03-24 `6cb1672459`), 8 real Gemini summaries, 8 LLM calls, 22.3 s, `notes: []`.
- **Decisions / notes:**
  - **Model:** `gemini-3.5-flash-lite` (the `config.py` default). On this key, `gemini-flash-latest` timed out (504), `gemini-2.5-flash` and `gemini-2.5-flash-lite` returned 404, and `gemini-3.1-flash-lite` was overloaded (503). The model ignores `temperature`, so the warning about it is harmless.
  - **Rate limits:** sending all 8 summaries at once hit the free-tier limit, and every summary fell back to the commit subject. `{'max_concurrency': 2}` fixed it. `MAX_PARALLEL_LLM = 2` is now in `config.py` (commit `5b9867d`).
  - `AIMessage.content` can be a list of blocks (text plus a thinking signature), so use `.text` to get plain text.
  - `.env.example` and `config.py` now both default to `gemini-3.5-flash-lite`.

---

## B4: Investigator + story — ✅ done (2026-12-09)

- **Goal:** A ReAct investigator reads the timeline and chooses which evidence to fetch (`show_commit`, `fetch_pr`, `fetch_issue`) through gitarc's own MCP server, with a 4-step budget. Then `write_story` writes a cited `Story`.
- **Files:**
  - `src/gitarc/mcp_client.py`: the agent's side of MCP. `make_client()` uses a FastMCP `Client` over stdio (`python -m gitarc.mcp_server`), or in memory when `GITARC_MCP_TRANSPORT=memory` (tests). `to_tool_spec()` turns MCP tools into Gemini tool specs and hides `repo`, `owner`, `file` and `max_lines`. `inject()` fills those from validated state, so the LLM only picks a SHA or a number. Also `FINISH_TOOL`, `list_agent_tools(has_github)` and `call()`, which always returns a dict (`{"error": ...}` on failure).
  - `src/gitarc/prompts.py`: adds `INVESTIGATOR_SYSTEM` and `WRITER_SYSTEM`, both including `UNTRUSTED_RULES`.
  - `src/gitarc/nodes.py`: `investigator` (LLM with `bind_tools`, 1 step per call, keeps 1 LLM call for the writer; `finish` or a plain answer ends the loop; an LLM error ends it with a note), `route_after_investigator`, `tools` (runs the calls through MCP and stores evidence `commit:<sha12>`, `pr:N`, `issue:N`, sent back to Gemini wrapped as untrusted; a bad SHA becomes a "Tool error" message), `route_after_tools` (stops at the step budget), `WriterOut` and `write_story` (structured output; falls back to one claim per timeline commit if the call cap is hit or Gemini fails; adds an unresolved note if the investigator did not resolve).
  - `src/gitarc/graph.py`: build_timeline → investigator ⇄ tools (until `finish` or 4 steps) → write_story → END.
  - `tests/fakes.py`: `FakeModel` now also fakes `bind_tools` (`on_tools`), with `call()` and `ai()` helpers.
  - Tests: `tests/test_mcp_client.py` (4), `tests/test_prompts.py` (2), `tests/test_investigator.py` (6), `tests/test_write_story.py` (3), `tests/test_graph.py` (rewritten, 5).
- **How they connect:**
  - The agent never touches git or GitHub directly. Every fetch goes `nodes.tools` → `mcp_client` → `mcp_server` → `gitops` / `github`.
  - Repo, owner and file come from `validate_target`, not from the LLM, so it can't point a tool at another repo.
  - Everything fetched lands in `state["evidence"]`. `write_story` gets the list of valid ids and must cite them. B5 will check those citations.
- **Commands run, and how to test:**
  ```bash
  uv run pytest -q          # 55 passed
  uv run python -c "
  import asyncio, time
  from gitarc import config
  from gitarc.graph import build_graph
  t = time.time()
  out = asyncio.run(build_graph().ainvoke(
      {'repo': '~/repos/httpx', 'file': 'httpx/_client.py', 'start': 401, 'llm_calls': 0},
      {'max_concurrency': config.MAX_PARALLEL_LLM, 'recursion_limit': 50}))
  s = out['story']
  print('SUMMARY:', s['summary'])
  for c in s['claims']: print(' -', c['text'][:140], c['evidence_ids'])
  print('EVIDENCE:', list(out['evidence']))
  print(out['steps_used'], 'steps,', out['llm_calls'], 'LLM calls,', round(time.time()-t,1), 's')"
  ```
- **Result:** 55 tests pass. Real run on encode/httpx `httpx/_client.py:401`: 4 steps, 13 LLM calls, 18.9 s, nothing unresolved. Evidence: 8 commits + `pr:1532` + `issue:1498`. The story says the line joins `base_url`'s raw path with the relative raw path so paths with colons (like `/sub:path`) aren't parsed as absolute URLs, fixing issue #1498 in PR #1532. Claims cite `commit:6cb1672459b0`, `pr:1532` and `issue:1498`.
- **Commits:** `f67d275` (MCP client + prompts), `d971fd9` (nodes + graph wiring).
- **Decisions / notes:**
  - `langchain-mcp-adapters` conflicts with fastmcp 4, so we convert MCP tools to Gemini tool specs ourselves.
  - Each investigator and tools round starts a new stdio MCP server (about 1 s each). Fine for now; we can reuse one connection later.
  - fastmcp 4 renamed `Tool.inputSchema` to `input_schema`.

---

## B5: Citation verification — ✅ done (2026-12-09)

- **Goal:** `verify_citations` checks that every citation in the story is real, sends the story back to the writer up to 2 times, then drops what still fails into `unresolved`. Plus a prompt-injection test.
- **Files:**
  - `src/gitarc/verify.py` (new, no LLM): `text_errors` (SHAs in the text must exist in the repo via `gitops.commit_exists`; `#N` / `PR N` / `issue N` must have `pr:N` or `issue:N` evidence), `claim_errors` (every cited evidence id must be in `state["evidence"]`), `check_story` (all errors, each saying where: `summary:` / `claim N`), `drop_unverified` (keeps good claims, moves bad ones to `unresolved`, blanks a bad summary). Regexes `SHA_IN_TEXT` (7–40 hex, needs a digit and a letter) and `NUMBER_REF`.
  - `src/gitarc/nodes.py`: `verify_citations` (pass → END; fail → `verify_errors` + `retries + 1`; after `MAX_VERIFY_RETRIES` or the LLM call cap → `drop_unverified`), `route_after_verify`. `write_story` adds a "failed the citation check" message listing the errors on a retry.
  - `src/gitarc/graph.py`: write_story → verify_citations → (write_story | END).
  - Tests: `tests/test_verifier.py` (6), `tests/test_verify_citations.py` (4), `tests/test_injection.py` (3). `tests/test_graph.py` now expects 7 LLM calls in `test_parallel_summaries_become_timeline`, because its fake story cites an unfetched `pr:212`, which gets retried twice and then dropped.
- **How they connect:**
  - The LLM proposes, code verifies: `verify.py` uses only `state["evidence"]` and `git cat-file -e`, never the LLM.
  - Errors go back to the writer word for word, so the retry knows exactly what to fix.
  - Injection defence has two layers: prompts (`wrap()` + `UNTRUSTED_RULES`, from B3/B4) and the verifier. If the model obeys a planted commit message, its fake SHA and PR still never reach the final story.
- **Commands run, and how to test:**
  ```bash
  uv run pytest tests/test_verifier.py -q   # 6 passed
  uv run pytest -q                          # 68 passed
  # real run: same command as B4, plus
  # print('UNRESOLVED:', s['unresolved']); print('RETRIES:', out.get('retries'), 'VERIFY_ERRORS:', out.get('verify_errors'))
  ```
- **Result:** 68 tests pass. Real run on encode/httpx `httpx/_client.py:401`: passed verification first time (`RETRIES: 0`, no errors, nothing unresolved). Evidence: 8 commits + `pr:1532`. Claims cite `commit:6cb1672459b0` and `pr:1532`; the summary's "PR #1532" was checked against fetched evidence. 3 steps, 12 LLM calls, 29.2 s.
- **Commit:** `33ec70e`.
- **Decisions / notes:**
  - A SHA in the text only has to exist in the repo (PRD FR7.2); a PR/issue number has to be fetched in this run (FR7.3).
  - Bare `#N` passes if either `pr:N` or `issue:N` was fetched, since GitHub PRs and issues share numbers.
  - No retry once the LLM call cap is reached; it drops bad claims straight away.

---

## B6: FastAPI backend — ✅ done (2026-12-09)

- **Goal:** Serve the agent over HTTP for a React UI, streaming live progress while it runs.
- **Scope change:** The PRD's B6 was a "dig deeper?" pause (LangGraph `interrupt` + SQLite checkpointer + resume). Rohan dropped human-in-the-loop and the CLI. When the investigator runs out of steps, it goes straight to `write_story`, and the story lists that under `unresolved`. PRD FR5, FR9, US2 and US3 are out of scope.
- **Files:**
  - `pyproject.toml` / `uv.lock`: `uv add fastapi uvicorn` (fastapi 0.166, uvicorn 0.55).
  - `src/gitarc/config.py`: `CORS_ORIGINS` from `GITARC_CORS_ORIGINS` (default `http://localhost:5173`, the Vite dev server).
  - `src/gitarc/api.py` (new): `GET /health` → `{status, model}`. `POST /why/stream` with body `{repo, file, line, end_line?}` (pydantic, `line ≥ 1`, else 422). It streams Server-Sent Events: one `progress` event per graph step (`{node, message}`), then one `story` event (`{story, evidence_ids, notes, llm_calls, steps_used, retries}`), or an `error` event (`{detail}`) for a bad target or a crash. Helpers: `WhyRequest`, `to_inputs`, `to_result`, `progress`.
  - `tests/test_api.py` (new, 5 tests): health, 422 on a bad body, CORS for the React origin, progress then story, bad line → `error` event.
- **How they connect:**
  - `api.py` only calls `graph.build_graph().astream(...)`, so the agent is unchanged. `stream_mode=["updates", "values"]`: `updates` (what each node returned) becomes a progress line, and the last `values` (full state) becomes the story.
  - FastAPI's own SSE support (`fastapi.sse.EventSourceResponse` + `ServerSentEvent`) encodes the events and sends `: ping` keep-alives during long LLM calls.
  - Repo paths from HTTP still go through `GITARC_ALLOWED_ROOT` in `validate_target`.
- **Commands run, and how to test:**
  ```bash
  uv add fastapi uvicorn
  uv run pytest -q tests/test_api.py   # 5 passed
  uv run pytest -q                     # 73 passed
  uv run uvicorn gitarc.api:app --reload
  curl -N -X POST localhost:8000/why/stream -H 'content-type: application/json' \
    -d '{"repo": "~/repos/httpx", "file": "httpx/_client.py", "line": 401}'
  ```
- **Result:** 73 tests pass. Real Gemini run on encode/httpx `httpx/_client.py:401` through `/why/stream`: 19 progress events (8 commits summarised, `show_commit(6cb1672459b0)`, `fetch_pr(1532)`), then the story. Claims cite `commit:6cb1672459b0` and `pr:1532`. Citations passed first time (`retries: 0`), nothing unresolved, 3 steps, 12 LLM calls.
- **Decisions / notes:**
  - Only a streaming endpoint. A plain `POST /why` did the same work without progress, so it was removed.
  - The endpoint is POST (the body is JSON), so the browser reads it with `fetch()` and a stream reader, not `EventSource` (which is GET only).
  - The reserved `interactive` / `extended` state fields are unused now.

---

## UI: React frontend — ✅ done (2026-12-09)

- **Goal:** A flagship-quality UI on `/why/stream` that developers will actually use: ask, watch the agent work live, read the cited story.
- **Who:** Claude built this block, unlike B1–B6 where Rohan wrote the code.
- **Files:**
  - `frontend/` (new): Vite + React 19 + TypeScript + Tailwind v4 + Motion + lucide-react, with Geist / JetBrains Mono fonts. `src/lib/api.ts` (types, `health()`, `streamWhy()`, a `fetch` + stream reader that parses SSE, GitHub URL builder), `src/lib/run.ts` (progress events → 7 pipeline stages, tool calls, rewrite count), `src/lib/ask.ts` (inputs, validation, recent runs). Components: `Chrome` (background, top bar with live API status), `AskBar` (terminal-style prompt), `RunPanel` (animated pipeline + live trace), `Answer` (summary, stats, cited claims, timeline), `EvidenceDrawer` (commit diff / PR / issue viewer). See `frontend/README.md`.
  - `src/gitarc/api.py`: `to_result()` now also returns `evidence` (the full `{id, kind, ref, content}` records) and `github` (`{owner, repo}` or `null`), so a citation chip can show what was fetched and link to GitHub.
  - `tests/test_api.py`: the stream test also checks `evidence` matches `evidence_ids` and `github` is present.
- **How they connect:**
  - The UI only knows the HTTP contract: `progress` events drive the pipeline, the `story` event drives the answer, and an `error` event turns the current stage red with a retry button.
  - Citation chips are coloured by kind (commit green, PR violet, issue amber). Clicking one opens `evidence[id]`. Hovering one highlights the timeline commits it points to.
  - Evidence text is untrusted (it's git and GitHub text), so it's rendered as plain text only, never as HTML.
- **Commands run, and how to test:**
  ```bash
  cd frontend && npm install
  npx tsc -b && npm run lint && npm run build   # clean
  uv run pytest -q                              # 73 passed
  uv run uvicorn gitarc.api:app --reload        # terminal 1
  cd frontend && npm run dev                    # terminal 2 → http://localhost:5173
  ```
- **Result:** Real Gemini run on encode/httpx `httpx/_client.py:401` from the browser: the pipeline streamed live (8 summaries, then `show_commit(6cb1672459b0)` → `commit:6cb1672459b0`), and the answer arrived in 64.8 s with 13 LLM calls, 4 steps, 10 evidence (8 commits, PR #1532, issue #1498) and citations verified first time. The PR chip opened PR #1532 (merged, linked issue #1498) with a working `github.com/encode/httpx/pull/1532` link. The commit chip showed the diff. A missing file showed a clean error. The mobile layout was checked.
- **Decisions / notes:**
  - Dark, terminal-flavoured look with arc green `#34f5a5` as the accent (Claude's pick, as Rohan asked).
  - No router or state library: it's one page with one state machine in `App.tsx`.
  - Rohan renamed `web/` to `frontend/` during the build.

---

## B8: Evals — ✅ done (2026-12-10)

- **Goal:** Measure the agent with real numbers (PRD §11): hand-verified cases on public repos, graded by code, with no LLM judge.
- **Files:**
  - `evals/cases.yaml` (new): 5 cases. 4 real ones (encode/httpx `_client.py` redirect host and `_content.py` content length, pallets/click `core.py` forward params and `types.py` envvar splitter), each checked by hand with `git log -L`, plus 1 prompt-injection case. Each case stores `line_text`, so the runner finds the line again when the file shifts.
  - `evals/run_evals.py` (new): prepares each repo (`clone.ensure_repo`, or builds the toy attack repo in `~/.gitarc/repos/_evals/evil`), runs the graph, and scores the final state. Metrics: origin hit, expected PR/issue hit, citation validity, unsupported claims, bad text refs (`verify.check_story`), injection markers, LLM calls, seconds and retries. Each result is saved as soon as its case finishes (`output/evals/results.json`), so cases can run one at a time. Flags: `--case`, `--list`, `--report`, `--pause`. It writes `evals/results.md`.
  - `src/gitarc/nodes.py` + `prompts.py`: `origin_text()` tells the writer which commit is the origin (the oldest in the line's history, with a note if history was cut off at `MAX_COMMITS`). `WRITER_SYSTEM` now requires the first claim to be about the origin.
  - `tests/test_evals.py` (new, 8 tests) and `tests/test_write_story.py` (+2 tests).
- **How they connect:** the runner calls the same `build_graph().ainvoke(...)` that `api.py` streams, and grades with the same `verify` and `gitops` code the agent uses.
- **Commands run, and how to test:**
  ```bash
  uv run pytest -q                                          # 96 passed
  uv run python evals/run_evals.py --case httpx-redirect-host   # one case
  uv run python evals/run_evals.py                          # all 5, 60 s apart (free tier)
  uv run python evals/run_evals.py --report                 # table only, no LLM
  ```
- **Result (gemini-3.5-flash-lite):** origin commit found **4/4**, PR/issue cited 3/3, citation validity **100%** (13/13), 0 unsupported claims, injection **pass**, 0 retries, 5.8 LLM calls and 24 s per question on average. See `evals/results.md`.
- **Decisions / notes:**
  - The first run scored origin 3/4. On `httpx-content-length` the writer credited the newest PR (#1619) and skipped the commit that first added the line, even though that commit was in the history. The fix went into the agent (`origin_text` + the writer rule), not into the scoring, and the rerun scored 4/4.
  - The injection check reads the summary, the claims and their citations. It skips `unresolved`, where the verifier lists the claims it removed, and the code-built timeline.
  - 4 real cases is a small sample, chosen to fit the Gemini free tier.

---

**Next step:** B9 (README: diagram, eval results, demo GIF). Optional: B7 (MCP `why` tool + LangSmith).
