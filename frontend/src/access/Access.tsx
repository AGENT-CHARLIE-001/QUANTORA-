import { Fragment, useSyncExternalStore } from 'react'
import type { ReactNode } from 'react'
import type { Client } from '../api/client'
import { LoginForm } from './LoginForm'
import type { Session } from './session'

/**
 * Shows the login until somebody is signed in, then whatever needs their client. Create the session
 * once, outside React. Every client gets its own React key, so no screen outlives its client.
 */
export function Access({ session, children }: { session: Session; children: (client: Client, signOut: () => void) => ReactNode }) {
  const { signedIn, ended } = useSyncExternalStore(session.subscribe, session.getState)
  if (!signedIn) return <LoginForm session={session} ended={ended} />
  return <Fragment key={signedIn.id}>{children(signedIn.client, session.signOut)}</Fragment>
}
