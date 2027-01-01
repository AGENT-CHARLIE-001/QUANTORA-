import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { StrictMode } from 'react'
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest'
import { Access } from '../../src/access/Access'
import { createSession } from '../../src/access/session'
import { SignOut } from '../../src/access/SignOut'
import type { Client } from '../../src/api/client'
import type { Schemas } from '../../src/api/operations'
import { Dashboard } from '../../src/dashboard/Dashboard'
import { PaperTrading } from '../../src/paper/PaperTrading'
import { RuleEditor } from '../../src/rules/RuleEditor'
import { ORIGIN } from '../api/support'
import { example, json, later, refuse } from '../dashboard/support'
import { account, advanced, button, compliant, conflict, moveClock, placeOrder, receipt, settle } from '../paper/support'

vi.mock('echarts/core', async (original) => ({
  ...(await original<object>()),
  init: (await import('../dashboard/support')).init,
}))

const user = userEvent.setup()
const PASSWORD = 'synthetic-password-canary'
type Call = { route: string; bearer: string | null; key: string | null; body: string; url: string; aborted: () => boolean }
type Reply = (call: Call) => Response | Promise<Response>

/** A server that gives every sign-in its own token, and the real session and client in front of it. */
function setup(routes: Record<string, Reply> = {}) {
  const calls: Call[] = []
  let issued = 0
  const all: Record<string, Reply> = {
    'POST /auth/token': () => json(token(`synthetic-token-canary-${++issued}`)),
    'GET /portfolio': () => json(account()),
    'GET /trades': () => json({ items: [], next_cursor: null }),
    'GET /market/instruments': () => json(example('market-instruments')),
    'POST /paper/previews': () => json(compliant),
    ...routes,
  }
  const session = createSession({
    baseUrl: ORIGIN,
    fetch: async (input, init = {}) => {
      const url = new URL(String(input))
      const headers = new Headers(init.headers)
      const call: Call = {
        route: `${init.method} ${url.pathname.replace('/api/v1', '')}`, url: url.href, bearer: headers.get('Authorization'),
        key: headers.get('Idempotency-Key'), body: String(init.body ?? ''), aborted: () => init.signal?.aborted ?? false,
      }
      calls.push(call)
      return all[call.route]!(call)
    },
  })
  const clients: Client[] = []
  const show = (screenFor: (client: Client) => React.ReactNode = () => <p>Inside</p>) =>
    render(
      <StrictMode>
        <Access session={session}>
          {(client) => {
            if (!clients.includes(client)) clients.push(client)
            return <><SignOut session={session} />{screenFor(client)}</>
          }}
        </Access>
      </StrictMode>,
    )
  return { session, calls, clients, show, to: (route: string) => calls.filter((call) => call.route === route) }
}
const token = (access_token: string, expires_in = 900): Schemas['Token'] => ({ access_token, token_type: 'Bearer', expires_in })

async function signIn(name = 'demo-learner', password = PASSWORD) {
  await user.clear(screen.getByLabelText('Login name'))
  await user.type(screen.getByLabelText('Login name'), name)
  await user.type(screen.getByLabelText('Password'), password)
  await user.click(button('Sign in'))
}
/** Lets the time run out and makes the client notice, as a late browser timer would. */
async function expire(client: Client) {
  const clock = vi.spyOn(performance, 'now').mockReturnValue(performance.now() + 900_000)
  await act(async () => void (await client.request('getPortfolio').catch(() => {})))
  clock.mockRestore()
  await loginShown()
}
const signOutDialog = () => within(screen.getByRole('dialog', { name: 'Sign out without an answer' }))
const loginShown = () => screen.findByRole('heading', { name: 'Sign in', level: 1 })

describe('signing in', () => {
  test('sends name and password once, locks the form, then shows what is inside', async () => {
    const answer = later()
    const { show, to } = setup({ 'POST /auth/token': () => answer.response })
    show()
    await user.type(screen.getByLabelText('Login name'), 'demo-learner')
    await user.type(screen.getByLabelText('Password'), PASSWORD)
    const form = screen.getByRole('form', { name: 'Sign in' })
    act(() => {
      fireEvent.submit(form)
      fireEvent.submit(form)
      fireEvent.submit(form)
    })
    expect(screen.getByText('Signing in', { selector: 'p' })).toBeVisible()
    expect(screen.getByLabelText('Login name')).toBeDisabled()
    expect(screen.queryByText('Inside')).toBeNull()
    await settle()
    expect(to('POST /auth/token').map(({ body, bearer }) => [JSON.parse(body), bearer])).toEqual([[{ login: 'demo-learner', password: PASSWORD }, null]])
    await act(async () => answer.release(json(token('synthetic-token-canary'))))
    expect(await screen.findByText('Inside')).toBeVisible()
    expect(screen.queryByLabelText('Password')).toBeNull()
  })

  test('works with the keyboard alone', async () => {
    const { show } = setup()
    show()
    await user.tab()
    expect(screen.getByLabelText('Login name')).toHaveFocus()
    await user.keyboard('demo-learner')
    await user.tab()
    expect(screen.getByLabelText('Password')).toHaveFocus()
    await user.keyboard(`${PASSWORD}{Enter}`)
    expect(await screen.findByText('Inside')).toBeVisible()
  })

  test('the form can never put the password in the address', () => {
    setup().show()
    expect(screen.getByRole('form', { name: 'Sign in' })).toHaveAttribute('method', 'post')
  })

  test('a wrong password and an unknown name read the same, take the focus and empty the password', async () => {
    const { show, to } = setup({ 'POST /auth/token': () => refuse(401, 'UNAUTHENTICATED') })
    show()
    await signIn()
    const title = await screen.findByText('The login name or the password is not correct')
    expect(title.closest('[tabindex="-1"]')).toHaveFocus()
    expect(screen.getByText('Trace ID tr_777')).toBeVisible()
    expect(screen.queryByText(/Sign in again|expired|no longer accepts/)).toBeNull()
    expect(screen.getByLabelText('Login name')).toHaveValue('demo-learner')
    expect(screen.getByLabelText('Password')).toHaveValue('')
    await settle()
    expect(to('POST /auth/token')).toHaveLength(1)
  })

  test.each<[string, () => Response | Promise<Response>, RegExp]>([
    ['a 503', () => refuse(503, 'UNAVAILABLE'), /You could not be signed in.*says nothing about your password/],
    ['a 500', () => refuse(500, 'INTERNAL'), /You could not be signed in.*says nothing about your password/],
    ['a lost connection', () => Promise.reject(new TypeError('failed')), /You could not be signed in.*connection to the server failed.*says nothing about your password/],
    ['a 403', () => refuse(403, 'FORBIDDEN'), /Access denied.*You could not be signed in.*Trace ID tr_777/],
    ['an unreadable answer', () => json({ access_token: 'x y', token_type: 'Bearer', expires_in: 900 }), /You could not be signed in/],
  ])('after %s nobody is signed in, and the reader can try again', async (_, fail, text) => {
    let attempts = 0
    const { show, to } = setup({ 'POST /auth/token': () => (attempts++ ? json(token('synthetic-token-canary')) : fail()) })
    show()
    await signIn()
    await waitFor(() => expect(screen.getByRole('main')).toHaveTextContent(text))
    await settle()
    expect(to('POST /auth/token')).toHaveLength(1)
    await signIn()
    expect(await screen.findByText('Inside')).toBeVisible()
  })

  test('a missing server address is a fault of the set-up, not of the password', async () => {
    const session = createSession({ baseUrl: '' })
    render(<Access session={session}>{() => <p>Inside</p>}</Access>)
    await signIn()
    expect(await screen.findByText('The application is not set up')).toBeVisible()
  })
})

describe('too many attempts', () => {
  let now = 0
  beforeEach(() => {
    now = 5_000
    vi.spyOn(performance, 'now').mockImplementation(() => now)
  })
  afterEach(() => vi.restoreAllMocks())
  const limited = (wait?: string) => () =>
    new Response(JSON.stringify({ code: 'RATE_LIMITED', message: 'Too many requests.', retryable: true, trace_id: 'tr_777' }), {
      status: 429, headers: { 'Content-Type': 'application/json', ...(wait && { 'Retry-After': wait }) },
    })

  test('the wait is counted down, the button is locked, and nothing is sent by itself', async () => {
    const { show, to } = setup({ 'POST /auth/token': limited('42') })
    show()
    await signIn()
    expect(await screen.findByText('Too many attempts')).toBeVisible()
    expect(screen.getByText('You can try again in 42 seconds.')).toBeVisible()
    expect(button('Sign in')).toBeDisabled()
    fireEvent.submit(screen.getByRole('form', { name: 'Sign in' }))
    now += 41_000
    expect(await screen.findByText('You can try again in 1 second.', {}, { timeout: 3_000 })).toBeVisible()
    now += 1_000
    await waitFor(() => expect(button('Sign in')).toBeEnabled(), { timeout: 3_000 })
    expect(to('POST /auth/token')).toHaveLength(1)
  })

  test('without a number no time is invented', async () => {
    setup({ 'POST /auth/token': limited() }).show()
    await signIn()
    expect(await screen.findByText('Wait before you try again.')).toBeVisible()
    expect(screen.queryByText(/second/)).toBeNull()
    expect(button('Sign in')).toBeEnabled()
  })
})

describe('the end of a sign-in', () => {
  test('the login comes back when the token expires, counted from when the login was sent', async () => {
    const answer = later()
    const { show } = setup({ 'POST /auth/token': () => answer.response })
    show()
    await signIn()
    await act(() => new Promise((resolve) => setTimeout(resolve, 600)))
    await act(async () => answer.release(json(token('synthetic-token-canary', 1))))
    expect(await screen.findByText('Inside')).toBeVisible()
    expect(await screen.findByText('Your sign-in has expired', {}, { timeout: 700 })).toBeVisible()
    expect(screen.queryByText('Inside')).toBeNull()
    expect(screen.getByText('Anything you typed but did not send is lost.')).toBeVisible()
  })

  test('a very long lifetime does not end at once', async () => {
    setup({ 'POST /auth/token': () => json(token('synthetic-token-canary', Number.MAX_SAFE_INTEGER)) }).show()
    await signIn()
    await screen.findByText('Inside')
    await settle()
    expect(screen.getByText('Inside')).toBeVisible()
  })

  test('an expired token is not sent, even when the timer is late', async () => {
    const { show, clients, calls } = setup()
    show()
    await signIn()
    await screen.findByText('Inside')
    const before = calls.length
    const real = performance.now()
    const clock = vi.spyOn(performance, 'now').mockReturnValue(real + 900_000)
    await act(async () => void (await clients[0]!.request('getPortfolio').catch(() => {})))
    clock.mockRestore()
    expect(calls).toHaveLength(before)
    expect(await screen.findByText('Your sign-in has expired')).toBeVisible()
  })

  test.each<[string, (client: Client) => React.ReactNode]>([
    ['the dashboard', (client) => <Dashboard client={client} />],
    ['paper trading', (client) => <PaperTrading client={client} />],
    ['the rules', (client) => <RuleEditor client={client} />],
  ])('a 401 in %s brings the login back with the reason', async (_, screenFor) => {
    const { show } = setup({ 'GET /portfolio': () => refuse(401, 'UNAUTHENTICATED') })
    show(screenFor)
    await signIn()
    const title = await screen.findByText('The server no longer accepts your sign-in')
    expect(title.closest('[tabindex="-1"]')).toHaveFocus()
    await loginShown()
    expect(screen.queryByText(/may have/)).toBeNull()
  })

  test('a 403 does not sign anybody out', async () => {
    setup({ 'GET /portfolio': () => refuse(403, 'FORBIDDEN') }).show((client) => <PaperTrading client={client} />)
    await signIn()
    expect(await screen.findByText('The account cannot be shown')).toBeVisible()
    expect(screen.queryByLabelText('Password')).toBeNull()
  })

  test('a late 401 for an older token does not end a newer sign-in', async () => {
    const slow = later()
    const { show, clients } = setup({ 'GET /trades': () => slow.response })
    show()
    await signIn()
    await screen.findByText('Inside')
    const old = clients[0]!.request('listTrades').catch((error: unknown) => error)
    await user.click(button('Sign out'))
    await loginShown()
    await signIn()
    await screen.findByText('Inside')
    await act(async () => {
      slow.release(refuse(401, 'UNAUTHENTICATED'))
      await old
    })
    expect(screen.getByText('Inside')).toBeVisible()
  })

  test('signing out ends the sign-in, and the old client can send nothing more', async () => {
    const { show, clients, calls } = setup()
    show()
    await signIn('first')
    await screen.findByText('Inside')
    await user.click(button('Sign out'))
    expect(await screen.findByText('You are signed out')).toBeVisible()
    await signIn('second')
    await screen.findByText('Inside')
    const before = calls.length
    await expect(clients[0]!.request('getPortfolio')).rejects.toThrow('Sign in first')
    expect(calls).toHaveLength(before)
    await clients[1]!.request('getPortfolio')
    expect(calls.at(-1)!.bearer).toBe('Bearer synthetic-token-canary-2')
  })
})

describe('a command on its way when the sign-in ends', () => {
  const MAY = 'An order you confirmed may have been placed.'
  const ARRIVED = 'The answer to an order you confirmed has arrived.'
  const screenFor = (client: Client) => <PaperTrading client={client} />

  async function endDuring(kind: 'orders' | 'advance' = 'orders', end = true) {
    const answers: ReturnType<typeof later>[] = []
    const hold = () => {
      answers.push(later())
      return answers.at(-1)!.response
    }
    const app = setup({ 'POST /paper/orders': hold, 'POST /paper/advance': hold })
    app.show(screenFor)
    await signIn()
    await (kind === 'orders' ? placeOrder() : moveClock())
    if (end) await expire(app.clients[0]!)
    const answer = async (attempt: number, response: Response) => {
      answers[attempt]!.release(response)
      await settle()
    }
    return { ...app, answer, sent: () => app.to(`POST /paper/${kind}`) }
  }

  test.each<[string, () => Response, RegExp, boolean]>([
    ['a 201', () => json(receipt, 201), /ord_008/, true],
    ['a 409', () => refuse(409, 'PREVIEW_STALE'), /The preview is out of date/, true],
    ['a 401', () => refuse(401, 'UNAUTHENTICATED'), /The order was not placed/, true],
    ['a 500', () => refuse(500, 'INTERNAL'), /The outcome is unknown/, false],
  ])('warns at the login, and shows %s after signing in again under the same name', async (_, reply, text, certain) => {
    const { answer, sent } = await endDuring()
    expect(screen.getByText(MAY)).toBeVisible()
    // No user, instrument or amount, because anybody may be looking at the login.
    expect(screen.getByRole('main')).not.toHaveTextContent(/demo-learner|ABC|100|₹|ord_|pv_/i)
    expect(sent()[0]!.aborted()).toBe(false)
    await answer(0, reply())
    expect(screen.getByText(certain ? ARRIVED : MAY)).toBeVisible()
    // The server ignores case and outer spaces in a login name.
    await signIn(' Demo-Learner ')
    expect(await screen.findByRole('region', { name: 'Preview' })).toHaveTextContent(text)
    await settle()
    expect(sent()).toHaveLength(1)
  })

  test('the order that meets the 401 itself is explained after signing in again', async () => {
    const { show, to } = setup({ 'POST /paper/orders': () => refuse(401, 'UNAUTHENTICATED') })
    show(screenFor)
    await signIn()
    await placeOrder()
    expect(await screen.findByText('The server no longer accepts your sign-in')).toBeVisible()
    expect(screen.getByText(ARRIVED)).toBeVisible()
    await signIn()
    expect(await screen.findByText('The order was not placed')).toBeVisible()
    expect(to('POST /paper/orders')).toHaveLength(1)
  })

  test('an unknown order is settled with the same key and a new token', async () => {
    const { answer, sent } = await endDuring()
    await answer(0, refuse(503, 'UNAVAILABLE'))
    await signIn()
    await user.click(await screen.findByRole('button', { name: 'Send the same confirmation again' }))
    await answer(1, json(receipt, 201))
    expect(screen.getByRole('region', { name: 'Receipt' })).toHaveTextContent('ord_008')
    const [first, second] = sent()
    expect([second!.key, second!.body]).toEqual([first!.key, first!.body])
    expect([first!.bearer, second!.bearer]).toEqual(['Bearer synthetic-token-canary-1', 'Bearer synthetic-token-canary-2'])
  })

  test('another name sees none of it, and the first name still has it later', async () => {
    const { answer } = await endDuring()
    await signIn('someone-else')
    await screen.findByText('acct_demo, revision 7')
    await answer(0, json(receipt, 201))
    expect(screen.getByText('No order has been checked')).toBeVisible()
    expect(document.body).not.toHaveTextContent('ord_008')
    await user.click(button('Sign out'))
    await loginShown()
    expect(screen.queryByText(MAY)).toBeNull()
    expect(screen.queryByText(ARRIVED)).toBeNull()
    await signIn()
    expect(await screen.findByRole('region', { name: 'Receipt' })).toHaveTextContent('ord_008')
  })

  const kinds = [
    { kind: 'orders', summary: /Buy 100 ABC/, done: () => json(receipt, 201), result: 'Receipt', shown: 'ord_008', may: MAY },
    { kind: 'advance', summary: /Move the replay clock/, done: () => json(advanced), result: 'Clock result', shown: 'trd_011', may: 'The replay clock may have been moved.' },
  ] as const
  const AGAIN = 'Send the same confirmation again'

  test.each(kinds)('$kind: after expiry the same user, another user, then the first user again', async ({ kind, done, result, shown, may }) => {
    const { answer, sent, clients } = await endDuring(kind)
    expect(screen.getByText(may)).toBeVisible()
    await signIn(' Demo-Learner')
    expect(await screen.findByText('The outcome is unknown')).toBeVisible()
    await expire(clients[0]!)
    await signIn('someone-else')
    await screen.findByText('acct_demo, revision 7')
    expect(screen.queryByText('The outcome is unknown')).toBeNull()
    expect(document.body).not.toHaveTextContent(/Buy 100 ABC|Move the replay clock to/)
    await user.click(button('Sign out'))
    await loginShown()
    await signIn()
    await user.click(await screen.findByRole('button', { name: AGAIN }))
    await answer(1, done())
    expect(screen.getByRole('region', { name: result })).toHaveTextContent(shown)
    const [first, second] = sent()
    expect([second!.key, second!.body]).toEqual([first!.key, first!.body])
    expect(clients).toHaveLength(2)
  })

  test.each(kinds)('$kind: signing out asks first, and going back keeps everything', async ({ kind, summary, done, result, shown }) => {
    const { answer, sent } = await endDuring(kind, false)
    await user.click(button('Sign out'))
    const dialog = signOutDialog()
    expect(dialog.getByText('This command may have been carried out:')).toBeVisible()
    expect(dialog.getByRole('listitem')).toHaveTextContent(summary)
    expect(dialog.getByText(/its answer will no longer be available here/)).toBeVisible()
    await user.click(dialog.getByRole('button', { name: 'Go back' }))
    expect(screen.queryByRole('dialog')).toBeNull()
    await answer(0, refuse(500, 'INTERNAL'))
    await user.click(button(AGAIN))
    await answer(1, done())
    expect(screen.getByRole('region', { name: result })).toHaveTextContent(shown)
    expect(new Set(sent().map(({ key }) => key)).size).toBe(1)
  })

  test.each(kinds)('$kind: after the reader agreed, the command is gone and its late answer is shown to nobody', async ({ kind, done, shown }) => {
    const { answer, sent, clients } = await endDuring(kind, false)
    await user.click(button('Sign out'))
    await user.click(signOutDialog().getByRole('button', { name: 'Sign out' }))
    expect(await screen.findByText('You are signed out')).toBeVisible()
    expect(document.body).not.toHaveTextContent(/may have been|same login name/)
    await signIn()
    await screen.findByText('acct_demo, revision 7')
    expect(clients).toHaveLength(2)
    expect(screen.queryByText('The outcome is unknown')).toBeNull()
    await answer(0, done())
    expect(document.body).not.toHaveTextContent(shown)
    expect(sent()).toHaveLength(1)
  })

  test('an answer that arrives during the question is not dropped', async () => {
    const { answer } = await endDuring('orders', false)
    await user.click(button('Sign out'))
    await answer(0, json(receipt, 201))
    expect(signOutDialog().getByText('The answer has arrived. Go back to see it.')).toBeVisible()
    await user.click(signOutDialog().getByRole('button', { name: 'Sign out' }))
    await loginShown()
    await signIn()
    expect(await screen.findByRole('region', { name: 'Receipt' })).toHaveTextContent('ord_008')
  })

  test('signing out without an open command asks nothing', async () => {
    const { show } = setup()
    show()
    await signIn()
    await user.click(await screen.findByRole('button', { name: 'Sign out' }))
    expect(screen.queryByRole('dialog')).toBeNull()
    await loginShown()
  })

  test('two commands that the reader went past: the same user sees both, another none, and signing out counts them', async () => {
    const { show, clients } = setup({ 'POST /paper/orders': conflict, 'POST /paper/advance': conflict })
    const CONTINUE = 'I have checked the account, continue'
    show(screenFor)
    await signIn()
    await placeOrder()
    await user.click(await screen.findByRole('button', { name: CONTINUE }))
    await moveClock()
    await user.click(await screen.findByRole('button', { name: CONTINUE }))
    await expire(clients[0]!)
    expect(screen.getByText(MAY)).toBeVisible()
    expect(screen.getByText('The replay clock may have been moved.')).toBeVisible()
    await signIn('someone-else')
    await screen.findByText('acct_demo, revision 7')
    expect(screen.queryByText(/earlier command/i)).toBeNull()
    await user.click(button('Sign out'))
    await loginShown()
    await signIn()
    expect(await screen.findByText('2 earlier commands may have gone through')).toBeVisible()
    await user.click(button('Sign out'))
    expect(signOutDialog().getByText('These 2 commands may have been carried out:')).toBeVisible()
    expect(signOutDialog().getAllByRole('listitem')).toHaveLength(2)
  })

  test('an old screen of the first user can neither use the token of the second nor end their sign-in', async () => {
    const { answer, sent, clients, calls } = await endDuring()
    await answer(0, refuse(500, 'INTERNAL'))
    await signIn('someone-else')
    await screen.findByText('acct_demo, revision 7')
    const old = render(<PaperTrading client={clients[0]!} />)
    const before = calls.length
    await user.click(within(old.container).getByRole('button', { name: AGAIN }))
    await settle()
    expect(calls).toHaveLength(before)
    expect(sent()).toHaveLength(1)
    expect(calls.filter(({ bearer }) => bearer === 'Bearer synthetic-token-canary-2').every(({ route }) => route.startsWith('GET /'))).toBe(true)
    expect(within(old.container).getByText('The outcome is unknown')).toBeVisible()
    expect(screen.queryByLabelText('Password')).toBeNull()
  })

  test('a clock move is announced in its own words', async () => {
    const { answer } = await endDuring('advance')
    expect(screen.getByText('The replay clock may have been moved.')).toBeVisible()
    await answer(0, json(advanced))
    expect(screen.getByText('The answer to your move of the replay clock has arrived.')).toBeVisible()
    await signIn()
    expect(await screen.findByRole('region', { name: 'Clock result' })).toHaveTextContent('trd_011')
  })

  test('rules are announced in their own words', async () => {
    const answer = later()
    const { show, clients } = setup({ 'POST /rules': () => answer.response })
    show((client) => <RuleEditor client={client} />)
    await signIn()
    await screen.findByText('acct_demo, revision 7')
    for (const [label, value] of [
      ['Largest planned risk per trade (₹)', '1000.00'], ['Largest projected loss per day (₹)', '3000.00'], ['Most entries per day', '5'],
      ['Largest exposure (%)', '25.00'], ['Earliest entry time (IST)', '09:30'], ['Takes effect at (IST)', '2026-12-16T09:15:00'], ['Newest stored version', '1'],
    ] as const) await user.type(screen.getByLabelText(label), value)
    await user.selectOptions(screen.getByLabelText('Price must be above the 20-bar average'), 'yes')
    await user.click(button('Review the rules'))
    await user.click(button('Save the rules'))
    await user.click(button('Sign out'))
    expect(signOutDialog().getByRole('listitem')).toHaveTextContent('Save rules that take effect at 16 Dec 2026, 09:15:00 IST')
    await user.click(signOutDialog().getByRole('button', { name: 'Go back' }))
    await expire(clients[0]!)
    expect(await screen.findByText('The rules you confirmed may have been saved.')).toBeVisible()
    expect(clients).toHaveLength(1)
    await signIn()
    expect(await screen.findByText('These rules may have been saved')).toBeVisible()
    await act(async () => answer.release(refuse(500, 'INTERNAL')))
  })
})

test('token and password stay in memory through success and every failure', async () => {
  const printed = (['log', 'info', 'warn', 'error', 'debug'] as const).map((name) => vi.spyOn(console, name).mockImplementation(() => {}))
  const beacon = vi.fn()
  vi.stubGlobal('navigator', Object.assign(Object.create(navigator), { sendBeacon: beacon }))
  const replies = [
    () => refuse(401, 'UNAUTHENTICATED'), () => refuse(403, 'FORBIDDEN'), () => refuse(422, 'VALIDATION_ERROR', 'Check.', { fields: [{ path: 'password', code: 'invalid' }] }),
    () => refuse(429, 'RATE_LIMITED'), () => refuse(503, 'UNAVAILABLE'), () => Promise.reject(new TypeError(`failed ${PASSWORD}`)),
    () => json({ access_token: 'synthetic-token-canary bad', token_type: 'Bearer', expires_in: 900 }),
    () => json(token('synthetic-token-canary')),
  ]
  const { show, calls, clients, session } = setup({
    'POST /auth/token': () => replies.shift()!(),
    'GET /trades': () => Promise.reject(new TypeError('failed synthetic-token-canary')),
  })
  const { container } = show((client) => <PaperTrading client={client} />)
  const clean = (more: unknown = '') => {
    const places = [
      window.location.href, document.title, document.cookie, container.innerHTML, JSON.stringify({ ...window.localStorage }),
      JSON.stringify({ ...window.sessionStorage }), JSON.stringify(window.history.state), JSON.stringify(session.getState().ended?.reason), String(more), JSON.stringify(more),
    ].join('\n')
    expect(places).not.toMatch(/synthetic-(token|password)-canary/)
  }
  while (replies.length) {
    await signIn()
    await settle()
    clean()
  }
  await screen.findByText('acct_demo, revision 7')
  const error = await clients[0]!.request('listTrades').catch((reason: unknown) => reason)
  clean(error)
  clean((error as Error).stack)
  clean(Object.keys(clients[0]!))
  expect(calls.every(({ url }) => !url.includes('canary'))).toBe(true)
  expect(calls.filter(({ body }) => body.includes(PASSWORD)).every(({ route }) => route === 'POST /auth/token')).toBe(true)
  expect(JSON.stringify(printed.flatMap(({ mock }) => mock.calls))).not.toContain('canary')
  expect(beacon).not.toHaveBeenCalled()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
}, 30_000)

test('hostile server text is shown as text', async () => {
  const { show } = setup({ 'POST /auth/token': () => refuse(503, 'UNAVAILABLE', '<img src=x onerror=alert(1)>') })
  const { container } = show()
  await signIn()
  expect(await within(container).findByText('<img src=x onerror=alert(1)>')).toBeVisible()
  expect(container.querySelector('img, [onerror]')).toBeNull()
})
