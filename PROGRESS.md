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
  - **Rate limits:** sending all 8 summaries at once hit the free-tier limit, and every summary fell back to the commit subject. `{'max_concurrency': 2}` fixed it. Plan: add `MAX_PARALLEL_LLM = 2` to `config.py` and pass it from the CLI.
  - `AIMessage.content` can be a list of blocks (text plus a thinking signature), so use `.text` to get plain text.
  - **Still to tidy:** `.env.example` says `gemini-flash-lite-latest` while `config.py` uses `gemini-3.5-flash-lite`. Pick one.

---

## B4: Investigator + story — ⏳ upcoming

- **Goal:** A ReAct investigator reads the timeline and chooses which evidence to fetch (`show_commit`, `fetch_pr`, `fetch_issue`) through the MCP server, with a 4-step budget. Then `write_story` writes a cited `Story`.
- **Needs:** B3 committed and pushed.

---

**Next step:** add `MAX_PARALLEL_LLM = 2` to `config.py`, commit and push B3, then start B4.
