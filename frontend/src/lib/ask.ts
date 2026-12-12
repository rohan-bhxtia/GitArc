// The ask form's values, validation, GitHub-link parsing and the recent-runs list (localStorage).
import type { WhyRequest } from './api'

// Two ways to point at a repo:
//   github: paste a link, owner + repo are read from it, the backend clones it.
//   local:  a folder with a git clone on this machine, e.g. ~/repos/httpx.
export type Source = 'github' | 'local'

export interface AskValues {
  source: Source
  link: string      // what was pasted (github)
  owner: string     // read from the link (github)
  repo: string      // read from the link (github)
  path: string      // local folder (local)
  file: string
  line: string
  end: string
}

export const EXAMPLE_GITHUB: AskValues = {
  source: 'github', link: 'https://github.com/pallets/click', owner: 'pallets', repo: 'click',
  path: '', file: 'src/click/core.py', line: '2400', end: '',
}
export const EXAMPLE_LOCAL: AskValues = {
  source: 'local', link: '', owner: '', repo: '', path: '~/repos/httpx', file: 'httpx/_client.py', line: '401', end: '',
}
export const EMPTY: AskValues = { source: 'github', link: '', owner: '', repo: '', path: '', file: '', line: '', end: '' }
const RECENT_KEY = 'gitarc.recent.v4'

export function loadRecent(): AskValues[] {
  try {
    const list = JSON.parse(localStorage.getItem(RECENT_KEY) ?? '[]')
    return Array.isArray(list) ? list.filter((x: AskValues) => x?.source && x?.file) : []
  } catch { return [] }
}
export function saveRecent(v: AskValues) {
  const list = [v, ...loadRecent().filter(x => label(x) !== label(v))].slice(0, 5)
  localStorage.setItem(RECENT_KEY, JSON.stringify(list))
}

// One message per field, so each input can show its own problem.
export type AskErrors = Partial<Record<'link' | 'path' | 'file' | 'line' | 'end', string>>

export function validate(v: AskValues): AskErrors {
  const e: AskErrors = {}
  if (v.source === 'github') {
    if (!v.link.trim()) e.link = 'Paste a GitHub repo link, e.g. https://github.com/pallets/click'
    else if (!v.owner || !v.repo) e.link = "That isn't a github.com repo link"
  } else if (!v.path.trim()) e.path = 'The folder of a cloned repo, e.g. ~/repos/httpx'
  if (!v.file.trim()) e.file = 'Path inside the repo, e.g. src/click/core.py'
  const line = Number(v.line)
  if (!v.line.trim()) e.line = 'Which line?'
  else if (!Number.isInteger(line) || line < 1) e.line = 'A whole number from 1'
  if (v.end.trim()) {
    const end = Number(v.end)
    if (!Number.isInteger(end) || end < line) e.end = 'Must be ≥ the start line'
    else if (end - line + 1 > 100) e.end = 'At most 100 lines at once'
  }
  return e
}

export function toRequest(v: AskValues): WhyRequest {
  const where = v.source === 'github' ? { owner: v.owner, repo: v.repo } : { repo: v.path.trim() }
  return {
    ...where,
    file: v.file.trim().replace(/^\/+/, ''),
    line: Number(v.line),
    end_line: v.end.trim() ? Number(v.end) : null,
  }
}

const NAME = /^[A-Za-z0-9_.-]{1,100}$/

export interface ParsedLink { owner: string; repo: string; file?: string; line?: string; end?: string }

// Reads owner and repo (and, if the link has them, file and lines) from a GitHub link:
//   https://github.com/pallets/click
//   github.com/encode/httpx/blob/master/httpx/_client.py#L401-L405
//   git@github.com:pallets/click.git
export function parseGithubLink(text: string): ParsedLink | null {
  const t = text.trim()
  const m = t.match(/^(?:https?:\/\/)?(?:www\.)?github\.com\/([^/\s]+)\/([^/\s#?]+)(?:\/blob\/[^/\s]+\/([^#?\s]+))?(?:[^#\s]*#L(\d+)(?:-L(\d+))?)?/i)
    ?? t.match(/^git@github\.com:([^/\s]+)\/([^/\s]+?)(?:\.git)?$/i)
  if (!m) return null
  const owner = m[1], repo = m[2].replace(/\.git$/, '')
  if (!NAME.test(owner) || !NAME.test(repo) || ['.', '..'].includes(owner) || ['.', '..'].includes(repo)) return null
  return {
    owner, repo,
    file: m[3] ? decodeURIComponent(m[3]) : undefined,
    line: m[4], end: m[5] && m[5] !== m[4] ? m[5] : undefined,
  }
}

export function repoLabel(v: AskValues): string {
  return v.source === 'github' ? `${v.owner}/${v.repo}` : (v.path.split('/').filter(Boolean).pop() ?? v.path)
}

export function label(v: AskValues): string {
  return `${repoLabel(v)} · ${v.file.split('/').pop()}:${v.line}${v.end ? `–${v.end}` : ''}`
}
