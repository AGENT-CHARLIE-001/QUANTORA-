import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import type { Schemas } from '../api/operations'
import { StatePanel } from '../shell/StatePanel'
import { covers, isReport, unfinished } from './evidence'
import { count, inr, timeText } from './format'
import { button, Facts, FailureNotice, linkButton, Modal } from './parts'
import type { Load } from './useRequest'

const FINDINGS: Record<string, string> = {
  gross_pnl: 'Gross P&L',
  planned_risk: 'Planned risk',
  limit_excess: 'Above the risk limit',
  loss_beyond_plan: 'Loss beyond the plan',
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="border-t border-rule py-4">
      <h3 className="mb-2 text-lg font-semibold">{title}</h3>
      {children}
    </section>
  )
}

function details(value: Schemas['Source']['details']): [string, ReactNode][] {
  if (!value) return []
  if ('fill_id' in value) {
    return [
      ['Fill', `${value.side === 'buy' ? 'Buy' : 'Sell'} ${count(value.quantity)} at ${inr(value.price)}`],
      ['Executed', timeText(value.executed_at)],
      ['Fill ID', value.fill_id],
      ['Order ID', value.order_id],
    ]
  }
  if ('max_risk' in value) {
    return [
      ['Planned stop', value.stop === null ? 'None recorded' : inr(value.stop)],
      ['Risk limit', inr(value.max_risk)],
      ['Rule version', value.rule_version],
    ]
  }
  return [
    ['Bar', `${value.instrument_id}, ${value.exchange}, ${value.interval}, ${value.adjustment_basis}`],
    ['Open', inr(value.open)],
    ['High', inr(value.high)],
    ['Low', inr(value.low)],
    ['Close', inr(value.close)],
    ['Volume', `${count(value.volume)} shares`],
  ]
}

function ReportView({ report, tradeId, focusSource }: { report: Schemas['Report']; tradeId: string; focusSource: string | null }) {
  const [target, setTarget] = useState({ id: focusSource })
  const sources = useRef<HTMLUListElement>(null)
  useEffect(() => {
    // Compared as text, so an ID can never act as a selector.
    const items = [...(sources.current?.children ?? [])] as HTMLElement[]
    items.find((item) => item.dataset.source === target.id)?.focus()
  }, [target])

  const references = (ids: string[]) => (
    <span className="flex flex-wrap gap-x-3">
      {ids.map((id) => (
        <button key={id} type="button" aria-label={`Go to source ${id}`} className={linkButton} onClick={() => setTarget({ id })}>
          {id}
        </button>
      ))}
    </span>
  )
  const { F01 } = report.workflow_results
  const about = F01 && 'trade_id' in F01 ? F01.trade_id : null
  const sale = about === tradeId && F01 && 'hypothetical_sale' in F01 ? F01.hypothetical_sale : null

  return (
    <>
      <Section title="Findings">
        {about !== null && about !== tradeId ? (
          <p>The findings of this investigation are about trade {about}, so they are not shown here.</p>
        ) : (
          <ul className="divide-y divide-rule border border-rule">
            {report.findings.map((finding, i) => (
              <li key={i} className="flex flex-wrap items-baseline justify-between gap-x-4 px-3 py-2">
                <span>{FINDINGS[finding.kind] ?? finding.kind}</span>
                <span className="font-semibold">
                  {'inr' in finding ? inr(finding.inr) : [finding.verdict, finding.observed ?? 'value unavailable'].filter(Boolean).join(', ')}
                </span>
                <span className="basis-full text-sm">{references(finding.evidence)}</span>
              </li>
            ))}
          </ul>
        )}
      </Section>
      {sale && (
        <Section title="Hypothetical sale at the stop">
          {'assumed_exit' in sale ? (
            <>
              <p className="mb-2 text-muted">This did not happen. It assumes a sale at the planned stop.</p>
              <Facts items={[['Assumed exit', inr(sale.assumed_exit)], ['Gross P&L in that case', inr(sale.gross_pnl)]]} />
              <p className="mt-2">{sale.execution_uncertainty}</p>
              {references(sale.evidence)}
            </>
          ) : (
            <p>{sale.state === 'unavailable' ? `Unavailable. ${sale.reason}` : 'Not requested.'}</p>
          )}
        </Section>
      )}
      <Section title="Sources">
        <ul ref={sources} className="space-y-3">
          {report.sources.map(({ id, ref, at, available_at, purpose, details: value }) => (
            <li key={id} data-source={id} aria-label={`Source ${id}`} tabIndex={-1} className="border border-rule p-3">
              <p className="font-semibold">{id}</p>
              <p className="text-sm break-all text-muted">{ref}</p>
              <Facts
                className="mt-2 text-sm"
                items={[
                  ...details(value),
                  ['Observed', timeText(at)],
                  ['Available', available_at ? timeText(available_at) : 'Not stated'],
                  ['Used for', purpose ? (purpose === 'decision' ? 'The decision' : 'The outcome') : 'Not stated'],
                ]}
              />
            </li>
          ))}
        </ul>
      </Section>
      <Section title="Limits of this investigation">
        {report.limitations.length === 0 ? <p>None were reported.</p> : (
          <ul className="list-disc space-y-1 pl-5">{report.limitations.map((text, i) => <li key={i}>{text}</li>)}</ul>
        )}
        <Facts
          className="mt-3 text-sm"
          items={[
            ['Investigation', `${report.investigation_id}, revision ${report.revision}`],
            ['Status', report.status === 'partial' ? 'Partial' : 'Completed'],
            ['As of', timeText(report.as_of)],
            ['Mode', report.mode === 'offline_replay' ? 'Offline replay' : 'Connected evaluation'],
            ['Trace ID', report.trace_id],
          ]}
        />
      </Section>
    </>
  )
}

export function EvidenceDrawer({
  tradeId, investigation, focusSource, onClose,
}: {
  tradeId: string
  investigation: Load<Schemas['Investigation']>
  focusSource: string | null
  onClose: () => void
}) {
  return (
    <Modal
      label={`Evidence for trade ${tradeId}`}
      onClose={onClose}
      className="mr-0 ml-auto h-dvh max-h-none w-full max-w-xl border-l border-muted bg-white p-0"
    >
      <div className="sticky top-0 z-10 flex items-center justify-between gap-4 border-b border-rule bg-white px-5 py-3">
        <h2 className="min-w-0 text-xl font-semibold">Evidence for trade {tradeId}</h2>
        <button type="button" className={button} onClick={onClose}>Close</button>
      </div>
      <div className="px-5 pb-6">
        {investigation.state === 'ready' && isReport(investigation.data) && covers(investigation.data, tradeId) ? (
          <ReportView report={investigation.data} tradeId={tradeId} focusSource={focusSource} />
        ) : (
          <div className="pt-4">
            {investigation.state === 'loading' && <StatePanel kind="loading" title="Loading the investigation" />}
            {investigation.state === 'failed' && <FailureNotice failure={investigation.failure} title="The investigation cannot be shown" />}
            {investigation.state === 'idle' && (
              <StatePanel kind="unavailable" title="No investigation is loaded">
                Findings, the plan and their sources come from an investigation of this trade.
              </StatePanel>
            )}
            {investigation.state === 'ready' &&
              (isReport(investigation.data) ? (
                <StatePanel kind="unavailable" title="The loaded investigation does not cover this trade" />
              ) : (
                <StatePanel kind="unavailable" title="There is no report yet">{unfinished(investigation.data)}</StatePanel>
              ))}
          </div>
        )}
      </div>
    </Modal>
  )
}
