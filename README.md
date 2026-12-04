<div align="center">

# 🏺 GitArchaeologist

### Why is this code like this?

Point it at a line of code. It digs through the git history<br>and tells you why the line exists, with sources.

![Status](https://img.shields.io/badge/status-in_development-orange)
![Python](https://img.shields.io/badge/python-3.12+-3776AB?logo=python&logoColor=white)
![LangGraph](https://img.shields.io/badge/agent-LangGraph-1C3C3C)
![MCP](https://img.shields.io/badge/protocol-MCP-6E56CF)

[The problem](#the-problem) · [How it works](#how-it-works) · [Try it](#try-it-today) · [Status](#project-status) · [Security](#security)

</div>

---

> [!NOTE]
> GitArchaeologist (`gitarc`) is being built in the open. The git history layer exists today. The agent, CLI and MCP server are next. See [project status](#project-status).

## The problem

You find this in a codebase:

```python
time.sleep(0.3)  # don't remove
```

Can you delete it? `git blame` tells you who wrote it and when, but not **why**. To find that out, you read the commit, walk back through older ones, find the pull request, then read the issue behind it.

GitArchaeologist is designed to do that digging for you:

```console
$ gitarc why ./my-repo src/auth.py:142
```

> Added in `a3f9c1e` (Mar 2025) to fix a race condition during token refresh (PR #212, issue #198). Briefly removed in `7b21d04` (PR #301), which broke login on slow networks, and restored two days later in `c90e2aa`.

<sub>Example of the planned output. The commits and PRs are made up.</sub>

## How it works

**The LLM interprets. Plain code fetches and verifies.**

```mermaid
flowchart TD
    A(["file:line"]) --> B["Validate the input"]
    B --> C["Find commits that touched the line"]
    C --> D["Summarise each commit, in parallel"]
    D --> E["Build a timeline"]
    E --> F["Investigate: read commits, PRs, issues"]
    F -->|"out of steps"| G{"Ask the user: dig deeper?"}
    G -->|"yes"| F
    G -->|"no"| H["Write the story"]
    F -->|"enough evidence"| H
    H --> I{"Verify every citation"}
    I -->|"failed, up to 2 retries"| H
    I -->|"done"| J(["Cited story"])

    classDef code fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
    classDef llm fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
    classDef human fill:#fef3c7,stroke:#d97706,color:#78350f
    class B,C,E,I code
    class D,F,H llm
    class G human
```

<div align="center">🟦 plain code &nbsp;&nbsp; 🟪 LLM &nbsp;&nbsp; 🟨 human</div>

<br>

| Design choice | Why |
|---|---|
| **No evidence, no claim** | Every claim must cite a commit, PR or issue fetched during that run. Claims that still fail after the retries are dropped and listed as unresolved. |
| **Fixed budgets** | Limits on commits, diff size, agent steps and LLM calls stop a run from spiralling. |
| **You approve extra digging** | When the steps run out, the run pauses and asks. You can quit and resume later. |
| **GitHub is optional** | PRs and issues add context, but local git history is enough to run. |

## Try it today

The git history layer works without an API key. You need [uv](https://docs.astral.sh/uv/) and git.

```bash
git clone https://github.com/rohan-bhxtia/GitArc.git
cd GitArc
uv sync
```

List the commits that touched a line, newest first. Replace the repo path, file and line number with your own:

```bash
uv run python -c '
from gitarc.gitops import line_history

for c in line_history("/path/to/repo", "src/app.py", 42):
    print(c.sha[:7], c.date[:10], c.subject)
'
```

By default, the repo must be inside your home folder. Set `GITARC_ALLOWED_ROOT` to change that.

## Planned interface

**Command line**

```bash
gitarc why <repo> <file>:<line>[-<end_line>]   # explain a line or a small range
gitarc resume <thread_id>                      # continue a paused run
gitarc serve-mcp                               # start the MCP server
```

**MCP server**, for clients such as Claude Desktop and Cursor

| Tool | What it returns |
|---|---|
| `why` | The full cited story for a line |
| `line_history` | Commits that touched the given lines |
| `show_commit` | One commit's message and diff |
| `fetch_pr` | A pull request's description and status |
| `fetch_issue` | An issue's description and status |

## Project status

- [x] Config, limits and data schemas
- [x] Git layer: input checks, line history, commit lookup
- [ ] GitHub PR and issue fetching
- [ ] MCP server
- [ ] Commit summaries and timeline
- [ ] Investigator agent and story writer
- [ ] Citation verifier with retries
- [ ] Pause and resume
- [ ] CLI
- [ ] Tests and evals, with measured results published here

**Later:** whole-function explanations, cached summaries, GitLab support and a VS Code extension.

## Configuration

Set these as environment variables or in a `.env` file. Never commit your `.env`.

| Variable | Default | Purpose |
|---|---|---|
| `GITARC_ALLOWED_ROOT` | Your home folder | Repos outside this folder are refused |
| `GITARC_MODEL` | `gemini-flash-latest` | Gemini model for the agent *(planned)* |
| `GITHUB_TOKEN` | None | Read-only token for PRs and issues *(planned)* |
| `GITARC_CHECKPOINT_DB` | `.gitarc_checkpoints.sqlite` | Where paused runs are saved *(planned)* |

## Security

Commit messages and PR descriptions can be written by anyone, so they are treated as untrusted.

**In place**
- Git runs without a shell, with a 10-second timeout
- Only a short list of git subcommands is allowed
- Repo and file paths are checked so they can't escape the allowed folder
- Commit SHAs are checked before they reach git

**Planned**
- Git and GitHub text is marked as evidence, never as instructions, before the LLM sees it
- Tests with a planted malicious commit message

## Project layout

```text
src/gitarc/
├── config.py     limits and environment settings
├── schemas.py    data shapes: commits, evidence, claims, story
└── gitops.py     safe access to git history
prd.md            full requirements and design
```

## Built with

[LangGraph](https://github.com/langchain-ai/langgraph) and [LangChain](https://github.com/langchain-ai/langchain) for the agent, Gemini as the model, [FastMCP](https://github.com/jlowin/fastmcp) for the MCP server, [Pydantic](https://github.com/pydantic/pydantic) for schemas, and [Typer](https://github.com/fastapi/typer) for the CLI.

---

<div align="center">

Built by [Rohan Bhatia](https://github.com/rohan-bhxtia) · Read the [full design](prd.md)

</div>
