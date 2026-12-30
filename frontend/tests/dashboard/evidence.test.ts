import { expect, test } from 'vitest'
import type { Schemas } from '../../src/api/operations'
import { fillEvidence, planFor } from '../../src/dashboard/evidence'
import { example } from '../api/support'

type Report = Schemas['Report']
const q001 = (): Report => example('q-001-completed')
const plan = (id: string, details: object): Schemas['Source'] => ({
  id, ref: `fixture-v1/${id}`, at: '2026-12-15T10:10:00+05:30',
  details: { stop: '1470.00', max_risk: '1000.00', rule_version: 1, ...details },
})

test('the plan of Q-001 is the one its planned risk finding cites', () => {
  expect(planFor(q001(), 'Q-001')).toMatchObject({ id: 'E3', plan: { stop: '1480.00', max_risk: '1000.00' } })
})

test('a plan without a stop is found, and says so', () => {
  expect(planFor(example('q-001-missing-stop'), 'Q-001')).toMatchObject({ id: 'E3', plan: { stop: null } })
})

test('a report about another trade gives no plan', () => {
  expect(planFor(q001(), 'Q-002')).toBeNull()
})

test('a plan named for the trade wins, and one named for another trade is never borrowed', () => {
  const report = q001()
  report.sources.push(plan('E9', { trade_id: 'Q-002' }))
  expect(planFor(report, 'Q-002')).toMatchObject({ id: 'E9' })
  report.findings = report.findings.filter((finding) => finding.kind === 'gross_pnl')
  expect(planFor(report, 'Q-001')).toMatchObject({ id: 'E3' })
})

test('two plans that could both apply are not guessed between', () => {
  const report = q001()
  report.findings = report.findings.filter((finding) => finding.kind === 'gross_pnl')
  report.sources.push(plan('E9', {}))
  expect(planFor(report, 'Q-001')).toBeNull()
})

test('an unnamed plan cited by the F02 rule of another trade belongs to that trade', () => {
  const report = q001()
  report.sources.push(plan('E9', {}))
  const strategy = report.workflow_results.F02 as Schemas['Strategy']
  const first = strategy.assessments[0]!
  strategy.assessments.push({ ...first, trade_id: 'Q-002', rules: [{ ...first.rules[0]!, evidence: ['E9'] }] })
  expect(planFor(report, 'Q-002')).toMatchObject({ id: 'E9' })
  report.findings = report.findings.filter((finding) => finding.kind === 'gross_pnl')
  expect(planFor(report, 'Q-001')).toMatchObject({ id: 'E3' })
})

test('a fill is linked to the source with the same fill and order', () => {
  const fill = { fill_id: 'f1', order_id: 'o1', side: 'buy' as const, quantity: 100, price: '1500.00', executed_at: '2026-12-15T10:15:00+05:30' }
  expect(fillEvidence(q001(), fill)).toBe('E1')
  expect(fillEvidence(q001(), { ...fill, fill_id: 'f9' })).toBeNull()
})
