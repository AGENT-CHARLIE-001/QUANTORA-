import { useEffect, useState } from 'react'
import type { Schemas } from '../api/operations'
import { count, timeText } from '../dashboard/format'
import { button, Facts, Modal } from '../dashboard/parts'
import { StatePanel } from '../shell/StatePanel'
import type { PaperCommand, PaperOutcome } from './commands'
import { codeText, instantInIndia, TextField } from './Field'
import { Outcome } from './Outcome'
import { primary } from './Preview'

type Move = Schemas['Advance'] & { from: string }

/** Moves the replay clock forward after an explicit confirmation. The server decides whether it can. */
export function ReplayClock({
  portfolio, outcome, waiting, onConfirm, onRepeat, onRelease, onRefresh,
}: {
  portfolio: Schemas['Portfolio'] | null
  /** The outcome of a clock move only. */
  outcome: PaperOutcome | null
  /** The command that has to be settled first. */
  waiting: PaperCommand | null
  onConfirm: (command: PaperCommand) => void
  onRepeat: () => void
  onRelease: () => void
  onRefresh: () => void
}) {
  const [to, setTo] = useState('')
  /** The reader's own problem with the input, or null while the server's answer still applies to it. */
  const [problem, setProblem] = useState<string | null>(null)
  const [move, setMove] = useState<Move | null>(null)
  const refused = outcome?.phase === 'refused' && outcome.failure.kind === 'api' ? outcome.failure.fields : []
  const issue = refused.find(({ path }) => path === 'to')
  const error = problem ?? (issue && codeText(issue.code))
  useEffect(() => {
    if (outcome?.phase === 'done') setTo('')
  }, [outcome])

  return (
    <section aria-label="Replay clock" className="space-y-3">
      <h2 className="text-xl font-semibold">Replay clock</h2>
      {waiting?.kind === 'order' && <Waiting command={waiting} blocked="The clock waits" />}
      <fieldset disabled={waiting !== null} className="min-w-0 border border-rule bg-white p-4">
        <legend className="sr-only">Move the replay clock</legend>
        <form
          noValidate
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault()
            if (!portfolio) return
            setProblem(to ? '' : 'Enter a date and a time.')
            if (to) setMove({ from: portfolio.replay_at, expected_revision: portfolio.account_revision, to: instantInIndia(to) })
            else (event.currentTarget.elements.namedItem('to') as HTMLElement).focus()
          }}
        >
          <p>Now {portfolio ? <strong>{timeText(portfolio.replay_at)}</strong> : 'unavailable'}. The clock only moves forward, and only in this simulation.</p>
          <div className="max-w-xs">
            <TextField
              name="to"
              label="New date and time (IST)"
              type="datetime-local"
              value={to}
              error={error}
              hint="Later than the time above."
              onChange={(value) => {
                setProblem('')
                setTo(value)
              }}
            />
          </div>
          <button type="submit" className={primary} disabled={!portfolio}>Review the move</button>
        </form>
      </fieldset>
      {outcome && <Outcome outcome={outcome} onRepeat={onRepeat} onRelease={onRelease} onRefresh={onRefresh} />}
      {move && (
        <Modal
          label="Confirm the clock move"
          onClose={() => setMove(null)}
          className="m-auto max-h-[90dvh] w-[calc(100%-2rem)] max-w-lg border border-muted bg-white p-0"
        >
          <div className="space-y-4 p-5">
            <p className="inline-block bg-simulated px-2 py-1 font-bold">Simulated</p>
            <h2 className="text-xl font-semibold">Confirm the clock move</h2>
            <Facts items={[['From', timeText(move.from)], ['To', timeText(move.to)], ['Account revision', count(move.expected_revision)]]} />
            <p className="text-muted">
              This cannot be undone. Intraday positions are closed at the end of each session that the clock passes. A
              position without a usable price stays open as unresolved. Checked orders have to be checked again.
            </p>
            <div className="flex flex-wrap gap-3">
              <button type="button" className={button} onClick={() => setMove(null)}>Go back</button>
              <button
                type="button"
                className={primary}
                onClick={() => {
                  setMove(null)
                  setProblem(null)
                  const { from: _, ...body } = move
                  onConfirm({ kind: 'advance', summary: `Move the replay clock to ${timeText(move.to)}`, body })
                }}
              >
                Move the clock
              </button>
            </div>
          </div>
        </Modal>
      )}
    </section>
  )
}

/** Says why a form is locked, and where the reader can settle it. */
export function Waiting({ command, blocked }: { command: PaperCommand; blocked: string }) {
  const place = command.kind === 'order' ? 'Preview and confirmation' : 'Replay clock'
  return (
    <StatePanel kind="partial" title={`Waiting for: ${command.summary}`}>
      {blocked} until the outcome of this command is known. Under “{place}” you can see it, send the same confirmation again
      if no answer came, or refresh the account.
    </StatePanel>
  )
}
