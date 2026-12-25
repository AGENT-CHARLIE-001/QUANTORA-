export function SimulationBanner() {
  return (
    <section
      aria-label="Simulation status"
      className="sticky top-0 z-10 flex flex-wrap items-center gap-x-6 gap-y-1 border-b border-ink bg-simulated px-4 py-2 text-sm [@media(max-height:20rem)]:static"
    >
      <p>
        <strong className="mr-2 text-base font-bold">Simulated</strong>
        Paper trading only. No real orders.
      </p>
      <dl className="flex flex-wrap gap-x-6 md:ml-auto">
        <div className="flex gap-1.5">
          <dt>Replay clock</dt>
          <dd className="font-semibold">Unavailable</dd>
        </div>
        <div className="flex gap-1.5">
          <dt>Data source</dt>
          <dd className="font-semibold">Not connected</dd>
        </div>
      </dl>
    </section>
  )
}
