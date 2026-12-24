import { render, screen } from '@testing-library/react'
import { expect, test } from 'vitest'
import { StateMark, StatePanel, type StateKind } from '../../src/shell/StatePanel'

const labels: Record<StateKind, string> = {
  loading: 'Loading',
  empty: 'Empty',
  unavailable: 'Unavailable',
  partial: 'Partial',
  stale: 'Out of date',
  denied: 'Access denied',
  error: 'Error',
}
const kinds = Object.keys(labels) as StateKind[]

test.each(kinds)('%s is named in text and never reads as zero or a dash', (kind) => {
  const { container } = render(<StateMark kind={kind} />)
  expect(container).toHaveTextContent(new RegExp(`^${labels[kind]}$`))
})

test('every state has its own icon, so none relies on colour', () => {
  const icons = kinds.map((kind) => {
    const { container } = render(<StateMark kind={kind} />)
    return container.querySelector('path')?.getAttribute('d')
  })
  expect(new Set(icons).size).toBe(kinds.length)
})

test('a panel announces a change of state in place and escalates only errors', () => {
  const { rerender } = render(<StatePanel kind="loading" title="Loading trades" />)
  const panel = screen.getByRole('status')
  expect(panel).toHaveTextContent('Loading trades')

  rerender(
    <StatePanel kind="empty" title="No trades">
      Nothing matched.
    </StatePanel>,
  )
  expect(screen.getByRole('status')).toBe(panel)
  expect(panel).toHaveTextContent('EmptyNo tradesNothing matched.')

  rerender(<StatePanel kind="error" title="Trades failed to load" />)
  expect(screen.getByRole('alert')).toHaveTextContent('Trades failed to load')
  expect(screen.queryByRole('status')).not.toBeInTheDocument()
})
