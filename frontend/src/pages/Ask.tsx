import { ArrowRight, Trash2 } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'
import { api, useLoad, type Call, type Connector, type Run, type RunItem, type Statement, type Status } from '../api'
import { Problem, Receipt, Spinner } from '../ui'

const EXAMPLES = [
  'How big is the economy of the UAE, and how many people live there?',
  'I fly to Berlin this week. What is the weather, and are there public holidays?',
  'What are people in tech talking about today, and which AI projects on GitHub have the most stars?',
]

/** The panel of all sources. A cable runs to each source that this question uses. */
function PatchPanel({ connectors, calls }: { connectors: Connector[]; calls: Call[] }) {
  const state = (key: string) => {
    const mine = calls.filter((c) => c.tool === key)
    if (!mine.length) return 'idle'
    if (mine.some((c) => c.state === 'running')) return 'running'
    return mine.some((c) => c.ok) ? 'done' : 'failed'
  }
  const color = { idle: '', running: 'var(--color-cable)', done: 'var(--color-lit)', failed: 'var(--color-badlit)' }
  const word = { idle: '', running: 'calling', done: 'answered', failed: 'failed' }
  const width = 100 / connectors.length
  return (
    <section aria-label="Connected APIs" className="rack rounded-b-lg bg-rack px-2 pb-4 text-white">
      <svg viewBox="0 0 100 60" preserveAspectRatio="none" className="hidden h-20 w-full md:block" aria-hidden>
        {connectors.map((c, i) => {
          const s = state(c.key)
          const x = width * (i + 0.5)
          return s === 'idle' ? null : (
            <path key={c.key} d={`M50 0 C50 42 ${x} 14 ${x} 60`} className={`cable ${s === 'running' ? 'cable-running' : ''}`} stroke={color[s]} />
          )
        })}
      </svg>
      <ul className="grid grid-cols-3 gap-y-4 pt-4 md:grid-cols-9 md:pt-0">
        {connectors.map((c) => {
          const s = state(c.key)
          return (
            <li key={c.key} className="flex flex-col items-center px-1 text-center" title={c.purpose}>
              <span className="grid size-8 place-items-center rounded-full border-[5px]" style={{ borderColor: color[s] || 'var(--color-rackline)' }}>
                <span className="size-2.5 rounded-full" style={{ background: color[s] || '#0c0f11' }} />
              </span>
              <span className="mt-1.5 text-[13px] leading-tight font-medium">{c.title}</span>
              <span className="text-[12px] text-racksoft">{word[s] || c.name}</span>
            </li>
          )
        })}
      </ul>
    </section>
  )
}

/** Marks the numbers of a sentence: found in the API answer, or not. */
function Checked({ statement }: { statement: Statement }) {
  const parts: { text: string; found?: boolean }[] = []
  let rest = statement.text
  const numbers = [...statement.numbers]
  while (rest) {
    const next = numbers.map((n) => ({ ...n, at: rest.indexOf(n.text) })).filter((n) => n.at >= 0).sort((a, b) => a.at - b.at || b.text.length - a.text.length)[0]
    if (!next) break
    parts.push({ text: rest.slice(0, next.at) }, { text: next.text, found: next.found })
    rest = rest.slice(next.at + next.text.length)
  }
  parts.push({ text: rest })
  return parts.map((p, i) =>
    p.found === undefined ? (
      p.text
    ) : (
      <mark
        key={i}
        title={p.found ? 'This number is in the API answer' : 'This number is not in the API answer. Check it yourself.'}
        className={p.found ? 'bg-transparent font-semibold text-inherit' : 'rounded-sm bg-[#ffe08a] px-1 font-semibold text-ink underline decoration-wavy underline-offset-3'}
      >
        {p.text}
      </mark>
    ),
  )
}

function Answer({ run }: { run: Run }) {
  const answer = run.answer!
  const numbers = answer.statements.flatMap((s) => s.numbers)
  const wrong = numbers.filter((n) => !n.found).length
  const notes = [answer.not_covered, answer.missing].filter(Boolean)
  return (
    <section aria-label="Answer" className="panel">
      <div className="space-y-4 px-5 py-5 sm:px-6">
        {answer.statements.map((s, i) => (
          <div key={i}>
            <p className={`max-w-[68ch] ${i === 0 ? 'text-[20px] leading-snug font-medium' : 'text-[16px]'}`}>
              <Checked statement={s} />
            </p>
            <p className="mt-1 text-[13px] text-soft">
              Source: {[...new Set(s.sources.map((n) => run.calls.find((c) => c.number === n)?.source))].join(', ')}
            </p>
          </div>
        ))}
        {notes.length > 0 && (
          <p className="max-w-[68ch] border-t border-line pt-3 text-soft">
            <strong className="font-semibold text-ink">Not answered: </strong>
            {notes.join(' ')}
          </p>
        )}
      </div>
      <p className={`rounded-b-lg border-t border-line px-5 py-2.5 text-[13px] sm:px-6 ${wrong ? 'bg-[#fff3cf]' : 'bg-sunk'}`}>
        {numbers.length === 0
          ? 'This answer contains no numbers to check.'
          : wrong
            ? `${wrong} of ${numbers.length} numbers could not be found in the API answers. They are marked in yellow.`
            : numbers.length === 1
              ? 'The number in this answer was found in the API answer.'
              : `All ${numbers.length} numbers were found in the API answers.`}
        {answer.removed > 0 && ` ${answer.removed} statement${answer.removed > 1 ? 's' : ''} without a source ${answer.removed > 1 ? 'were' : 'was'} removed.`}
      </p>
    </section>
  )
}

export default function Ask({ status }: { status: Status | null }) {
  const connectors = useLoad<Connector[]>('/connectors')
  const history = useLoad<RunItem[]>('/runs')
  const [question, setQuestion] = useState('')
  const [run, setRun] = useState<Run | null>(null)
  const [error, setError] = useState('')
  const [sending, setSending] = useState(false)
  const busy = sending || run?.state === 'running'

  const running = run?.state === 'running' ? run.id : null
  const reloadHistory = history.reload
  useEffect(() => {
    if (running === null) return
    let stopped = false
    const timer = setInterval(async () => {
      try {
        const next = await api.get<Run>(`/runs/${running}`)
        if (stopped) return
        setError('')
        setRun(next)
        if (next.state !== 'running') reloadHistory()
      } catch (e) {
        if (!stopped) setError((e as Error).message)
      }
    }, 500)
    return () => {
      stopped = true
      clearInterval(timer)
    }
  }, [running, reloadHistory])

  async function open(id: number) {
    try {
      const old = await api.get<Run>(`/runs/${id}`)
      setRun(old)
      setQuestion(old.question)
      setError('')
      scrollTo({ top: 0 })
    } catch (e) {
      setError((e as Error).message)
    }
  }

  async function send(text: string) {
    if (busy || text.trim().length < 3) return
    setQuestion(text)
    setSending(true)
    setRun(null)
    setError('')
    try {
      const { id } = await api.post<{ id: number }>('/runs', { question: text })
      setRun(await api.get<Run>(`/runs/${id}`))
      reloadHistory()
    } catch (e) {
      setError((e as Error).message)
    }
    setSending(false)
  }

  async function remove(id: number) {
    try {
      await api.remove(`/runs/${id}`)
      if (run?.id === id) setRun(null)
      reloadHistory()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault()
            void send(question)
          }}
          className="rounded-t-lg border border-b-0 border-line bg-panel px-5 pt-5 pb-5 sm:px-6"
        >
          <label htmlFor="question" className="text-[24px] font-[650] [font-stretch:115%]">
            Ask the public APIs
          </label>
          <div className="mt-3 flex flex-col gap-2 sm:flex-row">
            <input
              id="question"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              maxLength={500}
              autoComplete="off"
              placeholder="How did the euro move against the dollar this month?"
              className="field flex-1 !py-2.5 text-[16px]"
            />
            <button className="btn btn-main !px-5" disabled={busy || question.trim().length < 3}>
              {busy ? <Spinner /> : <ArrowRight size={17} aria-hidden />}
              Ask
            </button>
          </div>
        </form>
        {connectors.data && <PatchPanel connectors={connectors.data} calls={run?.calls ?? []} />}
      </div>

      {(error || connectors.error) && <Problem>{error || connectors.error}</Problem>}
      {status && !status.ai.ready && (
        <Problem>{status.ai.message} Until then, the market snapshot and the search in the API catalogue work without AI.</Problem>
      )}

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_290px]">
        <div className="min-w-0 space-y-6">
          {busy && (
            <p role="status" className="flex items-center gap-2.5 text-[17px] font-medium">
              <Spinner />
              {run?.stage ?? 'Choosing APIs'}
            </p>
          )}
          {run?.state === 'failed' && <Problem>{run.stage}</Problem>}
          {run?.answer && <Answer run={run} />}
          {!!run?.calls.length && (
            <section>
              <h2 className="mb-2 text-[17px]">API calls</h2>
              <div className="panel overflow-hidden">
                {run.calls.map((c, i) => (
                  <Receipt key={i} call={c} />
                ))}
              </div>
            </section>
          )}
          {!run && !busy && (
            <section>
              <h2 className="mb-2 text-[17px]">Try one of these</h2>
              <ul className="panel divide-y divide-line">
                {EXAMPLES.map((e) => (
                  <li key={e}>
                    <button onClick={() => void send(e)} className="flex w-full items-center justify-between gap-4 px-4 py-3 text-left hover:bg-sunk">
                      {e}
                      <ArrowRight size={16} className="shrink-0 text-accent" aria-hidden />
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
        <aside>
          <h2 className="mb-2 text-[17px]">Earlier questions</h2>
          {history.data?.length ? (
            <ul className="space-y-0.5">
              {history.data.map((h) => (
                <li key={h.id} className={`flex items-start rounded-md ${run?.id === h.id ? 'bg-panel' : 'hover:bg-panel/60'}`}>
                  <button onClick={() => void open(h.id)} disabled={busy} className="line-clamp-2 min-w-0 flex-1 px-2.5 py-1.5 text-left text-[14px]">
                    {h.question}
                  </button>
                  {h.state !== 'running' && (
                    <button onClick={() => void remove(h.id)} aria-label={`Delete: ${h.question}`} className="p-2 text-soft hover:text-bad">
                      <Trash2 size={14} />
                    </button>
                  )}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-soft">Your questions are kept here, on this computer.</p>
          )}
        </aside>
      </div>
    </div>
  )
}
