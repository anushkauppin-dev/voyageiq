import { useMemo } from 'react';
import type { ReactNode } from 'react';
import { voyageMetrics } from '../../lib/voyageMetrics';
import { ETA_KIND_META, etaKind } from '../../lib/eta';
import { fmtDuration, fmtInt, kmToNm } from '../../lib/format';
import { ColumnChart, HBarChart } from '../charts/BarCharts';
import type { BarDatum, ColumnDatum } from '../charts/BarCharts';
import type { OverviewRoute } from './RouteOverviewMap';

const DAY_MS = 86_400_000;
/** Above this span the activity chart groups by week instead of by day. */
const MAX_DAILY_COLUMNS = 45;

const shortDate = (d: Date) => d.toLocaleDateString(undefined, { day: 'numeric', month: 'short' });
const startOfDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate());

/** Voyages per day (or per week) between the oldest and newest stored voyage. */
function activityColumns(dates: Date[]): { columns: ColumnDatum[]; unit: 'day' | 'week' } {
  if (dates.length === 0) return { columns: [], unit: 'day' };
  const days = dates.map(startOfDay);
  const first = Math.min(...days.map((d) => d.getTime()));
  const last = Math.max(...days.map((d) => d.getTime()));
  const spanDays = Math.round((last - first) / DAY_MS) + 1;
  const unit = spanDays > MAX_DAILY_COLUMNS ? 'week' : 'day';
  const step = unit === 'week' ? 7 : 1;
  const n = Math.ceil(spanDays / step);
  const counts = new Array<number>(n).fill(0);
  for (const d of days) counts[Math.floor(Math.round((d.getTime() - first) / DAY_MS) / step)] += 1;

  const columns = counts.map((count, i) => {
    const start = new Date(first + i * step * DAY_MS);
    const label = unit === 'week' ? `Week of ${shortDate(start)}` : shortDate(start);
    return {
      id: String(start.getTime()),
      label: shortDate(start),
      value: count,
      tooltip: [label, `${count} voyage${count === 1 ? '' : 's'}`],
    };
  });
  return { columns, unit };
}

/**
 * Charts of the voyages still in the recent history: route distance and ETA
 * per voyage, and when they were calculated. Values come straight from the
 * stored backend responses; the same numbers are listed in the Route
 * Efficiency table below.
 */
export function PerformanceAnalytics({ routes, onSelect }: { routes: OverviewRoute[]; onSelect: (id: string) => void }) {
  const rows = useMemo(() => routes.map((r) => ({ r, m: voyageMetrics(r.rec) })), [routes]);

  const distance: BarDatum[] = rows
    .filter(({ m }) => m.navigableKm !== null)
    .map(({ r, m }) => ({
      id: r.rec.id,
      label: `${r.originName} → ${r.destinationName}`,
      value: m.navigableKm!,
      valueLabel: `${fmtInt(m.navigableKm)} km`,
      tooltip: [`${fmtInt(kmToNm(m.navigableKm!))} nm`, m.createdAt ? m.createdAt.toLocaleDateString() : ''].filter(Boolean),
    }));

  const eta: BarDatum[] = rows
    .filter(({ m }) => m.etaHours !== null)
    .map(({ r, m }) => ({
      id: r.rec.id,
      label: `${r.originName} → ${r.destinationName}`,
      value: m.etaHours!,
      valueLabel: fmtDuration(m.etaHours),
      tooltip: [ETA_KIND_META[etaKind(r.rec.response)].short],
    }));

  const { columns, unit } = activityColumns(rows.map(({ m }) => m.createdAt).filter((d): d is Date => d !== null));

  return (
    <div className="mt-5 grid gap-x-10 gap-y-8 lg:grid-cols-2">
      <Chart title="Route distance by voyage" note={missing(distance.length, rows.length, 'a route distance')}>
        <HBarChart data={distance} ariaLabel="Route distance by voyage" onSelect={onSelect} />
      </Chart>
      <Chart title="ETA by voyage" note={missing(eta.length, rows.length, 'an ETA')}>
        <HBarChart data={eta} ariaLabel="ETA by voyage" onSelect={onSelect} />
      </Chart>
      <Chart
        title={unit === 'week' ? 'Voyages calculated per week' : 'Voyages calculated per day'}
        note="Covers the voyages still in the recent history (latest 12), by the date they were calculated."
        className="lg:col-span-2"
      >
        <ColumnChart data={columns} ariaLabel="Voyages calculated over time" />
      </Chart>
    </div>
  );
}

function missing(have: number, total: number, what: string): string | undefined {
  return have < total ? `${total - have} of ${total} voyages have no ${what} and are not shown.` : undefined;
}

function Chart({ title, note, className, children }: { title: string; note?: string; className?: string; children: ReactNode }) {
  return (
    <figure className={className}>
      <figcaption className="mb-3 text-[10px] font-semibold uppercase tracking-[0.2em] text-slateblue">{title}</figcaption>
      {children}
      {note && <p className="mt-2 text-[11px] text-mist">{note}</p>}
    </figure>
  );
}
