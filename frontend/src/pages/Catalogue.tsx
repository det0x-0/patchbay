import { Check, Download, Plug, Search, TriangleAlert, Wand2 } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'
import { api, day, useLoad, type About, type Entry, type Found, type Status } from '../api'
import { Out, Problem, Spinner, Title } from '../ui'

const AUTH = { none: 'No key', key: 'Needs a key', oauth: 'Needs a login' }
const SIZE = 40

function Row({ entry, role }: { entry: Entry; role?: string }) {
  const [check, setCheck] = useState(entry.check)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function test() {
    setBusy(true)
    setError('')
    try {
      setCheck((await api.post<Entry>(`/catalogue/${entry.id}/check`)).check)
    } catch (e) {
      setError((e as Error).message)
    }
    setBusy(false)
  }
  return (
    <li className="grid gap-x-5 gap-y-1.5 px-4 py-3 md:grid-cols-[minmax(0,1fr)_150px_190px] md:items-center">
      <div className="min-w-0">
        <p className="flex flex-wrap items-center gap-x-3">
          <span className="font-semibold">
            <Out href={entry.url}>{entry.name}</Out>
          </span>
          {entry.connector && (
            <span className="inline-flex items-center gap-1 text-[13px] font-medium text-good">
              <Plug size={13} aria-hidden /> Connected in Patchbay
            </span>
          )}
        </p>
        {role && <p>{role}</p>}
        <p className={`break-words ${role ? 'text-[14px] text-soft' : ''}`}>{entry.about}</p>
      </div>
      <p className="text-[14px] text-soft">
        <span className={entry.auth === 'none' ? 'font-medium text-good' : ''}>{AUTH[entry.auth]}</span>
        <br />
        {entry.category}
      </p>
      <div className="flex items-center gap-2 text-[13px] md:justify-end md:text-right">
        {error && <span className="text-bad">{error}</span>}
        {check && !busy && !error && (
          <span className={check.state === 'up' ? 'text-good' : check.state === 'down' ? 'text-bad' : 'text-soft'} title={`${day(check.at)}${check.code ? `, status ${check.code}` : ''}`}>
            {check.state === 'up' ? <Check size={14} className="mr-1 inline" aria-hidden /> : check.state === 'down' ? <TriangleAlert size={14} className="mr-1 inline" aria-hidden /> : null}
            {check.message}
          </span>
        )}
        <button className="btn !px-2.5 !py-1" onClick={() => void test()} disabled={busy} aria-label={`Check the link of ${entry.name}`}>
          {busy ? <Spinner /> : 'Check link'}
        </button>
      </div>
    </li>
  )
}

function IdeaFinder({ ready }: { ready: boolean }) {
  const [idea, setIdea] = useState('')
  const [found, setFound] = useState<Found | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function find(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError('')
    setFound(null)
    try {
      setFound(await api.post<Found>('/catalogue/find', { idea }))
    } catch (e) {
      setError((e as Error).message)
    }
    setBusy(false)
  }
  return (
    <section className="panel px-5 py-5">
      <h2 className="text-[18px]">Find APIs for an app idea</h2>
      <form onSubmit={find} className="mt-3 flex flex-col gap-2 sm:flex-row">
        <input value={idea} onChange={(e) => setIdea(e.target.value)} maxLength={500} aria-label="App idea" placeholder="An app that warns small shops about price changes of coffee beans" className="field flex-1" />
        <button className="btn btn-main" disabled={!ready || busy || idea.trim().length < 5}>
          {busy ? <Spinner /> : <Wand2 size={16} aria-hidden />} Find APIs
        </button>
      </form>
      {!ready && <p className="mt-2 text-[14px] text-soft">This needs the AI connection. The search below works without it.</p>}
      {error && <div className="mt-3"><Problem>{error}</Problem></div>}
      {found && (
        <div className="mt-4">
          <p className="max-w-[72ch]">
            <strong className="font-semibold">First version: </strong>
            {found.first_version}
          </p>
          {found.gap && (
            <p className="mt-1 max-w-[72ch] text-soft">
              <strong className="font-semibold">Still missing: </strong>
              {found.gap}
            </p>
          )}
          <ul className="mt-3 divide-y divide-line rounded-md border border-line">
            {found.picks.map((p) => (
              <Row key={p.id} entry={p} role={p.role} />
            ))}
          </ul>
          <p className="mt-2 text-[13px] text-soft">The AI chose from {found.considered} entries of the list. Read the terms of an API before you use it.</p>
        </div>
      )}
    </section>
  )
}

export default function Catalogue({ status, reload }: { status: Status | null; reload: () => void }) {
  const [text, setText] = useState('')
  const [query, setQuery] = useState('')
  const [category, setCategory] = useState('')
  const [auth, setAuth] = useState('')
  const [offset, setOffset] = useState(0)
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState('')
  const [error, setError] = useState('')
  useEffect(() => {
    const timer = setTimeout(() => {
      setQuery(text)
      setOffset(0)
    }, 250)
    return () => clearTimeout(timer)
  }, [text])
  const list = useLoad<{ total: number; entries: Entry[] }>(`/catalogue?${new URLSearchParams({ q: query, category, auth, offset: String(offset), limit: String(SIZE) })}`)
  const about = status?.catalogue

  async function update() {
    setBusy(true)
    setError('')
    setNote('')
    try {
      const next = await api.post<About & { added: number; removed: number }>('/catalogue/update')
      setNote(`The list is up to date: ${next.added} added, ${next.removed} removed.`)
      setOffset(0)
      reload()
      list.reload()
    } catch (e) {
      setError((e as Error).message)
    }
    setBusy(false)
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <Title
          sub={
            about ? (
              <>
                {about.total.toLocaleString('en')} APIs in {about.categories.length} categories, {about.without_key.toLocaleString('en')} of them without a key. From the community list{' '}
                <Out href="https://github.com/public-apis/public-apis">public-apis</Out>, copy of {day(about.date)}.
              </>
            ) : (
              'The community list public-apis.'
            )
          }
        >
          API catalogue
        </Title>
        <button className="btn" onClick={() => void update()} disabled={busy}>
          {busy ? <Spinner /> : <Download size={15} aria-hidden />} Update the list
        </button>
      </div>
      {note && <p role="status" className="text-good">{note}</p>}
      {(error || list.error) && <Problem>{error || list.error}</Problem>}
      <IdeaFinder ready={!!status?.ai.ready} />
      <section>
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <label className="relative min-w-56 flex-1">
            <Search size={16} className="absolute top-3 left-3 text-soft" aria-hidden />
            <input value={text} onChange={(e) => setText(e.target.value)} aria-label="Search the list" placeholder="Search by name or topic" className="field w-full !pl-9" />
          </label>
          <select aria-label="Category" value={category} onChange={(e) => { setCategory(e.target.value); setOffset(0) }} className="field">
            <option value="">All categories</option>
            {about?.categories.map((c) => (
              <option key={c.name} value={c.name}>{`${c.name} (${c.count})`}</option>
            ))}
          </select>
          <select aria-label="Access" value={auth} onChange={(e) => { setAuth(e.target.value); setOffset(0) }} className="field">
            <option value="">Any access</option>
            {Object.entries(AUTH).map(([key, label]) => (
              <option key={key} value={key}>{label}</option>
            ))}
          </select>
        </div>
        {list.data && (
          <>
            {list.data.total === 0 ? (
              <p className="panel px-4 py-6 text-soft">Nothing in the list fits. Try fewer words or another category.</p>
            ) : (
              <ul className="panel divide-y divide-line">
                {list.data.entries.map((e) => (
                  <Row key={e.id} entry={e} />
                ))}
              </ul>
            )}
            {list.data.total > 0 && (
              <div className="mt-3 flex items-center justify-between gap-3 text-[14px] text-soft">
                <span>
                  {offset + 1} to {Math.min(offset + SIZE, list.data.total)} of {list.data.total.toLocaleString('en')}
                </span>
                <span className="flex gap-2">
                  <button className="btn" disabled={offset === 0} onClick={() => setOffset(offset - SIZE)}>Previous</button>
                  <button className="btn" disabled={offset + SIZE >= list.data.total} onClick={() => setOffset(offset + SIZE)}>Next</button>
                </span>
              </div>
            )}
          </>
        )}
      </section>
    </div>
  )
}
