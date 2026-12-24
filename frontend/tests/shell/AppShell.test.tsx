import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { StrictMode } from 'react'
import { afterEach, beforeEach, describe, expect, test } from 'vitest'
import { AppShell } from '../../src/shell/AppShell'

const pages = [
  ['#/dashboard', 'Dashboard'],
  ['#/investigations', 'Investigations'],
  ['#/paper-trading', 'Paper trading'],
  ['#/reports', 'Reports'],
] as const
const everyPage = [...pages, ['#/no-such-page', 'Page not found'] as const]

function open(hash = '') {
  window.history.replaceState(null, '', `/${hash}`)
  return render(
    <StrictMode>
      <AppShell />
    </StrictMode>,
  )
}

const heading = (name: string) => screen.findByRole('heading', { level: 1, name })
const link = (name: string) => screen.getByRole('link', { name })

describe.each(everyPage)('%s', (hash, title) => {
  test('labels the simulation and admits the missing clock and source', () => {
    open(hash)
    const banner = within(screen.getByRole('region', { name: 'Simulation status' }))
    expect(banner.getByText('Simulated')).toBeVisible()
    expect(banner.getByText(/Paper trading only\. No real orders\./)).toBeVisible()
    expect(banner.getByText('Replay clock').nextElementSibling).toHaveTextContent(/^Unavailable$/)
    expect(banner.getByText('Data source').nextElementSibling).toHaveTextContent(/^Not connected$/)
  })

  test('has one h1, landmarks and a matching document title', () => {
    open(hash)
    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1)
    expect(within(screen.getByRole('main')).getByRole('heading', { level: 1 })).toHaveTextContent(title)
    expect(screen.getByRole('banner')).toBeInTheDocument()
    expect(screen.getByRole('navigation', { name: 'Primary' })).toBeInTheDocument()
    expect(document.title).toBe(`${title} | QUANTORA`)
  })

  test('shows no invented figures and offers no way to trade', () => {
    const { container } = open(hash)
    expect(container).not.toHaveTextContent(/[₹\d]/)
    expect(screen.getAllByRole('button').map((button) => button.textContent)).toEqual(['Menu'])
    expect(container.querySelector('form, input, select, textarea')).toBeNull()
    expect(container).not.toHaveTextContent(/\b(buy|sell)\b/i)
  })
})

test('dashboard amounts and holdings are unavailable, not zero', () => {
  open()
  for (const name of ['Cash', 'Realised gross P&L', 'Unrealised gross P&L']) {
    expect(screen.getByText(name).nextElementSibling).toHaveTextContent(/^Unavailable$/)
  }
  expect(screen.getByRole('status')).toHaveTextContent('UnavailableHoldings cannot be shown')
})

describe('navigation', () => {
  test.each(pages)('%s marks only its own link as current', (hash, title) => {
    open(hash)
    const current = screen.getAllByRole('link').filter((a) => a.hasAttribute('aria-current'))
    expect(current).toEqual([link(title)])
    expect(current[0]).toHaveAttribute('aria-current', 'page')
  })

  test('the first load leaves focus alone', () => {
    open('#/reports')
    expect(document.body).toHaveFocus()
  })

  test('following a link moves focus, title and current link; back restores them', async () => {
    const user = userEvent.setup()
    open()
    await user.click(link('Reports'))
    expect(await heading('Reports')).toHaveFocus()
    expect(document.title).toBe('Reports | QUANTORA')
    expect(link('Reports')).toHaveAttribute('aria-current', 'page')

    act(() => window.history.back())
    expect(await heading('Dashboard')).toHaveFocus()
    expect(document.title).toBe('Dashboard | QUANTORA')
    expect(link('Dashboard')).toHaveAttribute('aria-current', 'page')
  })

  test('an unknown address says so, marks nothing current and leads back', async () => {
    const user = userEvent.setup()
    open('#/__proto__')
    expect(await heading('Page not found')).toBeInTheDocument()
    expect(document.querySelector('[aria-current]')).toBeNull()
    await user.click(link('Go to the dashboard'))
    expect(await heading('Dashboard')).toHaveFocus()
  })

  test('the skip link comes first and keeps the current section', async () => {
    const user = userEvent.setup()
    open('#/reports')
    await user.tab()
    expect(link('Skip to main content')).toHaveFocus()
    await user.keyboard('{Enter}')
    expect(await heading('Reports')).toHaveFocus()
    expect(window.location.hash).toBe('#/reports')
  })
})

describe('menu on a narrow screen', () => {
  // jsdom has no viewport, so apply the one narrow-screen rule the menu depends on.
  const narrow = document.createElement('style')
  narrow.textContent = '.max-md\\:hidden { display: none }'
  beforeEach(() => void document.head.append(narrow))
  afterEach(() => narrow.remove())

  const menu = () => screen.getByRole('button', { name: 'Menu' })
  const nav = () => screen.queryByRole('navigation', { name: 'Primary' })

  test('opens from the keyboard, and Escape closes it and returns focus', async () => {
    const user = userEvent.setup()
    open()
    expect(menu()).toHaveAttribute('aria-expanded', 'false')
    expect(nav()).not.toBeInTheDocument()

    await user.tab()
    await user.tab()
    expect(menu()).toHaveFocus()
    await user.keyboard('{Enter}')
    expect(menu()).toHaveAttribute('aria-expanded', 'true')
    expect(nav()).toHaveAttribute('id', menu().getAttribute('aria-controls'))

    await user.tab()
    expect(link('Dashboard')).toHaveFocus()
    await user.keyboard('{Escape}')
    expect(menu()).toHaveFocus()
    expect(menu()).toHaveAttribute('aria-expanded', 'false')
    expect(nav()).not.toBeInTheDocument()
  })

  test.each(['Reports', 'Dashboard'])(
    'choosing %s from the dashboard closes the menu without losing focus',
    async (title) => {
      const user = userEvent.setup()
      open('#/dashboard')
      await user.click(menu())
      link(title).focus()
      await user.keyboard('{Enter}')
      await waitFor(() => expect(nav()).not.toBeInTheDocument())
      expect(await heading(title)).toHaveFocus()
    },
  )
})
