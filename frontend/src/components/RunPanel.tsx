// The live agent run: an animated pipeline on the left, the raw trace on the right.
import { useEffect, useRef, useState } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import { Check, X, ChevronDown, Wrench, GitCommitHorizontal, GitPullRequest, CircleDot, FileCode2 } from 'lucide-react'
import type { ProgressEvent } from '../lib/api'
import { kindOf } from '../lib/api'
import { stagesFor, deriveRun, fmtSecs, type RunView, type StageId, type StageState } from '../lib/run'

interface Props {
  events: ProgressEvent[]
  status: 'running' | 'done' | 'error'
  startedAt: number
  endedAt: number | null
  github: boolean
}

export function RunPanel({ events, status, startedAt, endedAt, github }: Props) {
  const view = deriveRun(events, status)
  const stages = stagesFor(github)
  // Folded once the answer is in, open otherwise; a click overrides it until the status changes.
  const [toggle, setToggle] = useState<{ status: string; open: boolean } | null>(null)
  const open = toggle?.status === status ? toggle.open : status !== 'done'
  const setOpen = (f: (o: boolean) => boolean) => setToggle({ status, open: f(open) })
  const elapsed = useElapsed(startedAt, endedAt)

  return (
    <motion.section layout initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }}
      className="overflow-hidden rounded-2xl border border-white/[0.07] bg-ink-850/70 backdrop-blur">
      <button onClick={() => setOpen(o => !o)} className="flex w-full items-center gap-4 px-5 py-3.5 text-left">
        <StatusOrb status={status} />
        <div className="min-w-0 flex-1">
          <div className="text-sm font-medium">
            {status === 'running' ? <span className="shimmer-text">Agent is digging through history…</span>
              : status === 'done' ? 'Investigation complete'
              : <span className="text-bad">Run failed</span>}
          </div>
          <div className="truncate font-mono text-[11px] text-ink-400">
            {events.at(-1)?.message ?? 'starting…'}
          </div>
        </div>
        <MiniPipeline view={view} stages={stages} />
        <span className="w-16 text-right font-mono text-sm tabular-nums text-ink-200">{fmtSecs(elapsed)}</span>
        <ChevronDown size={16} className={`text-ink-400 transition-transform ${open ? 'rotate-180' : ''}`} />
      </button>

      <AnimatePresence initial={false}>
        {open && (
          <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: 'auto', opacity: 1 }} exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.35, ease: [0.22, 1, 0.36, 1] }}>
            <div className="grid gap-px border-t border-white/5 bg-white/5 lg:grid-cols-[1.05fr_1fr]">
              <Pipeline view={view} stages={stages} />
              <Trace events={events} />
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </motion.section>
  )
}

type Stages = ReturnType<typeof stagesFor>

function useElapsed(start: number, end: number | null) {
  const [now, setNow] = useState(() => performance.now())
  useEffect(() => {
    if (end !== null) return
    let raf = 0
    const tick = () => { setNow(performance.now()); raf = requestAnimationFrame(tick) }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [end])
  return (end ?? now) - start
}

function StatusOrb({ status }: { status: Props['status'] }) {
  if (status === 'done') return <span className="grid h-8 w-8 place-items-center rounded-full bg-arc/15 text-arc ring-1 ring-arc/40"><Check size={16} /></span>
  if (status === 'error') return <span className="grid h-8 w-8 place-items-center rounded-full bg-bad/15 text-bad ring-1 ring-bad/40"><X size={16} /></span>
  return (
    <span className="relative grid h-8 w-8 place-items-center">
      <span className="absolute inset-0 animate-spin-slow rounded-full bg-[conic-gradient(from_0deg,transparent,#34f5a5,#a78bfa,transparent_70%)]" />
      <span className="absolute inset-[2px] rounded-full bg-ink-850" />
      <span className="relative h-2 w-2 rounded-full bg-arc shadow-[0_0_10px_#34f5a5]" />
    </span>
  )
}

function MiniPipeline({ view, stages }: { view: RunView; stages: Stages }) {
  return (
    <div className="hidden items-center gap-1 md:flex">
      {stages.map(s => {
        const st = view.states[s.id]
        return <span key={s.id} title={s.label}
          className={`h-1.5 w-6 rounded-full transition-all duration-500 ${
            st === 'done' ? 'bg-arc shadow-[0_0_8px_rgba(52,245,165,.6)]'
            : st === 'active' ? 'animate-pulse bg-arc/60'
            : st === 'failed' ? 'bg-bad' : 'bg-white/10'}`} />
      })}
    </div>
  )
}

function Pipeline({ view, stages }: { view: RunView; stages: Stages }) {
  return (
    <ol className="bg-ink-850 px-5 py-5">
      {stages.map((s, i) => {
        const st = view.states[s.id]
        const last = i === stages.length - 1
        return (
          <li key={s.id} className="relative flex gap-4 pb-5 last:pb-0">
            {!last && (
              <span className="absolute left-[13px] top-8 bottom-0 w-px bg-white/[0.07]">
                <motion.span className="block w-px bg-gradient-to-b from-arc to-arc/30"
                  initial={false} animate={{ height: st === 'done' ? '100%' : '0%' }} transition={{ duration: 0.5 }} />
              </span>
            )}
            <Node state={st} index={i + 1} />
            <div className="min-w-0 flex-1 pt-0.5">
              <div className="flex items-baseline justify-between gap-3">
                <span className={`text-sm font-medium transition-colors ${
                  st === 'pending' ? 'text-ink-400' : st === 'failed' ? 'text-bad' : 'text-ink-100'}`}>{s.label}</span>
                <StageMeta id={s.id} view={view} />
              </div>
              <div className="font-mono text-[11px] text-ink-500">{s.hint}</div>
              <StageDetail id={s.id} view={view} state={st} />
            </div>
          </li>
        )
      })}
    </ol>
  )
}

function Node({ state, index }: { state: StageState; index: number }) {
  return (
    <span className="relative z-10 grid h-7 w-7 shrink-0 place-items-center">
      {state === 'active' && (
        <>
          <span className="absolute inset-0 animate-ping rounded-full bg-arc/20" />
          <span className="absolute inset-0 animate-spin-slow rounded-full bg-[conic-gradient(from_0deg,transparent,#34f5a5_60%,transparent)]" />
          <span className="absolute inset-[2px] rounded-full bg-ink-850" />
        </>
      )}
      <AnimatePresence mode="wait" initial={false}>
        {state === 'done' ? (
          <motion.span key="d" initial={{ scale: 0.3, opacity: 0 }} animate={{ scale: 1, opacity: 1 }}
            className="grid h-7 w-7 place-items-center rounded-full bg-arc text-ink-950 shadow-[0_0_16px_rgba(52,245,165,.55)]">
            <Check size={14} strokeWidth={3} />
          </motion.span>
        ) : state === 'failed' ? (
          <motion.span key="f" initial={{ scale: 0.3 }} animate={{ scale: 1 }}
            className="grid h-7 w-7 place-items-center rounded-full bg-bad text-ink-950"><X size={14} strokeWidth={3} /></motion.span>
        ) : (
          <motion.span key="p" className={`relative grid h-7 w-7 place-items-center rounded-full font-mono text-[11px] ${
            state === 'active' ? 'text-arc' : 'border border-white/10 text-ink-500'}`}>{index}</motion.span>
        )}
      </AnimatePresence>
    </span>
  )
}

function StageMeta({ id, view }: { id: StageId; view: RunView }) {
  const t = view.stageTimes[id]
  const label =
    id === 'clone' && view.cloneNote ? view.cloneNote
    : id === 'history' && view.commits !== null ? `${view.commits} commits`
    : id === 'summarize' && view.commits ? `${view.summarized}/${view.commits}`
    : id === 'timeline' && view.timelineSize !== null ? `${view.timelineSize} events`
    : id === 'investigate' && view.tools.length ? `${view.tools.length} lookups`
    : id === 'verify' && view.rewrites ? `${view.rewrites} rewrite${view.rewrites > 1 ? 's' : ''}`
    : null
  return (
    <span className="flex shrink-0 items-center gap-2 font-mono text-[11px]">
      {label && <span className="text-arc">{label}</span>}
      {t !== undefined && <span className="text-ink-500 tabular-nums">{fmtSecs(t)}</span>}
    </span>
  )
}

function StageDetail({ id, view, state }: { id: StageId; view: RunView; state: StageState }) {
  if (id === 'summarize' && view.commits) {
    return (
      <div className="mt-2 flex gap-1">
        {Array.from({ length: view.commits }, (_, k) => (
          <motion.span key={k} className="h-1.5 flex-1 rounded-full"
            initial={false}
            animate={{ backgroundColor: k < view.summarized ? '#34f5a5' : 'rgba(255,255,255,0.08)',
              boxShadow: k < view.summarized ? '0 0 8px rgba(52,245,165,.5)' : '0 0 0 rgba(0,0,0,0)' }}
            transition={{ duration: 0.4 }} />
        ))}
      </div>
    )
  }
  if (id === 'investigate' && (view.tools.length || state === 'active')) {
    return (
      <ul className="mt-2 space-y-1.5 font-mono text-[11.5px]">
        <AnimatePresence initial={false}>
          {view.tools.map((t, k) => (
            <motion.li key={k} initial={{ opacity: 0, x: -8 }} animate={{ opacity: 1, x: 0 }}
              className="flex items-center gap-2 rounded-lg border border-white/5 bg-white/[0.02] px-2.5 py-1.5">
              <Wrench size={11} className="shrink-0 text-ink-400" />
              <span className="truncate text-ink-200">{t.call}</span>
              <span className="ml-auto flex shrink-0 items-center gap-1.5">
                {t.result === undefined ? <span className="h-3 w-3 animate-spin rounded-full border border-arc/30 border-t-arc" />
                  : t.ok ? <><KindIcon id={t.result} /><span className="text-ink-300">{t.result}</span></>
                  : <span className="text-bad">{t.result}</span>}
              </span>
            </motion.li>
          ))}
        </AnimatePresence>
        {state === 'active' && !view.tools.some(t => t.result === undefined) && (
          <li className="flex items-center gap-2 px-2.5 text-ink-400"><span className="h-1 w-1 animate-ping rounded-full bg-pr" /> agent is thinking…</li>
        )}
      </ul>
    )
  }
  return null
}

export function KindIcon({ id, size = 12 }: { id: string; size?: number }) {
  const k = kindOf(id)
  return k === 'pr' ? <GitPullRequest size={size} className="text-pr" />
    : k === 'issue' ? <CircleDot size={size} className="text-issue" />
    : k === 'code' ? <FileCode2 size={size} className="text-sky-300" />
    : <GitCommitHorizontal size={size} className="text-arc" />
}

const NODE_COLOR: Record<string, string> = {
  clone: 'text-pr', validate_target: 'text-ink-300', line_history: 'text-arc', summarize_commit: 'text-arc',
  build_timeline: 'text-arc', code_context: 'text-sky-300', investigator: 'text-pr', tools: 'text-issue',
  write_story: 'text-sky-300', verify_citations: 'text-sky-300',
}

function Trace({ events }: { events: ProgressEvent[] }) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => { ref.current?.scrollTo({ top: ref.current.scrollHeight, behavior: 'smooth' }) }, [events.length])
  return (
    <div className="flex min-h-[260px] flex-col bg-ink-950/80">
      <div className="flex items-center justify-between border-b border-white/5 px-4 py-2 font-mono text-[10.5px] uppercase tracking-widest text-ink-500">
        <span>live trace · /why/stream</span><span>{events.length} events</span>
      </div>
      <div ref={ref} className="max-h-[440px] flex-1 overflow-y-auto px-4 py-3 font-mono text-[12px] leading-relaxed">
        <AnimatePresence initial={false}>
          {events.map((e, i) => (
            <motion.div key={i} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25 }}
              className="flex gap-3 py-px">
              <span className="w-12 shrink-0 text-right tabular-nums text-ink-500">{fmtSecs(e.at)}</span>
              <span className={`w-[118px] shrink-0 truncate ${NODE_COLOR[e.node] ?? 'text-ink-300'}`}>{e.node}</span>
              <span className="min-w-0 break-words text-ink-200">{e.message}</span>
            </motion.div>
          ))}
        </AnimatePresence>
        <div className="flex gap-3 py-px">
          <span className="w-12" /><span className="h-4 w-2 animate-blink bg-arc/70" />
        </div>
      </div>
    </div>
  )
}
