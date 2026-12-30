import report from '../../../contracts/examples/f02-partial.json'
import type { Schemas } from '../../src/api/operations'

/**
 * An F02 report over two trades, built from f02-partial.json. Q-002 breaks the limit with a risk of
 * 2,000. Q-001 passes: 100 shares, entry 1,500 and stop 1,495 give a risk of 500. The two findings
 * repeat the amounts of Q-002, and, as in every report, they name no trade.
 */
export function f02Report(): Schemas['Report'] {
  const [buy, plan] = report.sources as [Schemas['Source'], Schemas['Source']]
  const violation = report.workflow_results.F02.assessments[0]!
  const other = { ...violation, trade_id: 'Q-002' }
  const own = {
    ...violation,
    trade_id: 'Q-001',
    state: 'pass',
    rules: [{ ...violation.rules[0], state: 'pass', observed: '500.00', limit_excess: '0.00', evidence: ['E4', 'E5'] }],
  }
  const built = {
    ...report,
    investigation_id: 'inv_001',
    sources: [
      { ...buy, ref: 'fixture-v1/Q-002/buy', details: { ...buy.details, fill_id: 'f21', order_id: 'o21' } },
      { ...plan, ref: 'fixture-v1/Q-002/plan-v1', details: { ...plan.details, trade_id: 'Q-002' } },
      { ...buy, id: 'E4', ref: 'fixture-v1/Q-001/buy' },
      { ...plan, id: 'E5', ref: 'fixture-v1/Q-001/plan-v1', details: { ...plan.details, stop: '1495.00', trade_id: 'Q-001' } },
    ],
    workflow_results: { F02: { ...report.workflow_results.F02, assessments: [other, own], coverage: { numerator: 2, denominator: 4 }, compliance: { numerator: 1, denominator: 2 } } },
  }
  // JSON imports have wide types. The client validates the report in every use.
  return built as unknown as Schemas['Report']
}
