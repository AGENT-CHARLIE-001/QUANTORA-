import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { createClient } from '../../../src/api/client'
import { Dashboard } from '../../../src/dashboard/Dashboard'
import { PaperTrading } from '../../../src/paper/PaperTrading'
import { SimulationBanner } from '../../../src/shell/SimulationBanner'
import '../../../src/shell/shell.css'
import { createServer } from './data'

// Synthetic data only. Never part of the production build. Examples: ?case=empty, ?area=paper&case=refused
const query = new URLSearchParams(window.location.search)
const paper = query.get('area') === 'paper'
const server = createServer(query.get('case') ?? 'normal', paper)
const requests: string[] = []
const client = createClient({
  baseUrl: 'http://127.0.0.1:8001',
  credential: () => ({ bearer: 'synthetic-harness-token' }),
  fetch: (input, init) => {
    requests.push(`${init?.method} ${String(input)} ${new Headers(init?.headers).get('Idempotency-Key') ?? ''}`)
    return server(input, init)
  },
})
const root = createRoot(document.getElementById('root')!)
// Stands in for leaving a section of the application and coming back with the same client.
const leave = () => root.render(null)
Object.assign(window, { harness: { requests, unmount: () => root.unmount(), leave, enter } })

// The same frame as the application shell, so widths match.
function enter() {
  root.render(
    <StrictMode>
      <SimulationBanner />
      <div className="md:grid md:flex-1 md:grid-cols-[14rem_minmax(0,1fr)]">
        <div className="border-b border-rule bg-white md:border-r md:border-b-0" />
        <main id="main" className="px-4 py-8 md:px-10 md:py-10">
          <div className="max-w-5xl">
            <h1 className="text-3xl font-semibold">{paper ? 'Paper trading' : 'Dashboard'}</h1>
            <p className="mt-2 mb-8 max-w-[65ch] text-muted">Harness with synthetic data.</p>
            {paper ? <PaperTrading client={client} /> : <Dashboard client={client} investigationId="inv_001" />}
          </div>
        </main>
      </div>
    </StrictMode>,
  )
}
enter()
