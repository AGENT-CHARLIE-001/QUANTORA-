import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import type { Schemas } from '../api/operations'
import { StateMark, StatePanel } from '../shell/StatePanel'
import { covers, evidenceFor, gapsFor, isReport, unfinished } from './evidence'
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
      ...(value.trade_id === undefined ? [] : [['Plan of trade', value.trade_id] as [string, ReactNode]]),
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

type Rule = Schemas['TradeAssessment']['rules'][number]

const RULES: Record<Rule['rule'], string> = {
  planned_risk: 'Planned risk',
  earliest_entry_ist: 'Earliest entry time',
  above_sma20: 'Price above the 20-bar average',
}
const RESULTS = { pass: 'Pass', violation: 'Violation', unknown: 'Unknown' }

function ruleFacts(rule: Rule): [string, ReactNode][] {
  const show = (value: string | null) =>
    value === null ? <StateMark kind="unavailable" /> : rule.rule === 'earliest_entry_ist' ? `${value} IST` : inr(value)
  return [
    ['Result', RESULTS[rule.state]],
    ['This trade', show(rule.observed)],
    ['Limit', show(rule.threshold)],
    ...(rule.rule === 'planned_risk'
      ? [['Above the limit', typeof rule.limit_excess === 'string' ? inr(rule.limit_excess) : <StateMark kind="unavailable" />] as [string, ReactNode]]
      : []),
    ['Rule version', rule.rule_version],
  ]
}

function Withheld({ count: hidden, name }: { count: number; name: string }) {
  if (hidden === 0) return null
  const one = hidden === 1
  return (
    <p className="mt-2 text-muted">
      {`${count(hidden)} ${name}${one ? ' is' : 's are'} not shown, because the report does not tie ${one ? 'it' : 'them'} to this trade.`}
    </p>
  )
}

/** The report's own reasons for what it has no result for. */
function Gaps({ report, tradeId }: { report: Schemas['Report']; tradeId: string }) {
  const gaps = gapsFor(report, tradeId)
  if (gaps.length === 0) return null
  return (
    <div className="space-y-3 py-4">
      {gaps.map(({ title, reason, named }) => (
        <StatePanel key={title} kind="unavailable" title={title}>
          <p>{reason}</p>
          {!named && <p className="mt-1">The report does not say which trade this was about.</p>}
        </StatePanel>
      ))}
    </div>
  )
}

function ReportView({ report, trade, focusSource }: { report: Schemas['Report']; trade: Schemas['Trade']; focusSource: string | null }) {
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
  const { findings, sources: ownSources, assessment, sale, withheld } = evidenceFor(report, trade)

  return (
    <>
      <Gaps report={report} tradeId={trade.trade_id} />
      <Section title="Findings">
        {findings.length > 0 && (
          <ul className="divide-y divide-rule border border-rule">
            {findings.map((finding, i) => (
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
        {report.findings.length === 0 && <p>None were reported.</p>}
        <Withheld count={withheld.findings} name="finding" />
      </Section>
      {assessment && (
        <Section title="Rule check of this trade">
          <ul className="divide-y divide-rule border border-rule">
            {assessment.rules.map((rule) => (
              <li key={rule.rule} className="space-y-2 px-3 py-2">
                <p className="font-semibold">{RULES[rule.rule]}</p>
                <Facts className="text-sm" items={ruleFacts(rule)} />
                {rule.reason && <p>{rule.reason}</p>}
                <div className="text-sm">{references(rule.evidence)}</div>
              </li>
            ))}
          </ul>
          <p className="mt-2 text-sm text-muted">Checked as of entry, {timeText(assessment.decision_at)}.</p>
        </Section>
      )}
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
          {ownSources.map(({ id, ref, at, available_at, purpose, details: value }) => (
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
        <Withheld count={withheld.sources} name="source" />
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
  trade, investigation, focusSource, onClose,
}: {
  trade: Schemas['Trade']
  investigation: Load<Schemas['Investigation']>
  focusSource: string | null
  onClose: () => void
}) {
  const tradeId = trade.trade_id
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
          <ReportView report={investigation.data} trade={trade} focusSource={focusSource} />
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
                <>
                  <StatePanel
                    kind="unavailable"
                    title={
                      gapsFor(investigation.data, tradeId).length
                        ? 'The loaded investigation names no result for this trade'
                        : 'The loaded investigation does not cover this trade'
                    }
                  />
                  <Gaps report={investigation.data} tradeId={tradeId} />
                </>
              ) : (
                <StatePanel kind="unavailable" title="There is no report yet">{unfinished(investigation.data)}</StatePanel>
              ))}
          </div>
        )}
      </div>
    </Modal>
  )
}
