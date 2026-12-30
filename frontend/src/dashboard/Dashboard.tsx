import { useMemo, useRef, useState } from 'react'
import type { Client } from '../api/client'
import type { Schemas } from '../api/operations'
import { AccountFigures, Holdings } from './Account'
import { EvidenceDrawer } from './EvidenceDrawer'
import { Market } from './Market'
import type { View } from './Market'
import { AccountStatus } from './parts'
import { lastThirtyDays, rangeOfTrade } from './range'
import { Trades } from './Trades'
import { useRequest } from './useRequest'
import type { Load } from './useRequest'

export type DashboardProps = {
  /** Keep one client for the whole sign-in. A new client reads everything again. */
  client: Client
  /** The plan and the evidence of a trade come only from an investigation. No operation lists them. */
  investigationId?: string
  /** An investigation that is already loaded. It wins over investigationId. */
  investigation?: Schemas['Investigation']
}

/** The page heading belongs to the shell, so headings here start at level 2. */
export function Dashboard({ client, investigationId, investigation }: DashboardProps) {
  const [version, setVersion] = useState(0)
  const [view, setView] = useState<View | null>(null)
  const [drawer, setDrawer] = useState<{ source: string | null } | null>(null)
  const chartHeading = useRef<HTMLHeadingElement>(null)

  const account = useRequest(
    useMemo(() => (signal: AbortSignal) => client.request('getPortfolio', { signal }), [client, version]),
  )
  const fetched = useRequest(
    useMemo(
      () =>
        investigationId && !investigation
          ? (signal: AbortSignal) => client.request('getInvestigation', { signal, path: { id: investigationId } })
          : null,
      [client, version, investigationId, investigation],
    ),
  )
  const loaded: Load<Schemas['Investigation']> = investigation ? { state: 'ready', data: investigation } : fetched
  const accountClock = account.state === 'ready' ? account.data.replay_at : undefined

  const choose = (own: boolean) => (instrument: View['instrument'], replayAt: string) =>
    setView((before) => ({ instrument, own, trade: null, range: before?.range ?? lastThirtyDays(replayAt) }))

  return (
    <div className="@container space-y-8">
      <AccountStatus
        account={account}
        onRefresh={() => {
          setVersion(version + 1)
          // An open trade can have changed, so it must be chosen again from the new list.
          if (view?.trade && view.trade.state !== 'closed') setView({ ...view, trade: null })
        }}
      />
      <AccountFigures account={account} />
      <Market
        client={client}
        version={version}
        view={view}
        accountClock={accountClock}
        investigation={loaded}
        heading={chartHeading}
        onChoose={choose(false)}
        onRange={(range) => setView((before) => before && { ...before, range })}
        onEvidence={(source) => setDrawer({ source })}
      />
      <Holdings
        account={account}
        onChoose={(instrument, replayAt) => {
          choose(true)(instrument, replayAt)
          chartHeading.current?.focus()
        }}
      />
      <Trades
        client={client}
        version={version}
        selected={view?.trade?.trade_id ?? null}
        onSelect={(trade) => {
          setView({ instrument: trade, own: true, trade, range: rangeOfTrade(trade, accountClock) })
          chartHeading.current?.focus()
        }}
      />
      {drawer && view?.trade && (
        <EvidenceDrawer
          tradeId={view.trade.trade_id}
          investigation={loaded}
          focusSource={drawer.source}
          onClose={() => setDrawer(null)}
        />
      )}
    </div>
  )
}
