import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Anchor } from 'lucide-react';
import { useVoyage } from '../../state/VoyageContext';
import type { VoyageRecord } from '../../state/voyageStorage';
import { loadPortIndex } from '../../services/portSearch';
import { placeName } from '../../lib/voyagePlaces';
import type { PortIndex } from '../../services/portSearch';
import type { Coordinate } from '../../types/api';
import { fmtCoord, fmtDateTime, fmtNumber, kmToNm } from '../../lib/format';
import { cx } from '../../lib/cx';
import { STATUS_STYLE } from './status';
import { ROUTE_VALIDATION_META, routeValidation, routingLimitations } from '../../lib/routeOptions';
import type { StatusLevel } from './status';

const ROWS = 8;

function voyageStatus(rec: VoyageRecord): { level: StatusLevel; label: string; title?: string } {
  const r = rec.response;
  if (!r.route_found) return { level: 'fail', label: 'No route' };
  const limits = routingLimitations(rec);
  if (limits.length > 0) return { level: 'warn', label: 'Limitation', title: limits.join('\n') };
  const validation = routeValidation(r);
  if (validation === 'flagged') return { level: 'warn', label: 'Flagged', title: r.warnings.join('\n') };
  if (validation === 'unverified') return { level: 'warn', label: 'Not verified', title: ROUTE_VALIDATION_META.unverified.long };
  if (r.warnings.length > 0) return { level: 'warn', label: 'With notices', title: r.warnings.join('\n') };
  return { level: 'ok', label: 'Completed' };
}

function Place({ c, index }: { c: Coordinate; index: PortIndex | null }) {
  const p = placeName(c, index);
  return (
    <div className="min-w-0">
      <p
        className="truncate text-sm font-medium text-navy"
        title={p.source === 'nearest' ? 'Nearest listed port to the requested point' : p.source === 'selected' ? 'Port chosen in the planner' : undefined}
      >
        {p.name ?? 'Custom position'}
      </p>
      <p className="truncate font-mono text-[11px] text-mist">{p.source === 'selected' ? fmtCoord(c, 2) : p.detail}</p>
    </div>
  );
}

/** Recent voyage calculations stored in this browser (newest first). */
export function RecentActivityTable() {
  const { history, selectVoyage } = useVoyage();
  const navigate = useNavigate();
  const [index, setIndex] = useState<PortIndex | null>(null);

  // Port names are looked up locally; until the index loads, coordinates are shown.
  useEffect(() => {
    if (history.length === 0) return;
    let alive = true;
    loadPortIndex()
      .then((ix) => alive && setIndex(ix))
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [history.length]);

  if (history.length === 0) {
    return (
      <div className="flex flex-col items-center px-6 py-14 text-center">
        <span className="grid h-12 w-12 place-items-center rounded-full border border-dashed border-navy/25 text-slateblue">
          <Anchor className="h-5 w-5" strokeWidth={1.6} aria-hidden />
        </span>
        <p className="mt-4 font-serif text-lg font-semibold text-navy">The logbook is empty.</p>
        <p className="mt-1 max-w-sm text-sm text-mist">
          Voyages you calculate are recorded here, with their distance, date and outcome. Nothing has been calculated in this browser yet.
        </p>
      </div>
    );
  }

  const open = (id: string) => {
    selectVoyage(id);
    navigate('/voyage');
  };

  return (
    <div className="relative overflow-x-auto">
      <table className="w-full min-w-[600px] border-collapse text-left">
        <thead>
          <tr className="border-b border-navy/15 text-[10px] font-semibold uppercase tracking-[0.18em] text-slateblue">
            <th scope="col" className="py-3 pr-4 font-semibold">Origin</th>
            <th scope="col" className="py-3 pr-4 font-semibold">Destination</th>
            <th scope="col" className="py-3 pr-4 text-right font-semibold">Distance</th>
            <th scope="col" className="py-3 pr-4 font-semibold">Calculated</th>
            <th scope="col" className="py-3 font-semibold">Status</th>
          </tr>
        </thead>
        <tbody>
          {history.slice(0, ROWS).map((rec) => {
            const s = voyageStatus(rec);
            const st = STATUS_STYLE[s.level];
            return (
              <tr
                key={rec.id}
                tabIndex={0}
                onClick={() => open(rec.id)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    open(rec.id);
                  }
                }}
                aria-label={`Open voyage ${rec.id} in Voyage Analysis`}
                className="cursor-pointer border-b border-navy/[0.07] transition-colors hover:bg-ivory-deep/60 focus-visible:bg-ivory-deep/60"
              >
                <td className="max-w-[220px] py-3 pr-4">
                  <Place c={rec.request.origin} index={index} />
                </td>
                <td className="max-w-[220px] py-3 pr-4">
                  <Place c={rec.request.destination} index={index} />
                </td>
                <td className="whitespace-nowrap py-3 pr-4 text-right">
                  <span className="font-mono text-sm tabular-nums text-navy">{fmtNumber(rec.response.total_distance_km, 0)} km</span>
                  <span className="block font-mono text-[11px] tabular-nums text-mist">{fmtNumber(kmToNm(rec.response.total_distance_km), 0)} nmi</span>
                </td>
                <td className="whitespace-nowrap py-3 pr-4 text-sm text-slateblue">{fmtDateTime(rec.createdAt)}</td>
                <td className="py-3">
                  <span className={cx('inline-flex items-center gap-1.5 rounded-sm border px-2 py-0.5 text-[11px] font-medium', st.chip)} title={s.title}>
                    <span className={cx('h-1.5 w-1.5 rounded-full', st.dot)} aria-hidden />
                    {s.label}
                  </span>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="mt-3 text-[11px] text-mist">
        Showing {Math.min(ROWS, history.length)} of {history.length} voyage{history.length === 1 ? '' : 's'} in the recent history · stored in this browser · select a row to open its analysis.
        Port names are the port chosen in the planner during this session, otherwise the nearest listed seaport within 15 km of the requested point.
      </p>
    </div>
  );
}
