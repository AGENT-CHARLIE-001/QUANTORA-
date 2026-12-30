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
