// Talks to the gitarc FastAPI server: GET /health and POST /why/stream (SSE).

export const API_URL = (import.meta.env.VITE_API_URL as string | undefined) ?? 'http://localhost:8000'

export type Kind = 'commit' | 'pr' | 'issue' | 'code'

export interface Evidence { id: string; kind: Kind; ref: string; content: string }
export interface Claim { text: string; evidence_ids: string[] }
export interface TimelineEntry { sha: string; date: string; event: string; evidence_ids: string[] }
export interface HistoryQuality { level: 'strong' | 'weak' | 'none'; reason: string; weak_shas: string[] }
export type Importance = 'unknown' | 'low' | 'medium' | 'high' | 'critical'
export interface CodeAnalysis {
  what_it_does: Claim[]; if_removed: Claim[]; importance: Importance | null; importance_reasons: Claim[]
}
export interface Story {
  summary: string; claims: Claim[]; timeline: TimelineEntry[]; unresolved: string[]
  history_quality?: HistoryQuality | null   // C2: is the commit history good enough?
  code?: CodeAnalysis | null                // C5: "What it does (from code)"
}
export interface GitHubRepo { owner: string; repo: string }

export interface WhyResult {
  story: Story
  evidence_ids: string[]
  evidence?: Record<string, Evidence>
  github?: GitHubRepo | null
  notes: string[]
  llm_calls: number
  steps_used: number
  retries: number
}

// With owner: repo is a GitHub repo name (the API clones it). Without: repo is a local folder.
export interface WhyRequest { owner?: string; repo: string; file: string; line: number; end_line?: number | null }
export interface ProgressEvent { node: string; message: string; at: number }

export interface StreamHandlers {
  onProgress: (e: ProgressEvent) => void
  onStory: (r: WhyResult) => void
  onError: (detail: string) => void
}

export async function health(): Promise<{ status: string; model: string }> {
  // const r = await fetch(`${API_URL}/api/status`, { cache: 'no-store'})
  const r = await fetch(`${API_URL}/api/status`, { cache: 'no-store'})
  if (!r.ok) throw new Error(`HTTP ${r.status}`)
  return r.json()
}

// POSTs the question and feeds each SSE event to the handlers as it arrives.
// EventSource can't POST, so we read the response body stream ourselves.
export async function streamWhy(req: WhyRequest, h: StreamHandlers, signal: AbortSignal): Promise<void> {
  const started = performance.now()
  let res: Response
  try {
    res = await fetch(`${API_URL}/why/stream`, {
      method: 'POST',
      headers: { 'content-type': 'application/json', accept: 'text/event-stream' },
      body: JSON.stringify(req),
      signal,
    })
  } catch {
    if (signal.aborted) return
    h.onError(`Can't reach the gitarc API at ${API_URL}. Is uvicorn running?`)
    return
  }
  if (!res.ok || !res.body) {
    let detail = `HTTP ${res.status}`
    try {
      const j = await res.json()
      detail = typeof j.detail === 'string' ? j.detail
        : Array.isArray(j.detail) ? j.detail.map((d: { loc?: string[]; msg: string }) => `${d.loc?.slice(1).join('.')}: ${d.msg}`).join('; ')
        : detail
    } catch { /* not json */ }
    h.onError(detail)
    return
  }

  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader()
  let buf = ''
  let finished = false
  const dispatch = (block: string) => {
    let event = 'message'
    const data: string[] = []
    for (const line of block.split(/\r?\n/)) {
      if (line.startsWith('event:')) event = line.slice(6).trim()
      else if (line.startsWith('data:')) data.push(line.slice(5).replace(/^ /, ''))
    }
    if (!data.length) return
    let payload: any
    try { payload = JSON.parse(data.join('\n')) } catch { return }
    if (event === 'progress') h.onProgress({ ...payload, at: performance.now() - started })
    else if (event === 'story') { finished = true; h.onStory(payload) }
    else if (event === 'error') { finished = true; h.onError(payload.detail ?? 'Unknown error') }
  }
  try {
    for (;;) {
      const { value, done } = await reader.read()
      if (done) break
      buf += value
      const parts = buf.split(/\r?\n\r?\n/)
      buf = parts.pop() ?? ''
      parts.forEach(dispatch)
    }
    if (buf.trim()) dispatch(buf)
  } catch {
    if (signal.aborted) return
    h.onError('The stream was interrupted.')
    return
  }
  if (!finished && !signal.aborted) h.onError('The stream ended without a story.')
}

// --- evidence helpers ---------------------------------------------------

export function kindOf(id: string): Kind {
  return id.startsWith('pr:') ? 'pr' : id.startsWith('issue:') ? 'issue' : id.startsWith('code:') ? 'code' : 'commit'
}

export function shortId(id: string): string {
  const [k, v] = id.split(':')
  if (k === 'code') return id.slice(5).split('/').pop()!   // code:src/app.py:10-24 -> app.py:10-24
  return k === 'commit' ? v.slice(0, 7) : `#${v}`
}

export function githubUrl(id: string, gh?: GitHubRepo | null, ev?: Evidence): string | null {
  if (!gh) return null
  const base = `https://github.com/${gh.owner}/${gh.repo}`
  const ref = ev?.ref ?? id.split(':')[1]
  const k = kindOf(id)
  if (k === 'code') {   // code:path:10-24 -> blob link with line anchors
    const m = id.match(/^code:(.+):(\d+)(?:-(\d+))?$/)
    return m && m[1] !== 'usages' ? `${base}/blob/HEAD/${m[1]}#L${m[2]}${m[3] ? `-L${m[3]}` : ''}` : null
  }
  return k === 'commit' ? `${base}/commit/${ref}` : k === 'pr' ? `${base}/pull/${ref}` : `${base}/issues/${ref}`
}

export interface GhItem {
  number: number; title: string; body: string; state: string
  merged_at?: string | null; url?: string; linked_issues?: number[]
}

export function parseGhItem(ev: Evidence): GhItem | null {
  try { return JSON.parse(ev.content) } catch { return null }
}
