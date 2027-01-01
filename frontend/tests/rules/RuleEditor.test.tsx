import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { StrictMode } from 'react'
import { describe, expect, test } from 'vitest'
import type { Client } from '../../src/api/client'
import type { Schemas } from '../../src/api/operations'
import { PaperTrading } from '../../src/paper/PaperTrading'
import { RuleEditor } from '../../src/rules/RuleEditor'
import { json, later, refuse, serve } from '../dashboard/support'
import { account, checkOrder, compliant, settle } from '../paper/support'

const user = userEvent.setup()
const button = (name: string) => screen.getByRole('button', { name })
const LABELS = {
  'config.max_risk': 'Largest planned risk per trade (₹)',
  'config.max_projected_daily_loss': 'Largest projected loss per day (₹)',
  'config.max_entries': 'Most entries per day',
  'config.max_exposure_pct': 'Largest exposure (%)',
  'config.earliest_entry_ist': 'Earliest entry time (IST)',
  'config.require_above_sma20': 'Price must be above the 20-bar average',
  effective_at: 'Takes effect at (IST)',
  expected_version: 'Newest stored version',
}
type Name = keyof typeof LABELS
const field = (name: Name) => screen.getByLabelText(LABELS[name])
// The example in API contracts section 3, with the version and time of this test.
const body: Schemas['RuleCommand'] = {
  expected_version: 3,
  effective_at: '2026-12-16T09:15:00+05:30',
  config: {
    max_risk: '1000.10', max_projected_daily_loss: '3000.00', max_entries: 5, max_exposure_pct: '25.00', earliest_entry_ist: '09:30',
    require_above_sma20: false,
  },
}
const saved = (version = 4): Schemas['RuleVersion'] => ({ rule_id: `rule_${version}`, version, effective_at: body.effective_at, config: body.config })
const NOT_BLOCKING = 'Checked when trades are reviewed. It does not stop a paper order yet.'

function setup(...replies: (() => Response | Promise<Response>)[]) {
  const server = serve({
    'GET /portfolio': () => json(account()),
    'POST /rules': () => replies.shift()!(),
    'POST /paper/previews': () => json(compliant),
  })
  const open = (client: Client = server.client) => render(<StrictMode><RuleEditor client={client} /></StrictMode>)
  return { ...server, open, sent: () => server.to('POST /rules') }
}
async function fill(changes: Partial<Record<Name, string>> = {}) {
  const values: Partial<Record<Name, string>> = {
    'config.max_risk': '1000.10', 'config.max_projected_daily_loss': '3000.00', 'config.max_entries': '5', 'config.max_exposure_pct': '25.00',
    'config.earliest_entry_ist': '09:30', effective_at: '2026-12-16T09:15:00', expected_version: '3', ...changes,
  }
  for (const [name, value] of Object.entries(values)) {
    await user.clear(field(name as Name))
    if (value) await user.type(field(name as Name), value)
  }
  await user.selectOptions(field('config.require_above_sma20'), 'no')
}
async function save() {
  await user.click(button('Review the rules'))
  await user.click(button('Save the rules'))
}

describe('the form', () => {
  test('says that stored rules cannot be read, and starts with no version at all', async () => {
    const { client, open } = setup()
    // A preview names the rule version that it used. That is not the newest stored version.
    const paper = render(<PaperTrading client={client} />)
    await checkOrder()
    expect(screen.getByText('Rule version').nextElementSibling).toHaveTextContent('4')
    paper.unmount()
    open()
    expect(screen.getByText('Your stored rules cannot be shown yet')).toBeVisible()
    expect(field('expected_version')).toHaveValue('')
    expect(field('expected_version')).toHaveAccessibleDescription(/Stored rules cannot be shown yet, so enter the number yourself/)
    for (const name of Object.keys(LABELS) as Name[]) expect(field(name)).toHaveValue('')
  })

  test('explains both conditions for the time', () => {
    setup().open()
    expect(field('effective_at')).toHaveAccessibleDescription(
      /Later than the replay clock and than the start of the newest stored version\. A saved version that starts in the future can only be followed by a later one\./,
    )
  })

  test('says at two fields, and only there, that the rule does not stop an order', async () => {
    setup(() => refuse(422, 'VALIDATION_ERROR', 'Check.', { fields: [{ path: 'config.earliest_entry_ist', code: 'invalid' }, { path: 'config.require_above_sma20', code: 'invalid' }] })).open()
    const noted: Name[] = ['config.earliest_entry_ist', 'config.require_above_sma20']
    for (const name of Object.keys(LABELS) as Name[]) {
      if (noted.includes(name)) expect(field(name)).toHaveAccessibleDescription(NOT_BLOCKING)
      else expect(field(name)).not.toHaveAccessibleDescription(/does not stop a paper order/)
    }
    await fill()
    await user.click(button('Review the rules'))
    const dialog = within(screen.getByRole('dialog', { name: 'Confirm the new rules' }))
    for (const name of noted) expect(dialog.getByText(LABELS[name]).nextElementSibling).toHaveTextContent(NOT_BLOCKING)
    await user.click(button('Save the rules'))
    await screen.findByText('The rules were not saved')
    for (const name of noted) expect(field(name)).toHaveAccessibleDescription(`${NOT_BLOCKING} The server did not accept this: invalid.`)
  })

  test('asks for every missing value and sends nothing', async () => {
    const { open, sent } = setup()
    open()
    await user.click(button('Review the rules'))
    for (const name of Object.keys(LABELS) as Name[]) {
      expect(field(name)).toBeInvalid()
      expect(field(name)).toHaveAccessibleDescription(/Enter|Choose/)
    }
    expect(field('config.max_risk')).toHaveFocus()
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(sent()).toHaveLength(0)
  })

  test.each<[Name, string]>([
    ['config.max_risk', '0.00'], ['config.max_risk', '1,000'], ['config.max_risk', '1.1234567'],
    ['config.max_projected_daily_loss', '-5'], ['config.max_entries', '0'], ['config.max_entries', '1.5'], ['config.max_entries', '1e3'],
    ['config.max_exposure_pct', '100.01'], ['expected_version', '0'], ['expected_version', '9007199254740992'],
  ])('%s refuses %s at the field, and no other field', async (name, value) => {
    const { open, sent } = setup()
    open()
    await fill({ [name]: value })
    await user.click(button('Review the rules'))
    expect(field(name)).toBeInvalid()
    expect(field(name)).toHaveFocus()
    expect(document.querySelectorAll('[aria-invalid=true]')).toHaveLength(1)
    expect(sent()).toHaveLength(0)
  })

  test('a denied account leaves the form usable and says why the clock is missing', async () => {
    const { client } = serve({ 'GET /portfolio': () => refuse(403, 'FORBIDDEN') })
    render(<RuleEditor client={client} />)
    expect(await screen.findByText('The replay clock cannot be shown')).toBeVisible()
    expect(button('Review the rules')).toBeEnabled()
  })
})

describe('saving', () => {
  test('sends the reviewed set once, with amounts as typed, and only after the confirmation', async () => {
    const answer = later()
    const { open, sent } = setup(() => answer.response)
    open()
    await fill()
    await user.click(button('Review the rules'))
    const dialog = within(screen.getByRole('dialog', { name: 'Confirm the new rules' }))
    for (const [name, text] of [
      [LABELS['config.max_risk'], '₹1,000.10'], [LABELS['config.max_projected_daily_loss'], '₹3,000.00'], [LABELS['config.max_entries'], '5'],
      [LABELS['config.max_exposure_pct'], '25.00%'], [LABELS['config.earliest_entry_ist'], '09:30'], [LABELS['config.require_above_sma20'], 'No'],
      ['Takes effect', '16 Dec 2026, 09:15:00 IST'], ['Follows version', '3'],
    ] as const) expect(dialog.getByText(name).nextElementSibling).toHaveTextContent(text)
    await user.click(button('Go back'))
    expect(sent()).toHaveLength(0)
    await user.click(button('Review the rules'))
    const go = button('Save the rules')
    act(() => {
      fireEvent.click(go)
      fireEvent.click(go)
      fireEvent.click(go)
    })
    expect(await screen.findByText('Saving the rules')).toBeVisible()
    expect(button('Review the rules')).toBeDisabled()
    await settle()
    expect(sent()).toHaveLength(1)
    expect(sent()[0]!.body).toEqual(body)
    await act(async () => answer.release(json(saved(), 201)))
  })

  test('a 201 shows the version and fills in the next number, for this client only and in memory only', async () => {
    const { open } = setup(() => json(saved(), 201))
    const first = open()
    await fill()
    await save()
    const result = within(await screen.findByRole('region', { name: 'Saved rules' }))
    expect(result.getByText('Version').nextElementSibling).toHaveTextContent('4')
    expect(result.getByText('Takes effect').nextElementSibling).toHaveTextContent('16 Dec 2026, 09:15:00 IST')
    expect(field('expected_version')).toHaveValue('4')
    expect(field('effective_at')).toHaveValue('')
    expect(window.localStorage.length + window.sessionStorage.length).toBe(0)
    first.unmount()
    const again = open()
    expect(field('expected_version')).toHaveValue('4')
    again.unmount()
    open(setup().client)
    expect(field('expected_version')).toHaveValue('')
    expect(screen.queryByRole('region', { name: 'Saved rules' })).toBeNull()
  })

  test('a 409 says that the number does not match, suggests no other and forgets a remembered one', async () => {
    const { open, sent } = setup(() => json(saved(), 201), () => refuse(409, 'CONFLICT', 'The rule version is stale.'))
    const first = open()
    await fill()
    await save()
    await screen.findByRole('region', { name: 'Saved rules' })
    await user.type(field('effective_at'), '2026-12-17T09:15:00')
    await save()
    expect(await screen.findByText('The rules were not saved')).toBeVisible()
    expect(field('expected_version')).toBeInvalid()
    expect(field('expected_version')).toHaveFocus()
    expect(field('expected_version')).toHaveValue('4')
    expect(field('expected_version')).toHaveAccessibleDescription(/This number does not match the newest stored version\.$/)
    expect(document.body).not.toHaveTextContent(/version \d|number \d|try \d/i)
    expect(sent()).toHaveLength(2)
    first.unmount()
    open()
    expect(field('expected_version')).toHaveValue('')
  })

  test.each(Object.keys(LABELS) as Name[])('a 422 on %s appears at that field, which takes the focus', async (name) => {
    const { open } = setup(() => refuse(422, 'VALIDATION_ERROR', 'Check the indicated fields.', { fields: [{ path: name, code: 'out_of_range' }] }))
    open()
    await fill()
    await save()
    await screen.findByText('The rules were not saved')
    expect(field(name)).toHaveAccessibleDescription(/The server did not accept this: out of range\.$/)
    expect(field(name)).toHaveFocus()
    expect(document.querySelectorAll('[aria-invalid=true]')).toHaveLength(1)
    if (name === 'config.require_above_sma20') await user.selectOptions(field(name), 'yes')
    else await user.clear(field(name))
    expect(field(name)).not.toBeInvalid()
  })

  test('a 422 on no single field is listed in the notice', async () => {
    const { open } = setup(() => refuse(422, 'VALIDATION_ERROR', 'Check.', { fields: [{ path: 'config', code: 'invalid' }, { path: 'body', code: 'invalid' }] }))
    open()
    await fill()
    await save()
    expect(await screen.findByText('config: invalid')).toBeVisible()
    expect(screen.getByText('body: invalid')).toBeVisible()
    expect(document.querySelector('[aria-invalid=true]')).toBeNull()
  })

  test('an earlier time is left to the server', async () => {
    const { open, sent } = setup(() => refuse(422, 'VALIDATION_ERROR', 'Check.', { fields: [{ path: 'effective_at', code: 'out_of_range' }] }))
    open()
    await fill({ effective_at: '2020-01-01T09:15:00' })
    await save()
    await screen.findByText('The rules were not saved')
    expect((sent()[0]!.body as Schemas['RuleCommand']).effective_at).toBe('2020-01-01T09:15:00+05:30')
  })

  test('a 403 is denied with its trace ID', async () => {
    const { open } = setup(() => refuse(403, 'FORBIDDEN'))
    open()
    await fill()
    await save()
    const panel = (await screen.findByText('The rules were not saved')).closest('[role]')!
    expect(panel).toHaveTextContent(/Access denied.*does not include this permission.*Trace ID tr_777/)
  })
})

describe('an uncertain save', () => {
  test.each<[string, () => Response | Promise<Response>]>([
    ['a lost connection', () => Promise.reject(new TypeError('failed'))],
    ['a 500', () => refuse(500, 'INTERNAL')],
    ['a 503', () => refuse(503, 'UNAVAILABLE')],
    ['an unreadable answer', () => json('{', 201)],
  ])('after %s the rules may have been saved, nothing is sent again, and the warning survives leaving', async (_, fail) => {
    const { open, sent } = setup(fail)
    const first = open()
    await fill()
    await save()
    expect(await screen.findByText('These rules may have been saved')).toBeVisible()
    await settle()
    first.unmount()
    open()
    expect(screen.getByText('These rules may have been saved')).toBeVisible()
    expect(document.body).not.toHaveTextContent('were not saved')
    await settle()
    expect(sent()).toHaveLength(1)
    expect(screen.queryByRole('button', { name: /again/i })).toBeNull()
  })

  test('the reader can confirm a new command, and a 409 on it does not take the warning away', async () => {
    const { open, sent } = setup(() => refuse(500, 'INTERNAL'), () => refuse(409, 'CONFLICT'), () => json(saved(5), 201))
    open()
    await fill()
    await save()
    await screen.findByText('These rules may have been saved')
    await save()
    expect(await screen.findByText('The rules were not saved')).toBeVisible()
    expect(within(screen.getByRole('list', { name: 'Earlier rules' })).getByRole('listitem')).toHaveTextContent(
      'Rules that take effect at 16 Dec 2026, 09:15:00 IST, after version 3',
    )
    expect(sent()).toHaveLength(2)
    expect(sent()[1]!.body).toEqual(sent()[0]!.body)
    await user.clear(field('expected_version'))
    await user.type(field('expected_version'), '4')
    await save()
    await screen.findByRole('region', { name: 'Saved rules' })
    expect(document.body).not.toHaveTextContent('may have been saved')
  })

  test('a remembered number is forgotten', async () => {
    const { open } = setup(() => json(saved(), 201), () => refuse(500, 'INTERNAL'))
    const first = open()
    await fill()
    await save()
    await screen.findByRole('region', { name: 'Saved rules' })
    await user.type(field('effective_at'), '2026-12-17T09:15:00')
    await save()
    await screen.findByText('These rules may have been saved')
    first.unmount()
    open()
    expect(field('expected_version')).toHaveValue('')
  })

  test('two uncertain saves are both remembered', async () => {
    const { open } = setup(() => refuse(500, 'INTERNAL'), () => refuse(500, 'INTERNAL'), () => refuse(403, 'FORBIDDEN'))
    open()
    await fill()
    await save()
    await screen.findByText('These rules may have been saved')
    await fill({ effective_at: '2026-12-17T09:15:00' })
    await save()
    await screen.findByText('Earlier rules may have been saved')
    await waitFor(() => expect(screen.getByText('These rules may have been saved')).toBeVisible())
    await save()
    await screen.findByText('The rules were not saved')
    expect(within(screen.getByRole('list', { name: 'Earlier rules' })).getAllByRole('listitem')).toHaveLength(2)
  })

  test('an answer that arrives while the page is closed is shown on return', async () => {
    const answer = later()
    const { open, sent } = setup(() => answer.response)
    const first = open()
    await fill()
    await save()
    first.unmount()
    await act(async () => answer.release(json(saved(), 201)))
    await settle()
    open()
    expect(screen.getByRole('region', { name: 'Saved rules' })).toHaveTextContent('rule_4')
    expect(field('expected_version')).toHaveValue('4')
    expect(sent()).toHaveLength(1)
  })
})

test('hostile server text is shown as text', async () => {
  const hostile = '<img/src=x/onerror=alert(1)>'
  const { open } = setup(() => json({ ...saved(), rule_id: hostile }, 201))
  const { container } = open()
  await fill()
  await save()
  await waitFor(() => expect(screen.getByText(hostile)).toBeVisible())
  expect(container.querySelector('img, [onerror]')).toBeNull()
})
