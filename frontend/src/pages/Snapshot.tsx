import { RefreshCw } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { amount, day, useLoad, type Call, type Country, type Snapshot as Data } from '../api'
import { Out, Problem, Receipt, Spinner, Title } from '../ui'

type Economy = { unit: string; countries: { values: { year: number; value: number }[] }[] }
type Rates = { base: string; rates: { quote: string; latest: { rate: number; date: string }; change_percent?: number; history?: { date: string; rate: number }[] }[] }
type Weather = { place: string; now: { temperature: number; sky: string; humidity: number; wind: number }; days: { date: string; high: number; low: number; sky: string }[] }
type Holidays = { next_holidays: { date: string; weekday: string; name: string; whole_country: boolean }[] }
type Articles = { articles: { title: string; text: string; link: string }[] }

const FIGURES: [string, string][] = [
  ['gdp', 'GDP'],
  ['gdp_growth', 'GDP growth'],
  ['gdp_per_person', 'GDP per person'],
  ['population', 'Population'],
  ['inflation', 'Inflation'],
  ['internet_users', 'Internet users'],
]

function Figure({ label, part }: { label: string; part?: Call }) {
  const data = part?.ok ? (part.data as Economy) : null
  const last = data?.countries[0].values.at(-1)
  const percent = data?.unit.startsWith('%')
  return (
    <div className="bg-panel px-4 py-3.5">
      <p className="text-[13px] text-soft">{label}</p>
      <p className="text-[21px] leading-tight font-semibold">
        {last ? `${data?.unit === 'US$' ? '$' : ''}${percent ? last.value.toFixed(1) : amount(last.value)}${percent ? '%' : ''}` : 'No data'}
      </p>
      <p className="text-[13px] text-soft">{last ? last.year : part?.error}</p>
    </div>
  )
}

function Trend({ title, sub, points, format }: { title: string; sub: ReactNode; points: { x: string; y: number }[]; format: (n: number) => string }) {
  return (
    <section className="panel px-4 pt-4 pb-2 sm:px-5">
      <h2 className="text-[17px]">{title}</h2>
      <p className="text-[13px] text-soft">{sub}</p>
      <div className="mt-3 h-52" role="img" aria-label={`${title}. From ${format(points[0].y)} to ${format(points.at(-1)!.y)}.`}>
        <ResponsiveContainer>
          <LineChart data={points} margin={{ top: 6, right: 12, bottom: 0, left: 0 }}>
            <CartesianGrid vertical={false} stroke="#e1e6e9" />
            <XAxis dataKey="x" tickLine={false} axisLine={{ stroke: '#ccd3d8' }} tick={{ fill: '#4a565f', fontSize: 12 }} minTickGap={36} />
            <YAxis width={74} tickLine={false} axisLine={false} tick={{ fill: '#4a565f', fontSize: 12 }} tickFormatter={format} domain={['auto', 'auto']} />
            <Tooltip formatter={(v) => [format(Number(v)), '']} separator="" contentStyle={{ borderRadius: 6, borderColor: '#ccd3d8', fontSize: 13 }} />
            <Line dataKey="y" stroke="#b93c00" strokeWidth={2} dot={false} activeDot={{ r: 5, stroke: '#fff', strokeWidth: 2 }} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </section>
  )
}

/** One block of the page. It says so when its API did not deliver, and the other blocks stay. */
function Block({ title, part, children }: { title: string; part: Call; children: () => ReactNode }) {
  return (
    <section className="panel px-4 py-4 sm:px-5">
      <h2 className="mb-2 text-[17px]">{title}</h2>
      {part.ok ? children() : <p className="text-soft">{part.error}</p>}
    </section>
  )
}

export default function Snapshot() {
  const countries = useLoad<Country[]>('/countries')
  const [code, setCode] = useState('AE')
  const [fresh, setFresh] = useState(0)
  const { data, error, loading } = useLoad<Data>(`/snapshot/${code}${fresh ? `?fresh=true&turn=${fresh}` : ''}`)
  const parts = data?.parts
  const values = parts?.gdp.ok ? (parts.gdp.data as Economy).countries[0].values : []
  const rates = parts?.exchange.ok ? (parts.exchange.data as Rates) : null
  const pair = rates?.rates[0]

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <Title sub="One page about a country, built live from five public APIs. No AI is used here.">Market snapshot</Title>
        <div className="flex gap-2">
          <select
            aria-label="Country"
            value={code}
            onChange={(e) => {
              setFresh(0)
              setCode(e.target.value)
            }}
            className="field w-56"
          >
            {countries.data?.map((c) => (
              <option key={c.code} value={c.code}>
                {c.name}
              </option>
            ))}
          </select>
          <button className="btn" disabled={loading} onClick={() => setFresh((n) => n + 1)}>
            {loading ? <Spinner /> : <RefreshCw size={15} aria-hidden />} Refresh
          </button>
        </div>
      </div>
      {error && <Problem>{error}</Problem>}
      {!data && !error && (
        <p role="status" className="flex items-center gap-2">
          <Spinner /> Calling the APIs
        </p>
      )}
      {data && parts && (
        <div className={`space-y-5 ${loading ? 'opacity-50' : ''}`}>
          <div className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-line bg-line sm:grid-cols-3 lg:grid-cols-6">
            {FIGURES.map(([key, label]) => (
              <Figure key={key} label={label} part={parts[key]} />
            ))}
          </div>
          <div className="grid gap-5 lg:grid-cols-2">
            {values.length > 1 && (
              <Trend title={`GDP of ${data.country.name}`} sub="US dollars per year, World Bank" points={values.map((v) => ({ x: String(v.year), y: v.value }))} format={amount} />
            )}
            {pair?.history && pair.history.length > 1 ? (
              <Trend
                title={`1 ${rates!.base} in ${pair.quote}`}
                sub={`Last 90 days, ${pair.change_percent! > 0 ? '+' : ''}${pair.change_percent}%, Frankfurter`}
                points={pair.history.map((h) => ({ x: day(h.date).slice(0, -5), y: h.rate }))}
                format={(n) => n.toFixed(n < 10 ? 4 : 2)}
              />
            ) : (
              <Block title="Exchange rate" part={parts.exchange}>
                {() => <p>No history for this pair.</p>}
              </Block>
            )}
          </div>
          <div className="grid gap-5 lg:grid-cols-[1.4fr_1fr_1fr]">
            <Block title="Background" part={parts.background}>
              {() => {
                const article = (parts.background.data as Articles).articles[0]
                return (
                  <>
                    <p className="line-clamp-[9]">{article.text}</p>
                    <p className="mt-2 text-[14px]">
                      <Out href={article.link}>Read “{article.title}” on Wikipedia</Out>
                    </p>
                  </>
                )
              }}
            </Block>
            <Block title="Next public holidays" part={parts.holidays}>
              {() => (
                <ul className="space-y-2">
                  {(parts.holidays.data as Holidays).next_holidays.map((h) => (
                    <li key={h.date + h.name}>
                      <span className="font-medium">{h.name}</span>
                      <br />
                      <span className="text-[13px] text-soft">
                        {h.weekday}, {day(h.date)}
                        {!h.whole_country && ', some regions'}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </Block>
            <Block title={`Weather in ${data.country.capital}`} part={parts.weather}>
              {() => {
                const w = parts.weather.data as Weather
                return (
                  <>
                    <p>
                      <span className="text-[26px] font-semibold">{w.now.temperature} °C</span>, {w.now.sky}
                    </p>
                    <ul className="mt-2 space-y-1 text-[14px]">
                      {w.days.map((d) => (
                        <li key={d.date} className="flex justify-between gap-3">
                          <span className="text-soft">{day(d.date).slice(0, -5)}</span>
                          <span>{d.sky}</span>
                          <span className="tabular-nums">
                            {Math.round(d.low)} to {Math.round(d.high)} °C
                          </span>
                        </li>
                      ))}
                    </ul>
                  </>
                )
              }}
            </Block>
          </div>
          <section>
            <h2 className="mb-2 text-[17px]">API calls</h2>
            <div className="panel overflow-hidden">
              {Object.entries(parts).map(([key, part]) => (
                <Receipt key={key} call={{ ...part, why: key.replaceAll('_', ' ').replace('gdp', 'GDP') }} />
              ))}
            </div>
          </section>
        </div>
      )}
    </div>
  )
}
