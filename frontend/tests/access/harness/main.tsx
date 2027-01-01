import { StrictMode, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Access } from '../../../src/access/Access'
import { createSession } from '../../../src/access/session'
import type { Client } from '../../../src/api/client'
import { Dashboard } from '../../../src/dashboard/Dashboard'
import { PaperTrading } from '../../../src/paper/PaperTrading'
import { RuleEditor } from '../../../src/rules/RuleEditor'
import { SimulationBanner } from '../../../src/shell/SimulationBanner'
import '../../../src/shell/shell.css'
import { createProtectedServer } from './server'

// Synthetic data only. Never part of the production build. Examples: ?area=rules&case=rules-conflict, ?case=login-wrong
const query = new URLSearchParams(window.location.search)
const areas = { dashboard: 'Dashboard', paper: 'Paper trading', rules: 'Rules' }
type Area = keyof typeof areas
const first = (query.get('area') ?? 'dashboard') as Area
const server = createProtectedServer(query.get('case') ?? 'normal', first !== 'dashboard')
const requests: { route: string; key: string | null; body: string }[] = []
const session = createSession({
  baseUrl: 'http://127.0.0.1:8001',
  fetch: (input, init) => {
    const { pathname } = new URL(String(input))
    // Without the password and the token, so that the record itself keeps the rule it helps to check.
    const body = pathname.endsWith('/token') ? '' : String(init?.body ?? '')
    requests.push({ route: `${init?.method} ${pathname}`, key: new Headers(init?.headers).get('Idempotency-Key'), body })
    return server.fetch(input, init)
  },
})
Object.assign(window, { harness: { requests, revoke: server.revoke } })

// The same frame as the application shell, so widths match.
function Frame({ client, signOut }: { client: Client; signOut: () => void }) {
  const [area, setArea] = useState<Area>(first)
  return (
    <>
      <SimulationBanner />
      <div className="md:grid md:flex-1 md:grid-cols-[14rem_minmax(0,1fr)]">
        <nav aria-label="Harness" className="flex flex-wrap border-b border-rule bg-white md:block md:border-r md:border-b-0 md:py-6">
          {(Object.keys(areas) as Area[]).map((id) => (
            <button key={id} type="button" aria-pressed={id === area} className="min-h-11 px-4 text-left aria-pressed:font-semibold aria-pressed:text-accent md:block md:w-full md:px-6" onClick={() => setArea(id)}>
              {areas[id]}
            </button>
          ))}
          <button type="button" className="min-h-11 px-4 text-left md:block md:w-full md:px-6" onClick={signOut}>Sign out</button>
        </nav>
        <main id="main" className="min-w-0 px-4 py-8 md:px-10 md:py-10">
          <div className="max-w-5xl">
            <h1 className="text-3xl font-semibold">{areas[area]}</h1>
            <p className="mt-2 mb-8 max-w-[65ch] text-muted">Test page with synthetic data.</p>
            {area === 'dashboard' && <Dashboard client={client} investigationId="inv_001" />}
            {area === 'paper' && <PaperTrading client={client} />}
            {area === 'rules' && <RuleEditor client={client} />}
          </div>
        </main>
      </div>
    </>
  )
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Access session={session}>{(client, signOut) => <Frame client={client} signOut={signOut} />}</Access>
  </StrictMode>,
)
