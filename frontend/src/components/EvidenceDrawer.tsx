// Side drawer that shows one piece of evidence exactly as the agent fetched it.
import { useEffect } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import { X, ExternalLink, GitMerge, ShieldAlert } from 'lucide-react'
import type { Evidence, GitHubRepo } from '../lib/api'
import { githubUrl, kindOf, parseGhItem, shortId } from '../lib/api'
import { KindIcon } from './RunPanel'

interface Props {
  id: string | null
  evidence?: Record<string, Evidence>
  github?: GitHubRepo | null
  onClose: () => void
  onOpen: (id: string) => void
}

export function EvidenceDrawer({ id, evidence, github, onClose, onOpen }: Props) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const ev = id ? evidence?.[id] : undefined
  const url = id ? githubUrl(id, github, ev) : null
  const kind = id ? kindOf(id) : 'commit'
  const label = kind === 'commit' ? 'Commit' : kind === 'pr' ? 'Pull request' : kind === 'code' ? 'Code' : 'Issue'

  return (
    <AnimatePresence>
      {id && (
        <>
          <motion.div key="scrim" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
            onClick={onClose} className="fixed inset-0 z-40 bg-ink-950/70 backdrop-blur-sm" />
          <motion.aside key="panel" initial={{ x: '100%' }} animate={{ x: 0 }} exit={{ x: '100%' }}
            transition={{ type: 'spring', damping: 32, stiffness: 300 }}
            className="fixed inset-y-0 right-0 z-50 flex w-full max-w-2xl flex-col border-l border-white/10 bg-ink-900 shadow-2xl">
            <header className="flex items-center gap-3 border-b border-white/5 px-5 py-4">
              <span className="grid h-9 w-9 place-items-center rounded-lg border border-white/10 bg-white/[0.03]"><KindIcon id={id} size={16} /></span>
              <div className="min-w-0 flex-1">
                <div className="font-mono text-[10.5px] uppercase tracking-widest text-ink-500">{label} · evidence</div>
                <div className="truncate font-mono text-sm text-ink-100">{id}</div>
              </div>
              {url && (
                <a href={url} target="_blank" rel="noreferrer"
                  className="flex items-center gap-1.5 rounded-lg border border-white/10 px-3 py-1.5 text-xs text-ink-200 transition hover:border-arc/50 hover:text-arc">
                  Open on GitHub <ExternalLink size={12} />
                </a>
              )}
              <button onClick={onClose} className="rounded-lg p-1.5 text-ink-400 transition hover:bg-white/5 hover:text-white" aria-label="Close"><X size={18} /></button>
            </header>
            <div className="flex items-center gap-2 border-b border-issue/10 bg-issue/[0.03] px-5 py-2 text-[11px] text-ink-400">
              <ShieldAlert size={12} className="text-issue/70" /> Raw text as fetched by the agent. Untrusted: shown verbatim, never executed.
            </div>
            <div className="flex-1 overflow-y-auto">
              {!ev ? (
                <div className="p-6 text-sm text-ink-400">
                  The content for this evidence wasn't sent by the API.
                  {url && <> You can still <a className="text-arc underline" href={url} target="_blank" rel="noreferrer">open it on GitHub</a>.</>}
                </div>
              ) : ev.kind === 'code' ? <CodeView ev={ev} /> : ev.kind === 'commit' ? <CommitView ev={ev} /> : <GhItemView ev={ev} onOpen={onOpen} evidence={evidence} />}
            </div>
          </motion.aside>
        </>
      )}
    </AnimatePresence>
  )
}

// C7: code evidence is already numbered (" 42 | code"), so show it as is.
function CodeView({ ev }: { ev: Evidence }) {
  return <pre className="overflow-x-auto p-5 font-mono text-[12px] leading-relaxed text-ink-200">{ev.content}</pre>
}

function CommitView({ ev }: { ev: Evidence }) {
  const lines = ev.content.split('\n')
  const diffAt = lines.findIndex(l => l.startsWith('diff --git') || l === '---')
  const head = diffAt < 0 ? lines : lines.slice(0, diffAt)
  const diff = diffAt < 0 ? [] : lines.slice(diffAt)
  const meta = Object.fromEntries(head.slice(0, 4).flatMap(l => {
    const m = l.match(/^(commit|Author|Date):?\s+(.*)$/)
    return m ? [[m[1].toLowerCase(), m[2]]] : []
  }))
  const message = head.filter(l => !/^(commit|Author|Date):?\s/.test(l)).join('\n').trim()
  const [subject, ...body] = message.split('\n')

  return (
    <div className="p-5">
      <h3 className="text-lg font-medium leading-snug text-white">{subject}</h3>
      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 font-mono text-[11.5px] text-ink-400">
        {meta.author && <span>by <span className="text-ink-200">{meta.author}</span></span>}
        {meta.date && <span>{new Date(meta.date).toLocaleString()}</span>}
        <span className="text-arc">{ev.ref.slice(0, 12)}</span>
      </div>
      {body.join('\n').trim() && (
        <pre className="mt-4 whitespace-pre-wrap rounded-lg border border-white/5 bg-white/[0.02] p-3 font-mono text-[12px] leading-relaxed text-ink-300">{body.join('\n').trim()}</pre>
      )}
      {diff.length > 0 && (
        <div className="mt-5 overflow-hidden rounded-xl border border-white/[0.07] bg-ink-950">
          <div className="border-b border-white/5 px-3 py-1.5 font-mono text-[10.5px] uppercase tracking-widest text-ink-500">diff · target lines</div>
          <pre className="overflow-x-auto py-2 font-mono text-[12px] leading-[1.65]">
            {diff.map((l, i) => <div key={i} className={`px-3 ${diffClass(l)}`}>{l || ' '}</div>)}
          </pre>
        </div>
      )}
    </div>
  )
}

function diffClass(l: string) {
  if (l.startsWith('+++') || l.startsWith('---') || l.startsWith('diff --git')) return 'text-ink-500'
  if (l.startsWith('+')) return 'bg-arc/[0.08] text-arc'
  if (l.startsWith('-')) return 'bg-bad/[0.08] text-bad'
  if (l.startsWith('@@')) return 'text-pr'
  return 'text-ink-300'
}

function GhItemView({ ev, evidence, onOpen }: { ev: Evidence; evidence?: Record<string, Evidence>; onOpen: (id: string) => void }) {
  const it = parseGhItem(ev)
  if (!it) return <pre className="whitespace-pre-wrap p-5 font-mono text-xs text-ink-300">{ev.content}</pre>
  const merged = !!it.merged_at
  const state = merged ? 'merged' : it.state
  const stateCls = merged ? 'bg-pr/15 text-pr border-pr/30' : it.state === 'open' ? 'bg-arc/15 text-arc border-arc/30' : 'bg-white/5 text-ink-300 border-white/10'
  return (
    <div className="p-5">
      <div className="flex items-start gap-3">
        <h3 className="flex-1 text-lg font-medium leading-snug text-white">
          {it.title} <span className="font-normal text-ink-500">#{it.number}</span>
        </h3>
        <span className={`flex shrink-0 items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs capitalize ${stateCls}`}>
          {merged && <GitMerge size={12} />}{state}
        </span>
      </div>
      {it.merged_at && <div className="mt-1 font-mono text-[11.5px] text-ink-400">merged {new Date(it.merged_at).toLocaleDateString()}</div>}
      {it.linked_issues && it.linked_issues.length > 0 && (
        <div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-ink-400">
          linked issues
          {it.linked_issues.map(n => {
            const id = `issue:${n}`
            return evidence?.[id]
              ? <button key={n} onClick={() => onOpen(id)} className="rounded-md border border-issue/30 bg-issue/[0.07] px-1.5 py-0.5 font-mono text-issue hover:bg-issue/15">{shortId(id)}</button>
              : <span key={n} className="font-mono text-ink-500">#{n}</span>
          })}
        </div>
      )}
      <Markdownish text={it.body || '(no description)'} />
    </div>
  )
}

// Just enough rendering for PR bodies: fenced code blocks and paragraphs. No HTML is ever injected.
function Markdownish({ text }: { text: string }) {
  const parts = text.replace(/\r\n/g, '\n').split(/```[a-z]*\n?/)
  return (
    <div className="mt-5 space-y-3 text-[14px] leading-relaxed text-ink-200">
      {parts.map((p, i) => i % 2 === 1
        ? <pre key={i} className="overflow-x-auto rounded-lg border border-white/5 bg-ink-950 p-3 font-mono text-[12px] text-arc/90">{p.trimEnd()}</pre>
        : p.trim() && <p key={i} className="whitespace-pre-wrap">{p.trim()}</p>)}
    </div>
  )
}
