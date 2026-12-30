import { useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowRight, Bookmark, BookmarkX, Map as MapIcon } from 'lucide-react';
import { useVoyage } from '../state/VoyageContext';
import { useToast } from '../state/ToastContext';
import { SAVED_LIMIT, storedBytes } from '../state/voyageStorage';
import { findChokepoint } from '../data/chokepoints';
import { voyageMetrics } from '../lib/voyageMetrics';
import { placeName, usePortIndex } from '../lib/voyagePlaces';
import { ETA_KIND_META, etaKind, vesselLabel } from '../lib/eta';
import { LIMITATION_LABEL, ROUTE_VALIDATION_META, routeValidation, routingLimitations } from '../lib/routeOptions';
import { fmtDateTime, fmtDuration, fmtInt, fmtNumber, kmToNm } from '../lib/format';
import { cx } from '../lib/cx';
import { PageHeader } from '../components/layout/PageHeader';
import { Badge, EmptyState } from '../components/ui/primitives';
import { VoyageRoutePreview } from '../components/voyage/VoyageRoutePreview';

/**
 * Bookmarked voyages. They are stored separately from the 12-entry history,
 * so they remain after newer voyages push them out of it.
 */
export function SavedRoutesPage() {
  const { saved, history, selectVoyage, removeSaved } = useVoyage();
  const { notify } = useToast();
  const navigate = useNavigate();
  const index = usePortIndex(saved.length > 0);
  const [mapId, setMapId] = useState<string | null>(null);
  const inHistory = useMemo(() => new Set(history.map((h) => h.id)), [history]);
  const bytes = storedBytes('saved');

  const items = useMemo(
    () =>
      saved.map((s) => {
        const o = placeName(s.record.request.origin, index);
        const d = placeName(s.record.request.destination, index);
        return { s, m: voyageMetrics(s.record), originName: o.name ?? o.detail, destinationName: d.name ?? d.detail };
      }),
    [saved, index],
  );
  const mapItem = items.find((i) => i.s.record.id === mapId) ?? null;

  const remove = (id: string) => {
    if (!removeSaved(id)) {
      notify('error', 'Could not remove the route', 'Browser storage refused the change.');
      return;
    }
    if (mapId === id) setMapId(null);
    notify('info', 'Removed from Saved Routes');
  };

  return (
    <div className="mx-auto max-w-[1320px] space-y-6 px-5 pb-8 pt-3 lg:px-10">
      <PageHeader eyebrow="Records" title="Saved Routes">
        Routes you bookmarked with <Bookmark className="inline h-3.5 w-3.5 align-[-2px] text-sunset-ink" aria-label="Save" /> in Voyage Analysis,
        Voyage History or the dashboard. They are kept in this browser separately from the latest-12 history, so they stay after newer voyages are
        calculated. Up to {SAVED_LIMIT} routes{bytes !== null && saved.length > 0 ? ` · about ${fmtNumber(bytes / 1024, 0)} KB of browser storage` : ''}.
      </PageHeader>

      {saved.length === 0 ? (
        <EmptyState
          icon={Bookmark}
          title="No saved routes yet"
          action={
            <Link to="/history" className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-navy px-4 text-sm font-medium text-navy hover:bg-navy/5">
              Voyage History <ArrowRight className="h-4 w-4" aria-hidden />
            </Link>
          }
        >
          Save a route from Voyage History or Voyage Analysis to keep it here.
        </EmptyState>
      ) : (
        <>
          {mapItem && (
            <VoyageRoutePreview rec={mapItem.s.record} originName={mapItem.originName} destinationName={mapItem.destinationName} onClose={() => setMapId(null)} />
          )}
          <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {items.map(({ s, m, originName, destinationName }) => {
              const rec = s.record;
              const r = rec.response;
              const id = rec.id;
              return (
                <li key={id} className={cx('flex flex-col rounded-lg border bg-white', mapId === id ? 'border-sunset' : 'border-line')}>
                  <span className="block h-[2px] rounded-t-lg bg-sunset" aria-hidden />
                  <div className="flex flex-1 flex-col p-4">
                    <div className="flex items-start justify-between gap-2">
                      <h2 className="min-w-0 font-serif text-lg font-semibold leading-snug text-navy">
                        {originName} → {destinationName}
                      </h2>
                      <Badge tone={inHistory.has(id) ? 'neutral' : 'sea'} className="shrink-0">
                        {inHistory.has(id) ? 'Also in history' : 'Kept only here'}
                      </Badge>
                    </div>
                    <p className="mt-1 text-[11px] text-mist">
                      {vesselLabel(r.vessel_type)} · calculated {fmtDateTime(rec.createdAt)} · saved {fmtDateTime(s.savedAt)}
                    </p>
                    <dl className="mt-3 grid grid-cols-3 gap-2 text-center">
                      <Fig label="Distance" value={m.navigableKm !== null ? `${fmtInt(m.navigableKm)} km` : '—'} sub={m.navigableKm !== null ? `${fmtInt(kmToNm(m.navigableKm))} nm` : ''} />
                      <Fig label="ETA" value={fmtDuration(m.etaHours)} sub={ETA_KIND_META[etaKind(r)].short} />
                      <Fig label="Fuel" value={m.fuelTonnes !== null ? `${fmtNumber(m.fuelTonnes, 1)} t` : '—'} sub={m.fuelTonnes !== null ? 'Estimate' : 'Not available'} />
                    </dl>
                    {routingLimitations(rec).length > 0 && <p className="mt-2 text-[11px] font-medium text-brick">{LIMITATION_LABEL}</p>}
                    {routeValidation(r) !== 'passed' && (
                      <p className="mt-2 text-[11px] font-medium text-brick">{ROUTE_VALIDATION_META[routeValidation(r)].long}</p>
                    )}
                    <p className="mt-3 text-xs text-slateblue">
                      {m.chokepoints.length ? `Via ${m.chokepoints.map((k) => findChokepoint(k)?.shortName ?? k).join(', ')}` : 'No chokepoints on this route'}
                    </p>
                    <div className="mt-auto flex flex-wrap items-center gap-2 pt-4">
                      <button
                        type="button"
                        onClick={() => {
                          selectVoyage(id);
                          navigate('/voyage');
                        }}
                        className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-sunset px-3 text-xs font-semibold text-navy hover:bg-sunset-600"
                      >
                        Open analysis <ArrowRight className="h-3.5 w-3.5" aria-hidden />
                      </button>
                      <button
                        type="button"
                        onClick={() => setMapId(mapId === id ? null : id)}
                        disabled={!m.hasGeometry}
                        aria-pressed={mapId === id}
                        className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-navy px-3 text-xs font-medium text-navy hover:bg-navy/5 disabled:opacity-40"
                        title={m.hasGeometry ? undefined : 'No route coordinates stored'}
                      >
                        <MapIcon className="h-3.5 w-3.5" aria-hidden /> {mapId === id ? 'Hide map' : 'View on map'}
                      </button>
                      <button
                        type="button"
                        onClick={() => remove(id)}
                        className="ml-auto inline-flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-xs font-medium text-slateblue hover:bg-brick/5 hover:text-brick"
                      >
                        <BookmarkX className="h-3.5 w-3.5" aria-hidden /> Remove
                      </button>
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>
        </>
      )}
    </div>
  );
}

function Fig({ label, value, sub }: { label: string; value: string; sub: string }) {
  return (
    <div className="rounded-md bg-wash px-2 py-2">
      <dt className="text-[10px] font-semibold uppercase tracking-[0.14em] text-mist">{label}</dt>
      <dd className="mt-1 font-mono text-sm font-semibold tabular-nums text-navy">{value}</dd>
      {sub && <dd className="text-[10px] text-mist">{sub}</dd>}
    </div>
  );
}
