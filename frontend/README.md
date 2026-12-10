# gitarc · frontend

The React UI for gitarc. You ask "why does this line exist?", watch the agent work live, then read the cited story.

## Run it

The API has to be running first (from the repo root):

```bash
uv run uvicorn gitarc.api:app --reload      # http://localhost:8000
```

Then, in another terminal:

```bash
cd frontend
npm install
npm run dev                                 # http://localhost:5173
```

The UI calls `http://localhost:8000` by default. To point it somewhere else, copy `.env.example` to `.env` and set `VITE_API_URL`. The API only allows the origins in `GITARC_CORS_ORIGINS` (default `http://localhost:5173`).

| Command | What it does |
|---|---|
| `npm run dev` | Dev server with hot reload |
| `npm run build` | Typecheck + production build into `dist/` |
| `npm run lint` | oxlint |

## What's on the page

1. **Ask bar.** A terminal-style prompt: `gitarc why <repo> <file>:<line>–<end>`. Press `/` to jump to the line field and `⏎` to run. Recent questions are kept in localStorage.
2. **Live run.** `POST /why/stream` is read with `fetch()` and a stream reader. `EventSource` can't POST. Each `progress` event lights up a stage of the pipeline: validate, trace history, summarise (n/N bar), timeline, investigate (each tool call and what it fetched), write and verify. The raw trace scrolls on the right. The panel folds away once the answer arrives.
3. **Answer.** The summary, stats (time, LLM calls, steps, evidence by kind, citation check), the cited claims and the commit timeline. Timeline entries that a claim cites glow, and hovering a citation highlights its commit.
4. **Evidence drawer.** Clicking any citation chip opens the exact text the agent fetched. Commits show their diff, and PRs and issues show their title, state, linked issues and body. If the repo has a GitHub remote, there's an "Open on GitHub" link. The text is untrusted, so it's rendered as plain text and never as HTML.

Colour code: **commit = green**, **PR = violet**, **issue = amber**.

## Code map

```
src/
  App.tsx                 page state: idle → running → done | error
  lib/api.ts              types, health(), streamWhy() SSE reader, GitHub links
  lib/run.ts              progress events → pipeline stage states
  lib/ask.ts              ask-bar values, validation, recent list
  components/
    Chrome.tsx            background, logo, top bar with API status
    AskBar.tsx            the terminal prompt
    RunPanel.tsx          live pipeline + trace
    Answer.tsx            summary, stats, claims, timeline, citation chips
    EvidenceDrawer.tsx    commit / PR / issue viewer
```

Stack: Vite, React 19, TypeScript, Tailwind CSS v4, Motion (animation), lucide-react (icons), Geist + JetBrains Mono (fonts).
