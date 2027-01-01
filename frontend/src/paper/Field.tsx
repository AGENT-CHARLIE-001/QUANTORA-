import { useId } from 'react'
import type { ReactNode } from 'react'
import { input } from '../dashboard/parts'

export function ErrorText({ id, children }: { id: string; children: ReactNode }) {
  return <span id={id} className="mt-1 block font-semibold">{children}</span>
}

/** A labelled input. The hint and the error are both read out with it. */
export function TextField({
  name, label, type = 'text', inputMode, value, error, hint, onChange,
}: {
  name: string
  label: string
  type?: 'text' | 'time' | 'datetime-local'
  inputMode?: 'numeric' | 'decimal'
  value: string
  error?: string | undefined
  hint?: string | undefined
  onChange: (value: string) => void
}) {
  const id = useId()
  const described = [hint && `${id}-hint`, error && `${id}-error`].filter(Boolean).join(' ')
  return (
    <div className="text-sm">
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        name={name}
        type={type}
        // Seconds are part of the contract, and five-digit years are not.
        {...(type === 'datetime-local' ? { step: 1, max: '9999-12-31T23:59:59' } : {})}
        inputMode={inputMode}
        autoComplete="off"
        value={value}
        aria-invalid={error ? true : undefined}
        aria-describedby={described || undefined}
        className={`${input} ${type === 'text' ? 'text-right' : ''}`}
        onChange={({ target }) => onChange(target.value.trim())}
      />
      {hint && <span id={`${id}-hint`} className="mt-1 block text-muted">{hint}</span>}
      {error && <ErrorText id={`${id}-error`}>{error}</ErrorText>}
    </div>
  )
}

/** The value of a datetime-local input, read as a time in India, which has one fixed offset. */
export const instantInIndia = (local: string) => `${local.length === 16 ? `${local}:00` : local}+05:30`

/** What the server says about one field, in words. */
export const codeText = (code: string) => `The server did not accept this: ${code.replaceAll('_', ' ')}.`
