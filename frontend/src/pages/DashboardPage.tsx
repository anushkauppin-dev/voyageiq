import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Activity, Anchor, ArrowRight, Ship, Waypoints } from 'lucide-react';
import { useVoyage } from '../state/VoyageContext';
import { useBackendStatus } from '../state/BackendStatusContext';
import { findChokepoint } from '../data/chokepoints';
import { allKnownVoyages, summarize } from '../lib/voyageMetrics';
import { placeName, usePortIndex } from '../lib/voyagePlaces';
import { fmtCoord, fmtInt } from '../lib/format';
import { cx } from '../lib/cx';
import { CompassRose, DashboardSection } from '../components/dashboard/DashboardSection';
import { StatCard } from '../components/dashboard/StatCard';
import { RecentActivityTable } from '../components/dashboard/RecentActivityTable';
import { EngineHealth } from '../components/dashboard/EngineHealth';
import { GlobalRouteOverview } from '../components/dashboard/GlobalRouteOverview';
import { PerformanceAnalytics } from '../components/dashboard/PerformanceAnalytics';
import { RouteEfficiency } from '../components/dashboard/RouteEfficiency';
import { EnvironmentPreview } from '../components/dashboard/EnvironmentPreview';
import type { OverviewRoute } from '../components/dashboard/RouteOverviewMap';
import { STATUS_STYLE } from '../components/dashboard/status';

/**
 * Maritime Intelligence Overview. Every figure comes from real data: voyages
 * stored in this browser (VoyageContext: the latest-12 history, saved routes
 * and the lifetime calculation counter) and the live backend (GET /health, GET /).
 */
export function DashboardPage() {
  const { history, saved, routesAnalyzed } = useVoyage();
  const { state, health } = useBackendStatus();
  // Captured once when the dashboard opens (date line).
  const [now] = useState(() => new Date());
  const portIndex = usePortIndex(history.length > 0);

  // Recent voyages with display names for the map, charts and tables.
  const routes = useMemo<OverviewRoute[]>(
    () =>
      history.map((rec) => ({
        rec,
        originName: placeName(rec.request.origin, portIndex).name ?? fmtCoord(rec.request.origin, 1),
        destinationName: placeName(rec.request.destination, portIndex).name ?? fmtCoord(rec.request.destination, 1),
      })),
    [history, portIndex],
  );
  const [picked, setPicked] = useState<string | null>(null);
  const selectedId = picked && history.some((h) => h.id === picked) ? picked : (history[0]?.id ?? null);

  // Every stored voyage once: history plus saved routes, a voyage in both counted once (by voyage id).
  const available = useMemo(() => allKnownVoyages(history, saved), [history, saved]);
  // Distinct chokepoints the backend reported on those voyages.
  const chokepoints = useMemo(() => summarize(available).chokepoints, [available]);
  const savedOnly = available.length - history.length;

  const engine =
    state === 'online'
      ? { value: 'Online', level: 'ok' as const, note: health ? `${fmtInt(health.graph_nodes)}-node graph loaded` : 'Graph loaded' }
      : state === 'degraded'
        ? { value: 'Degraded', level: 'warn' as const, note: 'Responding, data not fully loaded' }
        : state === 'offline'
          ? { value: 'Offline', level: 'fail' as const, note: 'Backend unreachable' }
          : { value: '…', level: 'idle' as const, note: 'Checking the backend' };

  const empty = history.length === 0;

  return (
    <div className="min-h-full bg-white">
      <div className="mx-auto max-w-[1320px] space-y-12 px-5 pb-8 pt-3 lg:px-10 lg:pb-10 lg:pt-4">
        {/* 1. Welcome */}
        <section className="relative overflow-hidden border-b border-navy/15 pb-8" aria-labelledby="welcome-title">
          <CompassRose className="pointer-events-none absolute -right-10 -top-16 h-72 w-72 text-navy/[0.07] sm:right-4" />
          <div className="relative">
            <p className="flex items-center gap-2 text-[10px] font-semibold uppercase tracking-[0.28em] text-sunset-ink">
              <span className="h-px w-8 bg-sunset" aria-hidden />
              VoyageIQ · Bridge
            </p>
            <h1 id="welcome-title" className="mt-4 font-serif text-[clamp(2rem,4.4vw,3.4rem)] font-semibold uppercase leading-[1.02] tracking-[0.01em] text-navy">
              Welcome, Captain.
            </h1>
            <p className="mt-3 text-[15px] text-slateblue">Your Maritime Intelligence Overview.</p>
            <p className="mt-5 inline-flex items-center gap-3 font-mono text-[11px] uppercase tracking-[0.16em] text-mist">
              <time dateTime={now.toISOString().slice(0, 10)}>
                {now.toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })}
              </time>
              <span className="h-3 w-px bg-navy/20" aria-hidden />
              <span>Navigate smarter</span>
            </p>
          </div>
        </section>

        {/* 2. Key figures */}
        <section aria-label="Key figures" className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <StatCard icon={Ship} label="Total voyages" value={routesAnalyzed} note="Successful voyage calculations in this browser, all time" />
          <StatCard
            icon={Waypoints}
            label="Voyages available"
            value={available.length}
            note={
              available.length === 0
                ? 'No voyages stored in this browser'
                : `Stored and ready to open · ${history.length} in history${savedOnly > 0 ? `, ${savedOnly} only in saved routes` : ''}`
            }
          />
          <StatCard
            icon={Anchor}
            label="Chokepoints identified"
            value={chokepoints.size}
            note={
              chokepoints.size > 0
                ? [...chokepoints].map((k) => findChokepoint(k)?.shortName ?? k).join(', ')
                : health
                  ? `None on stored routes yet · ${health.supported_chokepoints.length} recognised by the engine`
                  : 'None on stored routes yet'
            }
          />
          <StatCard
            icon={Activity}
            label="Engine status"
            value={<span className={cx('text-[32px]', STATUS_STYLE[engine.level].text)}>{engine.value}</span>}
            note={engine.note}
          />
        </section>

        {/* 3. Global route overview */}
        <DashboardSection eyebrow="Chart room" title="Global Route Overview" aside={empty ? undefined : `${routes.length} recent route${routes.length === 1 ? '' : 's'}`}>
          {empty ? <NoVoyages /> : <GlobalRouteOverview routes={routes} selectedId={selectedId} onSelect={setPicked} />}
        </DashboardSection>

        {/* 4. Voyage performance analytics */}
        <DashboardSection eyebrow="Analytics" title="Voyage Performance Analytics" aside="From stored backend results">
          {empty ? <NoVoyages /> : <PerformanceAnalytics routes={routes} onSelect={setPicked} />}
        </DashboardSection>

        {/* 5. Route efficiency insights */}
        <DashboardSection eyebrow="Calculated" title="Route Efficiency Insights" aside="Calculated, not measured">
          {empty ? <NoVoyages /> : <RouteEfficiency routes={routes} />}
        </DashboardSection>

        {/* 6. Environmental insights preview */}
        <DashboardSection eyebrow="Sea state" title="Environmental Insights" aside="Stored snapshots">
          {empty ? <NoVoyages /> : <EnvironmentPreview records={history} />}
        </DashboardSection>

        {/* 7 + 8. Recent activity and engine health */}
        <div className="grid grid-cols-1 gap-12 2xl:grid-cols-[minmax(0,1fr)_360px]">
          <DashboardSection
            eyebrow="Logbook"
            title="Recent Voyage Activity"
            aside={
              empty ? undefined : (
                <Link to="/history" className="inline-flex items-center gap-1 font-semibold text-navy hover:text-sunset-ink">
                  Voyage History <ArrowRight className="h-3.5 w-3.5" aria-hidden />
                </Link>
              )
            }
          >
            <RecentActivityTable />
          </DashboardSection>
          <DashboardSection eyebrow="Systems" title="Engine Health">
            <EngineHealth />
          </DashboardSection>
        </div>
      </div>
    </div>
  );
}

function NoVoyages() {
  return (
    <p className="mt-5 border border-dashed border-navy/20 p-5 text-sm text-mist">
      No voyages are stored in this browser yet.{' '}
      <Link to="/plan" className="font-semibold text-navy underline decoration-sunset decoration-2 underline-offset-4 hover:text-sunset-ink">
        Plan a route
      </Link>{' '}
      to fill this section with real results.
    </p>
  );
}
