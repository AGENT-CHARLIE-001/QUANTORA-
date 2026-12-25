import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { dashboard, notFound, sections } from './sections'
import { SimulationBanner } from './SimulationBanner'

function subscribeToHash(onChange: () => void) {
  window.addEventListener('hashchange', onChange)
  return () => window.removeEventListener('hashchange', onChange)
}

function sectionFor(hash: string) {
  if (hash === '' || hash === '#/') return dashboard
  return sections.find(({ id }) => hash === `#/${id}`) ?? notFound
}

export function AppShell() {
  const section = sectionFor(useSyncExternalStore(subscribeToHash, () => window.location.hash))
  const [menuOpen, setMenuOpen] = useState(false)
  const menuButton = useRef<HTMLButtonElement>(null)
  const heading = useRef<HTMLHeadingElement>(null)
  const shownSection = useRef(section)

  useEffect(() => {
    document.title = `${section.title} | QUANTORA`
    // The first page load keeps the browser's own focus position.
    if (shownSection.current === section) return
    shownSection.current = section
    setMenuOpen(false)
    heading.current?.focus()
  }, [section])

  return (
    <div className="flex min-h-dvh flex-col">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-20 focus:bg-ink focus:px-4 focus:py-3 focus:font-semibold focus:text-white"
        onClick={(event) => {
          // The hash holds the current section, so following the link would leave it.
          event.preventDefault()
          heading.current?.focus()
        }}
      >
        Skip to main content
      </a>
      <SimulationBanner />
      <div className="md:grid md:flex-1 md:grid-cols-[14rem_minmax(0,1fr)]">
        <div
          className="border-b border-rule bg-white md:border-r md:border-b-0"
          onKeyDown={(event) => {
            if (event.key !== 'Escape' || !menuOpen) return
            setMenuOpen(false)
            menuButton.current?.focus()
          }}
        >
          <header className="flex items-center justify-between gap-4 px-4 py-3 md:px-6 md:py-6">
            <span className="text-lg font-bold tracking-wide">QUANTORA</span>
            <button
              ref={menuButton}
              type="button"
              aria-expanded={menuOpen}
              aria-controls="primary-navigation"
              className="min-h-11 border border-muted px-4 font-semibold hover:bg-page md:hidden"
              onClick={() => setMenuOpen(!menuOpen)}
            >
              Menu
            </button>
          </header>
          <nav
            id="primary-navigation"
            aria-label="Primary"
            className={menuOpen ? 'max-md:pb-3' : 'max-md:hidden'}
          >
            <ul>
              {sections.map(({ id, title }) => (
                <li key={id}>
                  <a
                    href={`#/${id}`}
                    aria-current={id === section.id ? 'page' : undefined}
                    className="flex min-h-11 items-center border-l-4 border-transparent px-3 hover:bg-page focus-visible:-outline-offset-3 aria-[current=page]:border-accent aria-[current=page]:bg-accent-wash aria-[current=page]:font-semibold aria-[current=page]:text-accent md:px-5"
                    onClick={() => {
                      // Closing the menu hides this link, so move focus before it is lost.
                      setMenuOpen(false)
                      heading.current?.focus()
                    }}
                  >
                    {title}
                  </a>
                </li>
              ))}
            </ul>
          </nav>
        </div>
        <main id="main" className="px-4 py-8 md:px-10 md:py-10">
          <div className="max-w-5xl">
            {/* Keyed so each section gets a new element, which screen readers announce on focus. */}
            <h1 key={section.id} ref={heading} tabIndex={-1} className="text-3xl font-semibold">
              {section.title}
            </h1>
            <p className="mt-2 mb-8 max-w-[65ch] text-muted">{section.intro}</p>
            {section.content}
          </div>
        </main>
      </div>
    </div>
  )
}
