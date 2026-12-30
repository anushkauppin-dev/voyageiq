import type { ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowRight, MapPinned } from 'lucide-react';
import { useVoyage } from '../../state/VoyageContext';
import { findChokepoint } from '../../data/chokepoints';
import { voyageMetrics } from '../../lib/voyageMetrics';
import { ETA_KIND_META, etaKind } from '../../lib/eta';
import { fmtDateTime, fmtDuration, fmtInt, fmtNumber, kmToNm } from '../../lib/format';
import { cx } from '../../lib/cx';
import { RouteOverviewMap } from './RouteOverviewMap';
import type { OverviewRoute } from './RouteOverviewMap';
import { SaveRouteButton } from '../voyage/SaveRouteButton';

/**
 * Map of the stored routes with a summary of the selected one. Selecting a
 * route (on the map or in the list) shows its stored figures; "Open analysis"
 * opens it in Voyage Analysis. Nothing here calls the backend.
 */
export function GlobalRouteOverview({
  routes,
  selectedId,
  onSelect,
}: {
  routes: OverviewRoute[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}) {
  const { selectVoyage } = useVoyage();
  const navigate = useNavigate();
  const selected = routes.find((r) => r.rec.id === selectedId) ?? null;
  const noGeometry = routes.filter((r) => !voyageMetrics(r.rec).hasGeometry);

  return (
    <div className="mt-5 grid gap-5 xl:grid-cols-[minmax(0,1fr)_340px]">
      <RouteOverviewMap routes={routes} selectedId={selectedId} onSelect={onSelect} className="h-[360px] border border-navy/10 sm:h-[440px]" />

      <div className="flex min-w-0 flex-col gap-4">
        {selected ? (
          <Summary
            route={selected}
            onOpen={() => {
              selectVoyage(selected.rec.id);
              navigate('/voyage');
            }}
          />
        ) : (
          <p className="border border-dashed border-navy/20 p-4 text-sm text-mist">Select a route on the map or in the list to see its summary.</p>
        )}

        <div className="min-h-0">
          <p className="text-[10px] font-semibold uppercase tracking-[0.2em] text-slateblue">Routes on the map</p>
          <ul className="mt-2 max-h-[176px] divide-y divide-navy/[0.07] overflow-y-auto border-y border-navy/10">
            {routes.map((r) => {
              const on = r.rec.id === selectedId;
              const drawable = voyageMetrics(r.rec).hasGeometry;
              return (
                <li key={r.rec.id}>
                  <button
                    type="button"
                    onClick={() => onSelect(r.rec.id)}
                    aria-pressed={on}
                    className={cx(
                      'flex w-full items-center gap-2 px-2 py-2 text-left text-xs transition-colors',
                      on ? 'bg-sunset/10 text-navy' : 'text-slateblue hover:bg-ivory-deep/50',
                    )}
                  >
                    <span className={cx('h-[3px] w-4 shrink-0 rounded-full', drawable ? 'bg-route' : 'bg-line-strong')} aria-hidden />
                    <span className="min-w-0 flex-1 truncate font-medium">
                      {r.originName} → {r.destinationName}
                    </span>
                    {!drawable && <span className="shrink-0 text-[10px] text-mist">no geometry</span>}
                  </button>
                </li>
              );
            })}
          </ul>
          {noGeometry.length > 0 && (
            <p className="mt-2 text-[11px] text-mist">
              {noGeometry.length} stored voyage{noGeometry.length === 1 ? ' has' : 's have'} no route coordinates and cannot be drawn.
            </p>
          )}
        </div>
      </div>
    </div>
  );
}

function Summary({ route, onOpen }: { route: OverviewRoute; onOpen: () => void }) {
  const { rec } = route;
  const r = rec.response;
  const m = voyageMetrics(rec);
  const kind = ETA_KIND_META[etaKind(r)];

  return (
    <div className="border border-navy/10 bg-white">
      <span className="block h-[2px] bg-sunset" aria-hidden />
      <div className="p-4">
        <p className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.2em] text-sunset-ink">
          <MapPinned className="h-3.5 w-3.5" aria-hidden /> Selected route
        </p>
        <h3 className="mt-2 font-serif text-lg font-semibold leading-snug text-navy">
          {route.originName} → {route.destinationName}
        </h3>
        <p className="mt-0.5 text-[11px] text-mist">Calculated {fmtDateTime(rec.createdAt)}</p>

        <dl className="mt-3 divide-y divide-navy/[0.07] text-sm">
          <Row label="Distance">
            {m.navigableKm !== null ? `${fmtInt(m.navigableKm)} km · ${fmtInt(kmToNm(m.navigableKm))} nm` : '—'}
          </Row>
          <Row label="ETA">
            {fmtDuration(m.etaHours)}
            <span className="block text-[10px] font-normal text-mist">{kind.short}</span>
          </Row>
          <Row label="Fuel">
            {m.fuelTonnes !== null ? `${fmtNumber(m.fuelTonnes, 1)} t` : 'Not available'}
            {m.fuelTonnes !== null && <span className="block text-[10px] font-normal text-mist">Engineering estimate</span>}
          </Row>
          <Row label="Chokepoints">
            {m.chokepoints.length ? m.chokepoints.map((k) => findChokepoint(k)?.shortName ?? k).join(', ') : 'None'}
          </Row>
        </dl>

        <div className="mt-4 flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={onOpen}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-sunset px-3 text-xs font-semibold text-navy hover:bg-sunset-600"
          >
            Open analysis <ArrowRight className="h-3.5 w-3.5" aria-hidden />
          </button>
          <SaveRouteButton id={rec.id} />
        </div>
      </div>
    </div>
  );
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-3 py-2">
      <dt className="shrink-0 text-mist">{label}</dt>
      <dd className="text-right font-medium tabular-nums text-navy">{children}</dd>
    </div>
  );
}
