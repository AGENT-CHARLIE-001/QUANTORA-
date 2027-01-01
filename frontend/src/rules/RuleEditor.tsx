import { useEffect, useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { validate } from '../api/client'
import type { Client } from '../api/client'
import type { Schemas } from '../api/operations'
import { count, inr, percent, timeText } from '../dashboard/format'
import { AccountStatus, button, Facts, FailureNotice, input, Modal } from '../dashboard/parts'
import { useRequest } from '../dashboard/useRequest'
import { codeText, ErrorText, instantInIndia, TextField } from '../paper/Field'
import { primary } from '../paper/Preview'
import type { Outcome } from '../paper/useConfirmation'
import { StatePanel } from '../shell/StatePanel'
import { ruleSaves, savedVersion } from './saving'

type Command = Schemas['RuleCommand']

const AMOUNT = 'Enter a positive amount with at most six decimals, without commas.'
const WHOLE = 'Enter a whole number, 1 or more, without commas.'
const REVIEW_ONLY = 'Checked when trades are reviewed. It does not stop a paper order yet.'
/** The names are the paths that the server uses for its field errors. */
const FIELDS = {
  'config.max_risk': { label: 'Largest planned risk per trade (₹)', inputMode: 'decimal', problem: AMOUNT },
  'config.max_projected_daily_loss': { label: 'Largest projected loss per day (₹)', inputMode: 'decimal', problem: AMOUNT },
  'config.max_entries': { label: 'Most entries per day', inputMode: 'numeric', problem: WHOLE },
  'config.max_exposure_pct': { label: 'Largest exposure (%)', inputMode: 'decimal', problem: 'Enter a percentage above 0 and up to 100, with at most six decimals.' },
  'config.earliest_entry_ist': { label: 'Earliest entry time (IST)', type: 'time', problem: 'Enter a time.', hint: REVIEW_ONLY },
  'config.require_above_sma20': { label: 'Price must be above the 20-bar average', problem: 'Choose yes or no.', hint: REVIEW_ONLY },
  effective_at: { label: 'Takes effect at (IST)', type: 'datetime-local', problem: 'Enter a date and a time.' },
  expected_version: { label: 'Newest stored version', inputMode: 'numeric', problem: WHOLE },
} as const
type Name = keyof typeof FIELDS
const NAMES = Object.keys(FIELDS) as Name[]
const EMPTY = Object.fromEntries(NAMES.map((name) => [name, ''])) as Record<Name, string>

/** Text becomes a number only where the contract has a count, and only when it is a plain whole number. */
const whole = (text: string) => (/^[1-9]\d*$/.test(text) ? Number(text) : Number.NaN)

function toCommand(values: Record<Name, string>): Command {
  return {
    expected_version: whole(values.expected_version),
    effective_at: instantInIndia(values.effective_at),
    config: {
      max_risk: values['config.max_risk'],
      max_projected_daily_loss: values['config.max_projected_daily_loss'],
      max_entries: whole(values['config.max_entries']),
      max_exposure_pct: values['config.max_exposure_pct'],
      earliest_entry_ist: values['config.earliest_entry_ist'],
      require_above_sma20: values['config.require_above_sma20'] === 'yes',
    },
  }
}

/** Satisfies every form rule, so that one value at a time can be tried in it. Never sent. */
const FILLER = toCommand({
  'config.max_risk': '1', 'config.max_projected_daily_loss': '1', 'config.max_entries': '1', 'config.max_exposure_pct': '1',
  'config.earliest_entry_ist': '00:00', 'config.require_above_sma20': 'no', effective_at: '2000-01-01T00:00:00', expected_version: '1',
})

/** Checks the form of each value only. Whether the rules are acceptable is for the server to say. */
function problemsIn(values: Record<Name, string>) {
  const { config, ...rest } = toCommand(values)
  const accepted = (name: Name) => {
    const key = name.replace('config.', '')
    const candidate = name === key
      ? { ...FILLER, [key]: rest[key as keyof typeof rest] }
      : { ...FILLER, config: { ...FILLER.config, [key]: config[key as keyof typeof config] } }
    return values[name] !== '' && validate('RuleCommand', candidate) === null
  }
  return Object.fromEntries(NAMES.filter((name) => !accepted(name)).map((name) => [name, FIELDS[name].problem])) as Partial<Record<Name, string>>
}

/** Writes a complete new rule version. Stored rules cannot be read in this contract, and the screen says so. */
export function RuleEditor({ client }: { client: Client }) {
  const [version, setVersion] = useState(0)
  const refresh = () => setVersion((before) => before + 1)
  const account = useRequest(
    useMemo(() => (signal: AbortSignal) => client.request('getPortfolio', { signal }), [client, version]),
  )
  const [values, setValues] = useState(() => ({ ...EMPTY, expected_version: String(savedVersion.get(client) ?? '') }))
  const [problems, setProblems] = useState<Partial<Record<Name, string>>>({})
  const [review, setReview] = useState<Command | null>(null)
  const form = useRef<HTMLFormElement>(null)

  const { outcome, released, confirm, release, clear } = ruleSaves.useConfirmation(client, (saved) => {
    setValues((before) => ({ ...before, expected_version: String(saved.version), effective_at: '' }))
    refresh()
  })
  const sending = outcome?.phase === 'sending'

  const focusFirst = (found: Partial<Record<Name, string>>) => {
    const first = NAMES.find((name) => found[name])
    if (first) (form.current?.elements.namedItem(first) as HTMLElement | null)?.focus()
  }
  // The server's answer about the fields arrives when the form is open again.
  useEffect(() => {
    if (outcome?.phase !== 'refused') return
    const found = refusedFields(outcome.failure)
    setProblems(found)
    focusFirst(found)
  }, [outcome])

  const field = (name: Name) => ({
    name,
    label: FIELDS[name].label,
    value: values[name],
    error: problems[name],
    onChange: (value: string) => {
      setValues((before) => ({ ...before, [name]: value }))
      setProblems((before) => ({ ...before, [name]: undefined }))
    },
  })
  const text = (name: Exclude<Name, 'config.require_above_sma20'>, hint?: string) => (
    <TextField {...{ type: 'text', hint, ...FIELDS[name], ...field(name) }} />
  )

  return (
    <div className="@container space-y-8">
      <AccountStatus account={account} onRefresh={refresh} />
      {account.state === 'failed' && <FailureNotice failure={account.failure} title="The replay clock cannot be shown" />}
      <StatePanel kind="unavailable" title="Your stored rules cannot be shown yet">
        The server can save rules but has no way to read them back. Enter the complete set. It replaces the stored rules
        from the time you choose. Earlier trades keep the rules that applied to them.
      </StatePanel>
      {outcome && <Result outcome={outcome} takesFocus />}
      <EarlierSaves outcomes={released} />
      <section aria-label="New rules" className="space-y-3">
        <h2 className="text-xl font-semibold">New rules</h2>
        <form
          ref={form}
          noValidate
          onSubmit={(event) => {
            event.preventDefault()
            const found = problemsIn(values)
            setProblems(found)
            if (Object.keys(found).length) return focusFirst(found)
            clear()
            setReview(toCommand(values))
          }}
        >
          <fieldset disabled={sending} className="min-w-0 space-y-6 border border-rule bg-white p-4">
            <legend className="sr-only">Complete rule set</legend>
            <div className="grid gap-4 @lg:grid-cols-2">
              {text('config.max_risk')}
              {text('config.max_projected_daily_loss')}
              {text('config.max_entries')}
              {text('config.max_exposure_pct')}
              {text('config.earliest_entry_ist')}
              <YesNo {...field('config.require_above_sma20')} hint={REVIEW_ONLY} />
            </div>
            <div className="grid gap-4 border-t border-rule pt-4 @lg:grid-cols-2">
              {text(
                'effective_at',
                'Later than the replay clock and than the start of the newest stored version. A saved version that starts in the future can only be followed by a later one.',
              )}
              {text(
                'expected_version',
                'Stored rules cannot be shown yet, so enter the number yourself. After you save here, it is filled in from the answer.',
              )}
            </div>
            <button type="submit" className={primary}>Review the rules</button>
            <p className="text-sm text-muted">Reviewing saves nothing. You confirm the whole set in a second step.</p>
          </fieldset>
        </form>
      </section>
      {review && (
        <ReviewDialog
          command={review}
          onBack={() => setReview(null)}
          onSave={() => {
            setReview(null)
            // An uncertain earlier save cannot be repeated. Its warning stays while the new one is sent.
            release()
            confirm(review)
          }}
        />
      )}
    </div>
  )
}

function refusedFields(failure: (Outcome<Command, never> & { phase: 'refused' })['failure']): Partial<Record<Name, string>> {
  if (failure.kind !== 'api') return {}
  if (failure.status === 409) return { expected_version: 'This number does not match the newest stored version.' }
  return Object.fromEntries(failure.fields.filter(({ path }) => path in FIELDS).map(({ path, code }) => [path, codeText(code)]))
}

function YesNo({ name, label, value, error, hint, onChange }: {
  name: string; label: string; value: string; error: string | undefined; hint: string; onChange: (value: string) => void
}) {
  return (
    <div className="text-sm">
      <label htmlFor="rule-sma20">{label}</label>
      <select
        id="rule-sma20"
        name={name}
        value={value}
        aria-invalid={error ? true : undefined}
        aria-describedby={`rule-sma20-hint${error ? ' rule-sma20-error' : ''}`}
        className={input}
        onChange={({ target }) => onChange(target.value)}
      >
        <option value="" disabled>Choose</option>
        <option value="yes">Yes</option>
        <option value="no">No</option>
      </select>
      <span id="rule-sma20-hint" className="mt-1 block text-muted">{hint}</span>
      {error && <ErrorText id="rule-sma20-error">{error}</ErrorText>}
    </div>
  )
}

function ReviewDialog({ command: { config, effective_at, expected_version }, onBack, onSave }: { command: Command; onBack: () => void; onSave: () => void }) {
  const reviewOnly = (value: string): ReactNode => <>{value}<span className="block text-sm font-normal text-muted">{REVIEW_ONLY}</span></>
  return (
    <Modal
      label="Confirm the new rules"
      onClose={onBack}
      className="m-auto max-h-[90dvh] w-[calc(100%-2rem)] max-w-lg border border-muted bg-white p-0"
    >
      <div className="space-y-4 p-5">
        <h2 className="text-xl font-semibold">Confirm the new rules</h2>
        <Facts
          items={[
            [FIELDS['config.max_risk'].label, inr(config.max_risk)],
            [FIELDS['config.max_projected_daily_loss'].label, inr(config.max_projected_daily_loss)],
            [FIELDS['config.max_entries'].label, count(config.max_entries)],
            [FIELDS['config.max_exposure_pct'].label, percent(config.max_exposure_pct)],
            [FIELDS['config.earliest_entry_ist'].label, reviewOnly(config.earliest_entry_ist)],
            [FIELDS['config.require_above_sma20'].label, reviewOnly(config.require_above_sma20 ? 'Yes' : 'No')],
            ['Takes effect', timeText(effective_at)],
            ['Follows version', count(expected_version)],
          ]}
        />
        <p className="text-muted">A saved version cannot be changed or deleted. A later version can replace it.</p>
        <div className="flex flex-wrap gap-3">
          <button type="button" className={button} onClick={onBack}>Go back</button>
          <button type="button" className={primary} onClick={onSave}>Save the rules</button>
        </div>
      </div>
    </Modal>
  )
}

/** Saves without a certain answer that the reader went past: one line each, or the answer when it still arrived. */
function EarlierSaves({ outcomes }: { outcomes: readonly Outcome<Command, Schemas['RuleVersion']>[] }) {
  const open = outcomes.filter(({ phase }) => phase === 'unknown')
  return (
    <>
      {outcomes.map((outcome) => outcome.phase !== 'unknown' && <Result key={outcome.confirmation.key} outcome={outcome} />)}
      {open.length > 0 && (
        <StatePanel kind="partial" title="Earlier rules may have been saved">
          <ul aria-label="Earlier rules" className="list-disc pl-5">
            {open.map(({ confirmation: { key, command } }) => (
              <li key={key}>Rules that take effect at {timeText(command.effective_at)}, after version {count(command.expected_version)}</li>
            ))}
          </ul>
          <p className="mt-1">This reminder is shown until your next rules are saved. That answer is about the new rules only.</p>
        </StatePanel>
      )}
    </>
  )
}

/** What happened to a save. The editor moves the focus on to the field when the server names one. */
function Result({ outcome, takesFocus = false }: { outcome: Outcome<Command, Schemas['RuleVersion']>; takesFocus?: boolean }) {
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (takesFocus) box.current?.focus()
  }, [outcome.phase, takesFocus])
  return <div ref={box} tabIndex={-1} className="space-y-3">{content(outcome)}</div>
}

function content(outcome: Outcome<Command, Schemas['RuleVersion']>) {
  const { command } = outcome.confirmation
  switch (outcome.phase) {
    case 'sending':
      return <StatePanel kind="loading" title="Saving the rules">Do not close or reload the page before the answer arrives.</StatePanel>
    case 'done':
      return (
        <section aria-label="Saved rules" className="space-y-3 border border-rule bg-white p-4">
          <h3 className="text-lg font-semibold">The rules are saved</h3>
          <Facts
            items={[
              ['Version', count(outcome.receipt.version)],
              ['Takes effect', timeText(outcome.receipt.effective_at)],
              ['Rule ID', <span className="break-all">{outcome.receipt.rule_id}</span>],
            ]}
          />
        </section>
      )
    case 'refused': {
      const { failure } = outcome
      const stale = failure.kind === 'api' && failure.status === 409
      return (
        <FailureNotice failure={failure} title="The rules were not saved">
          {stale && <p>The number you entered does not match the newest stored version.</p>}
        </FailureNotice>
      )
    }
    case 'unknown':
      return (
        <>
          <StatePanel kind="partial" title="These rules may have been saved">
            <p>The rules that take effect at {timeText(command.effective_at)} may or may not have been saved. Nothing is sent again by itself.</p>
            <p className="mt-1">
              You can review and confirm them again with the same number. If they were saved, the server refuses that number and
              does not save them twice.
            </p>
          </StatePanel>
          {outcome.failure && <FailureNotice failure={outcome.failure} title="There was no certain answer" />}
        </>
      )
  }
}
