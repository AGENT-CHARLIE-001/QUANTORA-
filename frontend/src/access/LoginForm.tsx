import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import type { Failure } from '../api/errors'
import { FailureNotice, input } from '../dashboard/parts'
import { toFailure } from '../dashboard/useRequest'
import { paper } from '../paper/commands'
import { primary } from '../paper/Preview'
import { ruleSaves } from '../rules/saving'
import { SimulationBanner } from '../shell/SimulationBanner'
import { StatePanel } from '../shell/StatePanel'
import { unsettledFor } from './session'
import type { Ended, Session, Unsettled } from './session'

const REASONS: Record<Ended['reason'], string> = {
  expired: 'Your sign-in has expired',
  refused: 'The server no longer accepts your sign-in',
  left: 'You are signed out',
}
// No details, because someone else may be reading this screen.
const COMMANDS: Record<Unsettled, { may: string; answered: string }> = {
  order: { may: 'An order you confirmed may have been placed.', answered: 'The answer to an order you confirmed has arrived.' },
  advance: { may: 'The replay clock may have been moved.', answered: 'The answer to your move of the replay clock has arrived.' },
  rules: { may: 'The rules you confirmed may have been saved.', answered: 'The answer about the rules you confirmed has arrived.' },
}

export function LoginForm({ session, ended }: { session: Session; ended: Ended | null }) {
  const [state, setState] = useState<{ sending: boolean; failure: Failure | null; waitUntil: number }>({ sending: false, failure: null, waitUntil: 0 })
  // The same value without waiting for a render, which is too late for the second click of a double click.
  const sending = useRef(false)
  const message = useRef<HTMLDivElement>(null)
  const { failure } = state
  useEffect(() => {
    if (failure || ended) message.current?.focus()
  }, [failure, ended])
  useEffect(() => {
    document.title = 'Sign in | QUANTORA'
  }, [])
  const seconds = useSecondsUntil(state.waitUntil)

  async function signIn(form: HTMLFormElement) {
    if (sending.current || seconds > 0) return
    const data = new FormData(form)
    const password = form.elements.namedItem('password') as HTMLInputElement
    sending.current = true
    setState({ sending: true, failure: null, waitUntil: 0 })
    try {
      await session.signIn(String(data.get('login')), String(data.get('password')))
    } catch (error) {
      const failure = toFailure(error)
      const wait = failure.kind === 'api' && failure.status === 429 ? (failure.retryAfterSeconds ?? 0) : 0
      setState({ sending: false, failure, waitUntil: performance.now() + wait * 1000 })
    } finally {
      sending.current = false
      password.value = ''
    }
  }

  return (
    <div className="flex min-h-dvh flex-col">
      <SimulationBanner />
      <main className="mx-auto w-full max-w-md space-y-6 px-4 py-10">
        <div>
          <p className="text-lg font-bold tracking-wide">QUANTORA</p>
          <h1 className="mt-2 text-3xl font-semibold">Sign in</h1>
        </div>
        <div ref={message} tabIndex={-1} className="space-y-3">
          {ended && <EndedNotice ended={ended} />}
          {failure && <LoginFailure failure={failure} />}
        </div>
        {/* post, so that a browser can never put the password in the address. */}
        <form
          method="post"
          aria-label="Sign in"
          onSubmit={(event) => {
            event.preventDefault()
            void signIn(event.currentTarget)
          }}
        >
          <fieldset disabled={state.sending} className="min-w-0 space-y-4 border border-rule bg-white p-5">
            <legend className="sr-only">Your sign-in</legend>
            <label className="block text-sm">
              Login name
              <input name="login" required autoComplete="username" autoCapitalize="none" spellCheck={false} className={input} />
            </label>
            <label className="block text-sm">
              Password
              <input name="password" type="password" required autoComplete="current-password" className={input} />
            </label>
            <button type="submit" className={primary} disabled={seconds > 0}>{state.sending ? 'Signing in' : 'Sign in'}</button>
            {seconds > 0 && <p>{`You can try again in ${seconds} ${seconds === 1 ? 'second' : 'seconds'}.`}</p>}
            <p className="text-sm text-muted">You stay signed in only while this page is open. Reloading it signs you out.</p>
          </fieldset>
        </form>
        {state.sending && <StatePanel kind="loading" title="Signing in" />}
      </main>
    </div>
  )
}

function LoginFailure({ failure }: { failure: Failure }) {
  const status = failure.kind === 'api' ? failure.status : 0
  if (failure.kind === 'api' && status === 401) {
    return (
      <StatePanel kind="denied" title="The login name or the password is not correct">
        <p className="text-sm">Trace ID {failure.traceId}</p>
      </StatePanel>
    )
  }
  const title =
    failure.kind === 'configuration' ? 'The application is not set up' : status === 429 ? 'Too many attempts' : 'You could not be signed in'
  return (
    <FailureNotice failure={failure} title={title}>
      {status === 429 && <p>Wait before you try again.</p>}
      {(status >= 500 || failure.kind === 'network' || failure.kind === 'timeout') && <p>This says nothing about your password. Try again.</p>}
    </FailureNotice>
  )
}

function EndedNotice({ ended: { reason, client, unsettled } }: { ended: Ended }) {
  const open = useSyncExternalStore(
    (watcher) => {
      const stops = [paper.subscribe(watcher), ruleSaves.subscribe(watcher)]
      return () => stops.forEach((stop) => stop())
    },
    () => unsettledFor(client).join(),
  ).split(',')
  return (
    <>
      <StatePanel kind={reason === 'left' ? 'empty' : 'denied'} title={REASONS[reason]}>
        {reason !== 'left' && <p>Sign in again to continue.</p>}
        <p>Anything you typed but did not send is lost.</p>
      </StatePanel>
      {unsettled.map((kind) => (
        <StatePanel key={kind} kind="partial" title={open.includes(kind) ? COMMANDS[kind].may : COMMANDS[kind].answered}>
          Sign in with the same login name to see the answer. Do not reload this page, or the answer is lost.
        </StatePanel>
      ))}
    </>
  )
}

function useSecondsUntil(until: number) {
  const [, setTick] = useState(0)
  const seconds = Math.max(0, Math.ceil((until - performance.now()) / 1000))
  const waiting = seconds > 0
  useEffect(() => {
    if (!waiting) return
    const timer = setInterval(() => setTick((before) => before + 1), 1000)
    return () => clearInterval(timer)
  }, [waiting])
  return seconds
}
