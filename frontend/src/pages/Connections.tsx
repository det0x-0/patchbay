import { useState } from 'react'
import { api, useLoad, type Call, type Connector } from '../api'
import { Out, Problem, Receipt, Spinner, Title } from '../ui'

export default function Connections() {
  const { data, error } = useLoad<Connector[]>('/connectors')
  const [results, setResults] = useState<Record<string, Call>>({})
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')

  async function testAll() {
    if (!data) return
    setBusy(true)
    setProblem('')
    setResults({})
    await Promise.all(
      data.map(async (c) => {
        try {
          const result = await api.post<Call>(`/connectors/${c.key}/test`)
          setResults((old) => ({ ...old, [c.key]: result }))
        } catch (e) {
          setProblem((e as Error).message)
        }
      }),
    )
    setBusy(false)
  }

  const done = Object.values(results)
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <Title sub="The APIs from the list that Patchbay can call. None of them needs a key.">Connections</Title>
        <button className="btn btn-main" onClick={() => void testAll()} disabled={busy || !data}>
          {busy && <Spinner />} Test all connections
        </button>
      </div>
      {(error || problem) && <Problem>{error || problem}</Problem>}
      {done.length > 0 && !busy && (
        <p role="status" className="font-medium">
          {done.filter((r) => r.ok).length} of {done.length} APIs answered.
        </p>
      )}
      <div className="grid gap-5 lg:grid-cols-2">
        {data?.map((c) => (
          <section key={c.key} className="panel flex flex-col overflow-hidden">
            <div className="flex-1 px-4 py-4 sm:px-5">
              <h2 className="text-[17px]">{c.title}</h2>
              <p className="mt-0.5">{c.purpose}</p>
              <p className="mt-2 text-[14px] text-soft">
                Data from <Out href={c.site}>{c.name}</Out>. {c.limits}.
              </p>
            </div>
            {results[c.key] && (
              <div className="border-t border-line">
                <Receipt call={{ ...results[c.key], why: 'The API answered' }} />
              </div>
            )}
          </section>
        ))}
      </div>
    </div>
  )
}
