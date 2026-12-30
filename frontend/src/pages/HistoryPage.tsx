import { useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowRight, History, Map as MapIcon, Search, Trash2 } from 'lucide-react';
import { useVoyage } from '../state/VoyageContext';
import { HISTORY_LIMIT } from '../state/voyageStorage';
import { findChokepoint } from '../data/chokepoints';
import { voyageMetrics } from '../lib/voyageMetrics';
import { placeName, usePortIndex } from '../lib/voyagePlaces';
import { ETA_KIND_META, etaKind, vesselLabel } from '../lib/eta';
import { LIMITATION_LABEL, ROUTE_VALIDATION_META, routeValidation, routingLimitations } from '../lib/routeOptions';
import { fmtDateTime, fmtDuration, fmtInt, fmtNumber } from '../lib/format';
import { cx } from '../lib/cx';
import { PageHeader } from '../components/layout/PageHeader';
import { Callout, EmptyState } from '../components/ui/primitives';
import { SaveRouteButton } from '../components/voyage/SaveRouteButton';
import { VoyageRoutePreview } from '../components/voyage/VoyageRoutePreview';

type Filter = 'all' | 'ml' | 'baseline' | 'fuel' | 'notices';

const FILTERS: { id: Filter; label: string }[] = [
  { id: 'all', label: 'All voyages' },
  { id: 'ml', label: 'ML-predicted ETA' },
  { id: 'baseline', label: 'Formula ETA (not ML)' },
  { id: 'fuel', label: 'With fuel estimate' },
  { id: 'notices', label: 'With route notices' },
];

const INPUT = 'h-9 rounded-lg border border-line-input bg-white px-3 text-sm text-navy outline-none focus:border-navy';

/**
 * The latest 12 successful voyages stored in this browser (the same history
 * the planner writes). Search, filter, open, map, save or remove them.
 */
export function HistoryPage() {
  const { history, selectVoyage, removeFromHistory } = useVoyage();
  const navigate = useNavigate();
  const index = usePortIndex(history.length > 0);
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<Filter>('all');
  const [choke, setChoke] = useState('');
  const [mapId, setMapId] = useState<string | null>(null);

  const rows = useMemo(
    () =>
      history.map((rec) => {
        const o = placeName(rec.request.origin, index);
        const d = placeName(rec.request.destination, index);
        const m = voyageMetrics(rec);
        return { rec, o, d, m, originName: o.name ?? o.detail, destinationName: d.name ?? d.detail };
      }),
    [history, index],
  );

  const chokeOptions = useMemo(() => [...new Set(rows.flatMap((r) => r.m.chokepoints))], [rows]);

  const visible = rows.filter(({ rec, m, originName, destinationName }) => {
    const r = rec.response;
    if (filter === 'ml' && etaKind(r) !== 'ml') return false;
    if (filter === 'baseline' && etaKind(r) === 'ml') return false;
    if (filter === 'fuel' && m.fuelTonnes === null) return false;
    if (filter === 'notices' && r.warnings.length === 0) return false;
    if (choke && !m.chokepoints.includes(choke)) return false;
    const q = query.trim().toLowerCase();
    if (!q) return true;
    const hay = [originName, destinationName, rec.id, vesselLabel(r.vessel_type), ...m.chokepoints.map((k) => findChokepoint(k)?.name ?? k)]
      .join(' ')
      .toLowerCase();
    return q.split(/\s+/).every((t) => hay.includes(t));
  });

  const mapRow = rows.find((r) => r.rec.id === mapId) ?? null;
  const open = (id: string) => {
    selectVoyage(id);
    navigate('/voyage');
  };

  return (
    <div className="mx-auto max-w-[1320px] space-y-6 px-5 pb-8 pt-3 lg:px-10">
      <PageHeader eyebrow="Records" title="Voyage History">
        The latest {HISTORY_LIMIT} successful voyages calculated in <strong className="font-semibold text-navy">this browser</strong>. History is
        stored locally (not on a server); when a new voyage is calculated the oldest one drops off.{' '}
        <Link to="/saved" className="font-semibold text-navy underline decoration-sunset decoration-2 underline-offset-4">
          Save a route
        </Link>{' '}
        to keep it permanently.
      </PageHeader>

      {history.length === 0 ? (
        <EmptyState icon={History} title="No voyages in this browser yet" action={<PlanLink />}>
          Every successful route calculation from the Route Planner is listed here.
        </EmptyState>
      ) : (
        <>
          <div className="flex flex-wrap items-end gap-3" role="search">
            <label className="relative min-w-[220px] flex-1">
              <span className="sr-only">Search voyages</span>
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-mist" aria-hidden />
              <input
                type="search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search port, chokepoint, vessel type or voyage id"
                className={cx(INPUT, 'w-full pl-9')}
              />
            </label>
            <label className="flex flex-col gap-1 text-[11px] font-medium text-mist">
              Show
              <select value={filter} onChange={(e) => setFilter(e.target.value as Filter)} className={INPUT}>
                {FILTERS.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="flex flex-col gap-1 text-[11px] font-medium text-mist">
              Chokepoint
              <select value={choke} onChange={(e) => setChoke(e.target.value)} className={INPUT}>
                <option value="">Any</option>
                {chokeOptions.map((k) => (
                  <option key={k} value={k}>
                    {findChokepoint(k)?.shortName ?? k}
                  </option>
                ))}
              </select>
            </label>
            <p className="pb-2 text-xs text-mist" aria-live="polite">
              {visible.length} of {history.length} shown
            </p>
          </div>

          {mapRow && (
            <VoyageRoutePreview rec={mapRow.rec} originName={mapRow.originName} destinationName={mapRow.destinationName} onClose={() => setMapId(null)} />
          )}

          {visible.length === 0 ? (
            <Callout tone="info" icon={Search}>
              No stored voyage matches these filters.
            </Callout>
          ) : (
            <div className="relative overflow-x-auto rounded-lg border border-line bg-white">
              <table className="w-full min-w-[900px] border-collapse text-left text-sm">
                <caption className="sr-only">Stored voyages</caption>
                <thead>
                  <tr className="border-b border-line bg-wash text-[10px] font-semibold uppercase tracking-[0.16em] text-slateblue">
                    <th scope="col" className="px-4 py-2.5 font-semibold">Origin</th>
                    <th scope="col" className="px-3 py-2.5 font-semibold">Destination</th>
                    <th scope="col" className="px-3 py-2.5 text-right font-semibold">Distance</th>
                    <th scope="col" className="px-3 py-2.5 text-right font-semibold">ETA</th>
                    <th scope="col" className="px-3 py-2.5 text-right font-semibold">Fuel</th>
                    <th scope="col" className="px-3 py-2.5 font-semibold">Calculated</th>
                    <th scope="col" className="px-3 py-2.5 text-right font-semibold">
                      <span className="sr-only">Actions</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {visible.map(({ rec, o, d, m, originName, destinationName }) => (
                    <tr key={rec.id} className={cx('border-b border-line last:border-0', mapId === rec.id && 'bg-sunset/[0.07]')}>
                      <td className="max-w-[200px] px-4 py-3">
                        <p className="truncate font-medium text-navy">{originName}</p>
                        <p className="truncate font-mono text-[11px] text-mist">{o.name ? o.detail : vesselLabel(rec.response.vessel_type)}</p>
                      </td>
                      <td className="max-w-[200px] px-3 py-3">
                        <p className="truncate font-medium text-navy">{destinationName}</p>
                        <p className="truncate font-mono text-[11px] text-mist">{d.name ? d.detail : ''}</p>
                      </td>
                      <td className="whitespace-nowrap px-3 py-3 text-right font-mono tabular-nums text-navy">
                        {m.navigableKm !== null ? `${fmtInt(m.navigableKm)} km` : '—'}
                        {routingLimitations(rec).length > 0 && <span className="block font-sans text-[10px] font-medium text-brick">{LIMITATION_LABEL}</span>}
                        {routeValidation(rec.response) !== 'passed' && (
                          <span className="block font-sans text-[10px] font-medium text-brick">{ROUTE_VALIDATION_META[routeValidation(rec.response)].label}</span>
                        )}
                      </td>
                      <td className="whitespace-nowrap px-3 py-3 text-right font-mono tabular-nums text-navy">
                        {fmtDuration(m.etaHours)}
                        <span className="block font-sans text-[10px] text-mist">{ETA_KIND_META[etaKind(rec.response)].short}</span>
                      </td>
                      <td className="whitespace-nowrap px-3 py-3 text-right font-mono tabular-nums text-navy">
                        {m.fuelTonnes !== null ? `${fmtNumber(m.fuelTonnes, 1)} t` : <span className="font-sans text-xs text-mist">Not available</span>}
                      </td>
                      <td className="whitespace-nowrap px-3 py-3 text-xs text-slateblue">{fmtDateTime(rec.createdAt)}</td>
                      <td className="px-3 py-3">
                        <div className="flex items-center justify-end gap-1">
                          <button
                            type="button"
                            onClick={() => setMapId(mapId === rec.id ? null : rec.id)}
                            disabled={!m.hasGeometry}
                            aria-pressed={mapId === rec.id}
                            title={m.hasGeometry ? 'Show route on map' : 'No route coordinates stored'}
                            aria-label={`Show route on map: ${originName} to ${destinationName}`}
                            className="grid h-8 w-8 place-items-center rounded-md text-mist hover:bg-navy/5 hover:text-navy disabled:opacity-40"
                          >
                            <MapIcon className="h-4 w-4" aria-hidden />
                          </button>
                          <SaveRouteButton id={rec.id} compact />
                          <button
                            type="button"
                            onClick={() => {
                              if (mapId === rec.id) setMapId(null);
                              removeFromHistory(rec.id);
                            }}
                            title="Remove from history"
                            aria-label={`Remove ${originName} to ${destinationName} from history`}
                            className="grid h-8 w-8 place-items-center rounded-md text-mist hover:bg-navy/5 hover:text-brick"
                          >
                            <Trash2 className="h-4 w-4" aria-hidden />
                          </button>
                          <button
                            type="button"
                            onClick={() => open(rec.id)}
                            className="ml-1 inline-flex h-8 items-center gap-1 rounded-lg border border-navy px-2.5 text-xs font-medium text-navy hover:bg-navy/5"
                          >
                            Open <ArrowRight className="h-3.5 w-3.5" aria-hidden />
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <p className="text-[11px] text-mist">
            Port names are the name chosen in the planner during this session, otherwise the nearest listed seaport within 15 km of the requested
            point. Fuel is the backend&rsquo;s engineering estimate and is shown only when it was available.
          </p>
        </>
      )}
    </div>
  );
}

function PlanLink() {
  return (
    <Link to="/plan" className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-sunset px-4 text-sm font-semibold text-navy hover:bg-sunset-600">
      Plan a route <ArrowRight className="h-4 w-4" aria-hidden />
    </Link>
  );
}
