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

## B3: Map-reduce over commits — ⏳ upcoming

- **Goal:** Given `file:line`, get its commits, have Gemini summarise each commit in parallel (LangGraph `Send`), then merge the summaries into a timeline.
- **Files planned (in order):** `llm.py` → `prompts.py` → `state.py` → `nodes.py` → `graph.py`, plus tests.
- **Stack:** LangGraph, `langchain-google-genai` (`gemini-flash-latest`), pydantic structured output (`CommitSummary`, `TimelineEntry`), and a fake model for tests.
- **Needs:** `GOOGLE_API_KEY` in `.env`.

---

**Next step:** write `llm.py` and run the "gitarc ok" check.
