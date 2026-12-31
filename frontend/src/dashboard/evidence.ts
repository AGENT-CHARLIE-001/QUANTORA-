import type { Schemas } from '../api/operations'

type Report = Schemas['Report']
export type FoundPlan = { id: string; plan: Schemas['Plan'] }

/** Queued, paused, failed and cancelled investigations carry no findings or sources. */
export const isReport = (investigation: Schemas['Investigation']): investigation is Report =>
  investigation.status === 'completed' || investigation.status === 'partial'

/** The recorded plan of one trade by the ownership rules of API contracts section 5, or null when none is certain. */
export function planFor({ sources, findings, workflow_results: { F01, F02 } }: Report, tradeId: string): FoundPlan | null {
  const plans = sources.flatMap(({ id, details }) => (details && 'max_risk' in details ? [{ id, plan: details }] : []))
  const only = (matches: FoundPlan[]) => (matches.length === 1 ? matches[0]! : null)
  const citedBy = (belongs: (trade: string) => boolean) =>
    (F02 && 'assessments' in F02 ? F02.assessments : [])
      .filter(({ trade_id }) => belongs(trade_id))
      .flatMap(({ rules }) => rules.flatMap(({ evidence }) => evidence))
  const named = plans.filter(({ plan }) => plan.trade_id === tradeId)
  const unnamed = plans.filter(({ plan }) => plan.trade_id === undefined)

  if (F01 && 'trade_id' in F01 && F01.trade_id === tradeId) {
    const cited = findings.find(({ kind }) => kind === 'planned_risk')?.evidence ?? []
    const citedPlans = plans.filter(({ id }) => cited.includes(id))
    if (citedPlans.length) return only(citedPlans)
    if (named.length) return only(named)
    const others = citedBy((trade) => trade !== tradeId)
    return only(unnamed.filter(({ id }) => !others.includes(id)))
  }
  if (named.length) return only(named)
  const own = citedBy((trade) => trade === tradeId)
  return only(unnamed.filter(({ id }) => own.includes(id)))
}

/** The source that records this fill, if the report cites it. */
export function fillEvidence({ sources }: Report, { fill_id, order_id }: Schemas['Fill']) {
  const source = sources.find(
    ({ details }) => details && 'fill_id' in details && details.fill_id === fill_id && details.order_id === order_id,
  )
  return source?.id ?? null
}

/** Whether the report says anything about this trade by name. */
export function covers({ workflow_results: { F01, F02 } }: Report, tradeId: string) {
  if (F01 && 'trade_id' in F01 && F01.trade_id === tradeId) return true
  return !!F02 && 'assessments' in F02 && [...F02.assessments, ...(F02.unassessed ?? [])].some(({ trade_id }) => trade_id === tradeId)
}

/** Why a part of the report has no result for this trade. A failed section names no trade, so it is never tied to one. */
export function gapsFor({ workflow_results: { F01, F02 } }: Report, tradeId: string) {
  const gaps: { title: string; reason: string; named: boolean }[] = []
  if (F01 && 'status' in F01) gaps.push({ title: 'The trade autopsy in this report failed', reason: F01.reason, named: false })
  if (F01 && 'open_quantity' in F01 && F01.trade_id === tradeId) {
    gaps.push({ title: 'This trade was still open, so it has no trade autopsy', reason: F01.reason, named: true })
  }
  if (F02 && 'status' in F02) gaps.push({ title: 'The rule check in this report failed', reason: F02.reason, named: false })
  const unassessed = F02 && 'assessments' in F02 ? F02.unassessed?.find(({ trade_id }) => trade_id === tradeId) : undefined
  if (unassessed) {
    const title = unassessed.outcome === 'lookup_failed' ? 'The rules of this trade could not be read' : 'No rule applied to this trade'
    gaps.push({ title, reason: unassessed.reason, named: true })
  }
  return gaps
}

/**
 * The parts of a report that it ties to one trade. A finding and most sources name no trade, so
 * whatever the report does not tie to this trade is left out and only counted.
 */
export function evidenceFor(report: Report, trade: Schemas['Trade']) {
  const { F01, F02 } = report.workflow_results
  const own = F01 && 'trade_id' in F01 && F01.trade_id === trade.trade_id ? F01 : null
  const closed = own && 'gross_pnl' in own ? own : null
  const assessment = (F02 && 'assessments' in F02 ? F02.assessments : []).find(({ trade_id }) => trade_id === trade.trade_id) ?? null

  // API contracts section 5, "Core amounts". With a closed F01 trade these come from F01, and the
  // excess is about that trade only when F02 assessed its risk. Otherwise any trade is possible.
  const tied = new Set(closed ? ['gross_pnl', 'loss_beyond_plan', 'planned_risk'] : [])
  if (closed && assessment?.rules.some((rule) => rule.rule === 'planned_risk' && typeof rule.limit_excess === 'string')) {
    tied.add('limit_excess')
  }
  const findings = report.findings.filter(({ kind }) => tied.has(kind))
  const sale = closed?.hypothetical_sale ?? null

  const cited = new Set([
    ...(closed ? closed.timeline : []),
    ...(own && 'evidence' in own ? own.evidence : []),
    ...(closed?.benchmark && 'evidence' in closed.benchmark ? closed.benchmark.evidence : []),
    ...(sale && 'evidence' in sale ? sale.evidence : []),
    ...findings.flatMap(({ evidence }) => evidence),
    ...(assessment?.rules.flatMap(({ evidence }) => evidence) ?? []),
    ...trade.fills.map((fill) => fillEvidence(report, fill)),
    planFor(report, trade.trade_id)?.id,
  ])
  const sources = report.sources.filter(({ id, details }) => {
    const namesAnother = details && 'max_risk' in details && details.trade_id !== undefined && details.trade_id !== trade.trade_id
    return cited.has(id) && !namesAnother
  })
  return {
    findings,
    sources,
    assessment,
    sale,
    withheld: { findings: report.findings.length - findings.length, sources: report.sources.length - sources.length },
  }
}

/** Why an investigation has no report, in words. */
export function unfinished(investigation: Exclude<Schemas['Investigation'], Report>) {
  switch (investigation.status) {
    case 'needs_clarification':
      return 'The investigation is waiting for an answer.'
    case 'failed':
      return `The investigation failed. ${investigation.error.message} Trace ID ${investigation.error.trace_id}.`
    case 'cancelled':
      return 'The investigation was cancelled.'
    default:
      return 'The investigation has not finished. Refresh to read it again.'
  }
}
