// Turns the raw progress events into the pipeline the UI draws.
import type { ProgressEvent } from './api'

export type StageId = 'clone' | 'validate' | 'history' | 'summarize' | 'timeline' | 'investigate' | 'write' | 'verify'
export type StageState = 'pending' | 'active' | 'done' | 'failed'

export const STAGES: { id: StageId; label: string; hint: string; nodes: string[] }[] = [
  { id: 'clone', label: 'Clone from GitHub', hint: 'first run clones, later runs pull new commits', nodes: ['clone'] },
  { id: 'validate', label: 'Validate target', hint: 'path, file and line range', nodes: ['validate_target'] },
  { id: 'history', label: 'Trace line history', hint: 'git log -L over the range', nodes: ['line_history'] },
  { id: 'summarize', label: 'Summarise commits', hint: 'parallel LLM reads of each diff', nodes: ['summarize_commit'] },
  { id: 'timeline', label: 'Build timeline', hint: 'order the story of the code', nodes: ['build_timeline'] },
  { id: 'investigate', label: 'Investigate', hint: 'agent pulls commits, PRs, issues', nodes: ['investigator', 'tools'] },
  { id: 'write', label: 'Write the story', hint: 'every claim must cite evidence', nodes: ['write_story'] },
  { id: 'verify', label: 'Verify citations', hint: 'reject anything not fetched', nodes: ['verify_citations'] },
]

const stageIndex = (node: string) => STAGES.findIndex(s => s.nodes.includes(node))

// The clone stage only exists for GitHub runs.
export const stagesFor = (github: boolean) => STAGES.filter(s => github || s.id !== 'clone')

export interface ToolStep { call: string; result?: string; ok?: boolean }

export interface RunView {
  states: Record<StageId, StageState>
  commits: number | null
  summarized: number
  timelineSize: number | null
  tools: ToolStep[]
  rewrites: number
  cloneNote: string | null
  stageTimes: Partial<Record<StageId, number>>
}

// status: 'running' | 'done' | 'error' — decides what the last active stage becomes.
export function deriveRun(events: ProgressEvent[], status: 'running' | 'done' | 'error'): RunView {
  const states = Object.fromEntries(STAGES.map(s => [s.id, 'pending'])) as Record<StageId, StageState>
  const stageTimes: RunView['stageTimes'] = {}
  let furthest = -1
  let commits: number | null = null
  let summarized = 0
  let timelineSize: number | null = null
  let rewrites = 0
  let cloneNote: string | null = null
  const tools: ToolStep[] = []

  for (const e of events) {
    const i = stageIndex(e.node)
    if (i < 0) continue
    furthest = Math.max(furthest, i)
    stageTimes[STAGES[i].id] = e.at
    if (e.node === 'clone') cloneNote = /^Cloned/.test(e.message) ? 'cloned' : /^Updated/.test(e.message) ? 'updated' : /^Couldn/.test(e.message) ? 'cached copy' : null
    if (e.node === 'line_history') commits = Number(e.message.match(/Found (\d+)/)?.[1] ?? 0)
    if (e.node === 'summarize_commit') {
      const m = e.message.match(/(\d+)\/(\d+)/)
      summarized = m ? Number(m[1]) : summarized + 1
    }
    if (e.node === 'build_timeline') timelineSize = Number(e.message.match(/of (\d+)/)?.[1] ?? 0)
    if (e.node === 'investigator' && e.message.startsWith('Investigator asks for ')) {
      for (const c of splitCalls(e.message.slice('Investigator asks for '.length))) tools.push({ call: c })
    }
    if (e.node === 'tools') {
      const pending = tools.filter(t => t.result === undefined)
      const ok = e.message.startsWith('Fetched ')
      if (ok) {
        const ids = e.message.slice('Fetched '.length).split(', ')
        pending.forEach((t, k) => { t.result = ids[k] ?? 'no result'; t.ok = !!ids[k] })
      } else pending.forEach(t => { t.result = 'tool call failed'; t.ok = false })
    }
    if (e.node === 'verify_citations' && /rewriting/.test(e.message)) rewrites++
  }

  STAGES.forEach((s, i) => {
    if (i < furthest) states[s.id] = 'done'
    else if (i === furthest) states[s.id] = status === 'done' ? 'done' : status === 'error' ? 'failed' : 'active'
  })
  // A rewrite sends the run back to write_story: show both as working.
  const last = events.at(-1)
  if (status === 'running' && last?.node === 'verify_citations' && /rewriting/.test(last.message)) {
    states.write = 'active'; states.verify = 'active'
  }
  return { states, commits, summarized, timelineSize, tools, rewrites, cloneNote, stageTimes }
}

// "show_commit(abc), fetch_pr(12)" -> ["show_commit(abc)", "fetch_pr(12)"]
function splitCalls(s: string): string[] {
  const out: string[] = []
  let depth = 0, cur = ''
  for (const ch of s) {
    if (ch === '(') depth++
    if (ch === ')') depth--
    if (ch === ',' && depth === 0) { out.push(cur.trim()); cur = ''; continue }
    cur += ch
  }
  if (cur.trim()) out.push(cur.trim())
  return out
}

export function fmtSecs(ms: number): string {
  return `${(ms / 1000).toFixed(1)}s`
}
