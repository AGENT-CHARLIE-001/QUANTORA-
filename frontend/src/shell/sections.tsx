import type { ReactNode } from 'react'
import { StateMark, StatePanel } from './StatePanel'

export type Section = {
  id: string
  title: string
  intro: string
  content: ReactNode
}

const figures = ['Cash', 'Realised gross P&L', 'Unrealised gross P&L']

export const dashboard: Section = {
  id: 'dashboard',
  title: 'Dashboard',
  intro: 'Your simulated account, holdings and closed trades.',
  content: (
    <>
      <h2 className="text-xl font-semibold">Account</h2>
      <dl className="mt-3 grid divide-y divide-rule border border-rule bg-white lg:grid-cols-3 lg:divide-x lg:divide-y-0">
        {figures.map((name) => (
          <div
            key={name}
            className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-4 py-3 lg:block lg:py-4"
          >
            <dt>{name}</dt>
            <dd className="lg:mt-2">
              <StateMark kind="unavailable" />
            </dd>
          </div>
        ))}
      </dl>
      <p className="mt-3 max-w-[65ch] text-muted">
        No data source is connected, so these amounts are unknown. Unavailable does not mean zero.
      </p>

      <h2 className="mt-10 mb-3 text-xl font-semibold">Holdings</h2>
      <StatePanel kind="unavailable" title="Holdings cannot be shown">
        No data source is connected. You may still have open positions.
      </StatePanel>
    </>
  ),
}

export const sections: Section[] = [
  dashboard,
  {
    id: 'investigations',
    title: 'Investigations',
    intro: 'Compare what a trade did with what you planned, and see the evidence for each finding.',
    content: (
      <StatePanel kind="empty" title="No investigation is open">
        An investigation starts from one of your closed trades. Trades cannot be listed until a data
        source is connected.
      </StatePanel>
    ),
  },
  {
    id: 'paper-trading',
    title: 'Paper trading',
    intro: 'Practise trades with simulated cash and replayed prices.',
    content: (
      <StatePanel kind="unavailable" title="Paper trading is not available yet">
        Prices and account details are needed to check an order, and no data source is connected.
        Orders here are always simulated and never reach an exchange.
      </StatePanel>
    ),
  },
  {
    id: 'reports',
    title: 'Reports',
    intro: 'Saved findings from completed investigations, with their sources.',
    content: (
      <StatePanel kind="unavailable" title="Saved reports cannot be loaded">
        No data source is connected. Any reports you saved earlier are not shown here.
      </StatePanel>
    ),
  },
]

export const notFound: Section = {
  id: 'not-found',
  title: 'Page not found',
  intro: 'This address does not match any page in QUANTORA.',
  content: (
    <a href="#/dashboard" className="font-semibold text-accent underline underline-offset-4">
      Go to the dashboard
    </a>
  ),
}
