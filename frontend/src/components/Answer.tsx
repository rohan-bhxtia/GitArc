// The finished story: summary, cited claims, timeline, open questions, stats.
import { useState } from 'react'
import { motion } from 'motion/react'
import { AlertTriangle, ShieldCheck, Sparkles, Copy, Check, FileCode2, ExternalLink, NotebookPen, Search } from 'lucide-react'
import type { Claim, CodeAnalysis, WhyRequest, WhyResult } from '../lib/api'
import { kindOf, shortId } from '../lib/api'
import { fmtSecs } from '../lib/run'
import { KindIcon } from './RunPanel'

const CHIP: Record<string, string> = {
  commit: 'border-arc/30 bg-arc/[0.07] text-arc hover:bg-arc/15 hover:border-arc/60 hover:shadow-[0_0_14px_-2px_rgba(52,245,165,.6)]',
  pr: 'border-pr/30 bg-pr/[0.07] text-pr hover:bg-pr/15 hover:border-pr/60 hover:shadow-[0_0_14px_-2px_rgba(167,139,250,.6)]',
  issue: 'border-issue/30 bg-issue/[0.07] text-issue hover:bg-issue/15 hover:border-issue/60 hover:shadow-[0_0_14px_-2px_rgba(251,191,36,.55)]',
  code: 'border-sky-300/30 bg-sky-300/[0.07] text-sky-300 hover:bg-sky-300/15 hover:border-sky-300/60',
}

export function Chip({ id, onOpen, onHover }: { id: string; onOpen: (id: string) => void; onHover?: (id: string | null) => void }) {
  const k = kindOf(id)
  return (
    <button onClick={() => onOpen(id)} onMouseEnter={() => onHover?.(id)} onMouseLeave={() => onHover?.(null)}
      className={`inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 font-mono text-[11px] transition-all ${CHIP[k]}`}>
      <KindIcon id={id} size={11} />{k === 'pr' ? 'PR ' : k === 'issue' ? 'issue ' : ''}{shortId(id)}
    </button>
  )
}

const rise = (i: number) => ({ initial: { opacity: 0, y: 18 }, animate: { opacity: 1, y: 0 },
  transition: { delay: 0.08 * i, duration: 0.55, ease: [0.22, 1, 0.36, 1] as const } })

interface Props { result: WhyResult; request: WhyRequest; durationMs: number; onOpen: (id: string) => void }

export function Answer({ result, request, durationMs, onOpen }: Props) {
  const { story } = result
  const [hover, setHover] = useState<string | null>(null)
  const cited = new Set(story.claims.flatMap(c => c.evidence_ids))
  const counts = { commit: 0, pr: 0, issue: 0, code: 0 }
  const weak = story.history_quality && story.history_quality.level !== 'strong'
  for (const id of result.evidence_ids) counts[kindOf(id)]++
  const target = `${request.file}:${request.line}${request.end_line ? `–${request.end_line}` : ''}`

  return (
    <div className="space-y-6">
      {/* summary */}
      <motion.section {...rise(0)} className="glow-border relative overflow-hidden rounded-2xl p-6 sm:p-8">
        <div className="pointer-events-none absolute -right-24 -top-24 h-64 w-64 rounded-full bg-arc/10 blur-3xl" />
        <div className="mb-4 flex flex-wrap items-center gap-2 font-mono text-[11px]">
          <span className="flex items-center gap-1.5 rounded-full bg-arc/10 px-2.5 py-1 text-arc"><Sparkles size={12} /> the answer</span>
          <span className="flex items-center gap-1.5 rounded-full border border-white/10 px-2.5 py-1 text-ink-300">
            <FileCode2 size={12} /> {target}
          </span>
          {result.github && (
            <a href={`https://github.com/${result.github.owner}/${result.github.repo}`} target="_blank" rel="noreferrer"
              className="flex items-center gap-1.5 rounded-full border border-white/10 px-2.5 py-1 text-ink-300 transition hover:border-white/30 hover:text-white">
              {result.github.owner}/{result.github.repo} <ExternalLink size={11} />
            </a>
          )}
          <CopyButton text={toMarkdown(result, target)} />
        </div>
        <p className="text-balance text-xl leading-relaxed text-ink-100 sm:text-[22px]">{story.summary}</p>
        {weak && <WeakHistory reason={story.history_quality!.reason} />}
      </motion.section>

      {/* C7: from code. Shown first when the history is weak, since it carries the answer. */}
      {weak && story.code && <CodeSection code={story.code} onOpen={onOpen} />}

      {/* stats */}
      <motion.div {...rise(1)} className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        <Stat label="time" value={fmtSecs(durationMs)} />
        <Stat label="llm calls" value={result.llm_calls} />
        <Stat label="agent steps" value={result.steps_used} />
        <Stat label="evidence" value={result.evidence_ids.length}
          sub={<span className="flex gap-2"><span className="text-arc">{counts.commit}c</span><span className="text-pr">{counts.pr}pr</span><span className="text-issue">{counts.issue}i</span><span className="text-sky-300">{counts.code}code</span></span>} />
        <Stat label="citations" value={result.retries ? `${result.retries} retry` : 'verified'} accent={!result.retries}
          icon={<ShieldCheck size={14} className={result.retries ? 'text-issue' : 'text-arc'} />} />
      </motion.div>

      <div className="grid gap-6 lg:grid-cols-[1.15fr_1fr]">
        {/* claims */}
        <motion.section {...rise(2)} className="space-y-3">
          <SectionTitle title="Why it exists (from history)" sub={`${story.claims.length} cited claims`} />
          {story.claims.length === 0 && <Empty text={weak ? 'The commit history has no reason to cite.' : 'No claims could be backed by evidence.'} />}
          {story.claims.map((c, i) => (
            <motion.div key={i} {...rise(3 + i)}
              className="group rounded-xl border border-white/[0.07] bg-ink-850/70 p-4 transition hover:border-white/15 hover:bg-ink-800/70">
              <div className="flex gap-3">
                <span className="mt-0.5 font-mono text-xs text-ink-500">{String(i + 1).padStart(2, '0')}</span>
                <div className="min-w-0 flex-1">
                  <p className="leading-relaxed text-ink-100">{c.text}</p>
                  <div className="mt-3 flex flex-wrap gap-1.5">
                    {c.evidence_ids.map(id => <Chip key={id} id={id} onOpen={onOpen} onHover={setHover} />)}
                  </div>
                </div>
              </div>
            </motion.div>
          ))}

          {(story.unresolved.length > 0 || result.notes.length > 0) && <div className="h-2" />}
          {story.unresolved.length > 0 && (
            <div className="rounded-xl border border-issue/20 bg-issue/[0.04] p-4">
              <div className="mb-2 flex items-center gap-2 text-sm font-medium text-issue"><AlertTriangle size={15} /> Still unresolved</div>
              <ul className="space-y-1.5 text-sm text-ink-200">
                {story.unresolved.map((u, i) => <li key={i} className="flex gap-2"><span className="text-issue/60">›</span>{u}</li>)}
              </ul>
            </div>
          )}
          {result.notes.length > 0 && (
            <details className="group rounded-xl border border-white/[0.07] bg-ink-850/50 p-4">
              <summary className="flex cursor-pointer list-none items-center gap-2 text-sm text-ink-300 hover:text-white">
                <NotebookPen size={14} className="text-pr" /> Investigator notes
                <span className="ml-auto font-mono text-[10px] text-ink-500 group-open:hidden">show</span>
              </summary>
              <ul className="mt-3 space-y-2 text-sm leading-relaxed text-ink-300">
                {result.notes.map((n, i) => <li key={i}>{n}</li>)}
              </ul>
            </details>
          )}
        </motion.section>

        {/* timeline */}
        <motion.section {...rise(3)}>
          <SectionTitle title="History of these lines" sub={`${story.timeline.length} commits · oldest first`} />
          <Timeline result={result} cited={cited} hover={hover} onOpen={onOpen} />
        </motion.section>
      </div>

      {!weak && story.code && <CodeSection code={story.code} onOpen={onOpen} />}
    </div>
  )
}

// C7: the plain warning that the commits can't explain these lines.
function WeakHistory({ reason }: { reason: string }) {
  return (
    <div className="mt-5 flex gap-3 rounded-xl border border-issue/25 bg-issue/[0.05] p-4 text-sm leading-relaxed">
      <AlertTriangle size={16} className="mt-0.5 shrink-0 text-issue" />
      <div>
        <div className="font-medium text-issue">The commit history is too weak to explain these lines</div>
        <p className="mt-1 text-ink-200">{reason} So gitarc read the code itself and where it is used. The section below is
          its reading of the code, cited to file:line, not the author's stated reason.</p>
      </div>
    </div>
  )
}

const IMPORTANCE: Record<string, string> = {
  low: 'border-ink-400/40 text-ink-200', medium: 'border-sky-300/40 text-sky-300',
  high: 'border-issue/50 text-issue', critical: 'border-bad/60 bg-bad/10 text-bad',
}

// C7: "What it does (from code)": what it does, what breaks without it, how important it is.
function CodeSection({ code, onOpen }: { code: CodeAnalysis; onOpen: (id: string) => void }) {
  const parts: [string, Claim[]][] = [
    ['What it does', code.what_it_does], ['What breaks without it', code.if_removed],
    ['Why it matters', code.importance_reasons]]
  return (
    <motion.section {...rise(2)} className="rounded-2xl border border-sky-300/15 bg-sky-300/[0.03] p-5 sm:p-6">
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Search size={16} className="text-sky-300" />
        <h2 className="text-sm font-semibold uppercase tracking-[0.14em] text-ink-200">What it does (from code)</h2>
        {code.importance && code.importance !== 'unknown' && (
          <span className={`rounded-full border px-2.5 py-0.5 font-mono text-[11px] uppercase ${IMPORTANCE[code.importance]}`}>
            importance: {code.importance}
          </span>
        )}
      </div>
      <div className="grid gap-4 md:grid-cols-3">
        {parts.map(([title, claims]) => (
          <div key={title}>
            <h3 className="mb-2 font-mono text-[11px] uppercase tracking-widest text-ink-400">{title}</h3>
            {claims.length === 0 && <p className="text-sm text-ink-400">Nothing could be backed by the code.</p>}
            <ul className="space-y-3">
              {claims.map((c, i) => (
                <li key={i} className="rounded-xl border border-white/[0.07] bg-ink-850/70 p-3.5">
                  <p className="text-[14px] leading-relaxed text-ink-100">{c.text}</p>
                  <div className="mt-2 flex flex-wrap gap-1.5">{c.evidence_ids.map(id => <Chip key={id} id={id} onOpen={onOpen} />)}</div>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </motion.section>
  )
}

function Timeline({ result, cited, hover, onOpen }: { result: WhyResult; cited: Set<string>; hover: string | null; onOpen: (id: string) => void }) {
  const tl = result.story.timeline
  if (!tl.length) return <Empty text="No commits touched these lines." />
  return (
    <ol className="relative mt-1">
      <span className="absolute left-[7px] top-2 bottom-2 w-px bg-gradient-to-b from-arc/10 via-arc/50 to-pr/60" />
      {tl.map((t, i) => {
        const isCited = t.evidence_ids.some(id => cited.has(id))
        const lit = hover !== null && t.evidence_ids.includes(hover)
        const [what, why] = splitReason(t.event)
        const latest = i === tl.length - 1
        return (
          <motion.li key={t.sha} initial={{ opacity: 0, x: 12 }} animate={{ opacity: 1, x: 0 }}
            transition={{ delay: 0.25 + i * 0.06, duration: 0.45 }} className="relative pb-4 pl-7 last:pb-0">
            <span className={`absolute left-0 top-[18px] grid h-[15px] w-[15px] place-items-center rounded-full border transition-all ${
              lit ? 'scale-125 border-arc bg-arc shadow-[0_0_14px_#34f5a5]'
              : isCited ? 'border-arc bg-ink-900 shadow-[0_0_10px_rgba(52,245,165,.5)]'
              : 'border-ink-500 bg-ink-900'}`}>
              {isCited && !lit && <span className="h-[5px] w-[5px] rounded-full bg-arc" />}
            </span>
            <div className={`rounded-xl border p-3.5 transition-all ${
              lit ? 'border-arc/50 bg-arc/[0.06]' : isCited ? 'border-white/10 bg-ink-850/80' : 'border-white/[0.05] bg-ink-850/40'}`}>
              <div className="mb-1.5 flex flex-wrap items-center gap-2 font-mono text-[11px]">
                <span className="text-ink-300">{fmtDate(t.date)}</span>
                {t.evidence_ids.map(id => <Chip key={id} id={id} onOpen={onOpen} />)}
                {latest && <span className="rounded bg-pr/15 px-1.5 py-px text-pr">latest</span>}
                {isCited && <span className="ml-auto text-arc/80">cited</span>}
              </div>
              <p className={`text-[13.5px] leading-relaxed ${isCited ? 'text-ink-100' : 'text-ink-300'}`}>{what}</p>
              {why && <p className="mt-1.5 border-l-2 border-white/10 pl-2.5 font-mono text-[11.5px] leading-relaxed text-ink-400">{why}</p>}
            </div>
          </motion.li>
        )
      })}
    </ol>
  )
}

function splitReason(event: string): [string, string | null] {
  const i = event.indexOf('Stated reason:')
  return i < 0 ? [event, null] : [event.slice(0, i).trim(), event.slice(i + 'Stated reason:'.length).trim()]
}

function fmtDate(iso: string) {
  const d = new Date(iso)
  return isNaN(+d) ? iso.slice(0, 10) : d.toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' })
}

function Stat({ label, value, sub, accent, icon }: { label: string; value: React.ReactNode; sub?: React.ReactNode; accent?: boolean; icon?: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-white/[0.07] bg-ink-850/60 px-4 py-3">
      <div className="font-mono text-[10px] uppercase tracking-widest text-ink-500">{label}</div>
      <div className={`mt-1 flex items-center gap-1.5 font-mono text-xl tabular-nums ${accent ? 'text-arc' : 'text-ink-100'}`}>{icon}{value}</div>
      {sub && <div className="mt-0.5 font-mono text-[10.5px]">{sub}</div>}
    </div>
  )
}

function SectionTitle({ title, sub }: { title: string; sub: string }) {
  return (
    <div className="mb-3 flex items-baseline justify-between">
      <h2 className="text-sm font-semibold uppercase tracking-[0.14em] text-ink-200">{title}</h2>
      <span className="font-mono text-[11px] text-ink-500">{sub}</span>
    </div>
  )
}

function Empty({ text }: { text: string }) {
  return <div className="rounded-xl border border-dashed border-white/10 p-6 text-center text-sm text-ink-400">{text}</div>
}

function CopyButton({ text }: { text: string }) {
  const [done, setDone] = useState(false)
  return (
    <button onClick={() => { navigator.clipboard.writeText(text); setDone(true); setTimeout(() => setDone(false), 1400) }}
      className="ml-auto flex items-center gap-1.5 rounded-full border border-white/10 px-2.5 py-1 text-ink-300 transition hover:border-white/30 hover:text-white">
      {done ? <><Check size={12} className="text-arc" /> copied</> : <><Copy size={12} /> copy as markdown</>}
    </button>
  )
}

function toMarkdown(r: WhyResult, target: string) {
  const s = r.story
  return [
    `## Why \`${target}\` exists`, '', s.summary, '',
    ...(s.history_quality && s.history_quality.level !== 'strong' ? [`> ${s.history_quality.reason}`, ''] : []),
    '### Why it exists (from history)', ...s.claims.map(c => `- ${c.text} (${c.evidence_ids.join(', ')})`), '',
    ...(s.code ? [`### What it does (from code)${s.code.importance && s.code.importance !== 'unknown' ? ` · importance: ${s.code.importance}` : ''}`,
      ...[...s.code.what_it_does, ...s.code.if_removed, ...s.code.importance_reasons]
        .map(c => `- ${c.text} (${c.evidence_ids.join(', ')})`), ''] : []),
    '### Timeline', ...s.timeline.map(t => `- ${t.date.slice(0, 10)} \`${t.sha.slice(0, 10)}\` ${t.event}`),
    ...(s.unresolved.length ? ['', '### Unresolved', ...s.unresolved.map(u => `- ${u}`)] : []),
  ].join('\n')
}
