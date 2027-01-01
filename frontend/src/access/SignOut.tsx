import { useState, useSyncExternalStore } from 'react'
import { timeText } from '../dashboard/format'
import { button, Modal } from '../dashboard/parts'
import { paper } from '../paper/commands'
import { primary } from '../paper/Preview'
import { ruleSaves } from '../rules/saving'
import type { Session } from './session'

/** The sign-out button. It asks first when a command has no certain answer, because signing out drops it. */
export function SignOut({ session, className = button }: { session: Session; className?: string }) {
  const [asking, setAsking] = useState(false)
  const { signedIn } = useSyncExternalStore(session.subscribe, session.getState)
  if (!signedIn) return null
  const { client } = signedIn
  const open = () => [
    ...paper.unsettled(client).map(({ summary }) => summary),
    ...ruleSaves.unsettled(client).map(({ effective_at }) => `Save rules that take effect at ${timeText(effective_at)}`),
  ]
  return (
    <>
      <button type="button" className={className} onClick={() => (open().length ? setAsking(true) : session.signOut())}>Sign out</button>
      {asking && <Question open={open} onBack={() => setAsking(false)} onSignOut={session.signOut} />}
    </>
  )
}

function Question({ open, onBack, onSignOut }: { open: () => string[]; onBack: () => void; onSignOut: (drop: boolean) => void }) {
  // Only to draw this again when an answer arrives. Joined, because a snapshot must stay equal while nothing changed.
  useSyncExternalStore((watcher) => {
    const stops = [paper.subscribe(watcher), ruleSaves.subscribe(watcher)]
    return () => stops.forEach((stop) => stop())
  }, () => open().join('\n'))
  const commands = open()
  return (
    <Modal label="Sign out without an answer" onClose={onBack} className="m-auto max-h-[90dvh] w-[calc(100%-2rem)] max-w-lg border border-muted bg-white p-0">
      <div className="space-y-4 p-5">
        <h2 className="text-xl font-semibold">Sign out without an answer?</h2>
        {commands.length === 0 ? (
          <p role="status">The answer has arrived. Go back to see it.</p>
        ) : (
          <>
            <p>{commands.length === 1 ? 'This command may have been carried out:' : `These ${commands.length} commands may have been carried out:`}</p>
            <ul aria-label="Commands without an answer" className="list-disc pl-5 font-semibold">
              {commands.map((command, index) => <li key={index}>{command}</li>)}
            </ul>
            <p>
              If you sign out, {commands.length === 1 ? 'its answer' : 'their answers'} will no longer be available here. Look at the
              account after you sign in again.
            </p>
          </>
        )}
        <div className="flex flex-wrap gap-3">
          <button type="button" className={primary} onClick={onBack}>Go back</button>
          <button type="button" className={button} onClick={() => onSignOut(commands.length > 0)}>Sign out</button>
        </div>
      </div>
    </Modal>
  )
}
