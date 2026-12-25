import { useEffect, useState } from 'react'
import { useLoad, type Status } from './api'
import Ask from './pages/Ask'
import Catalogue from './pages/Catalogue'
import Connections from './pages/Connections'
import Snapshot from './pages/Snapshot'

const PAGES = { ask: 'Ask', market: 'Market snapshot', catalogue: 'API catalogue', connections: 'Connections' }
type Page = keyof typeof PAGES
const read = (): Page => {
  const name = location.hash.slice(2)
  return name in PAGES ? (name as Page) : 'ask'
}

export default function App() {
  const [page, setPage] = useState<Page>(read)
  const status = useLoad<Status>('/status')
  useEffect(() => {
    const change = () => setPage(read())
    addEventListener('hashchange', change)
    return () => removeEventListener('hashchange', change)
  }, [])
  const ai = status.data?.ai
  return (
    <>
      <header className="bg-rack text-white">
        <div className="mx-auto flex max-w-[1240px] flex-wrap items-center gap-x-8 gap-y-1 px-5 pt-3">
          <a href="#/ask" className="flex items-center gap-2.5 pb-3 text-[18px] font-bold [font-stretch:118%]">
            <img src="/favicon.svg" alt="" className="size-7" />
            Patchbay
          </a>
          <nav className="order-last flex w-full gap-x-6 overflow-x-auto md:order-none md:w-auto" aria-label="Pages">
            {Object.entries(PAGES).map(([key, label]) => (
              <a
                key={key}
                href={`#/${key}`}
                aria-current={page === key ? 'page' : undefined}
                className={`border-b-3 pt-1 pb-3 whitespace-nowrap ${page === key ? 'border-cable font-semibold' : 'border-transparent text-racksoft hover:text-white'}`}
              >
                {label}
              </a>
            ))}
          </nav>
          <button onClick={status.reload} title={ai?.message ?? status.error} className="ml-auto flex items-center gap-2 pb-3 text-[13px] text-racksoft hover:text-white">
            <span className={`size-2 rounded-full ${ai?.ready ? 'bg-lit' : 'bg-badlit'}`} />
            {ai ? (ai.ready ? ai.model : 'AI not connected') : status.error ? 'Backend not running' : 'Connecting'}
          </button>
        </div>
      </header>
      <main className="mx-auto max-w-[1240px] px-5 py-7">
        {page === 'ask' && <Ask status={status.data} />}
        {page === 'market' && <Snapshot />}
        {page === 'catalogue' && <Catalogue status={status.data} reload={status.reload} />}
        {page === 'connections' && <Connections />}
      </main>
    </>
  )
}
