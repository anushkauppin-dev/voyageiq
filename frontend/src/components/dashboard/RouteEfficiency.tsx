import { useMemo } from 'react';
import type { ReactNode } from 'react';
import { Calculator } from 'lucide-react';
import { summarize, voyageMetrics } from '../../lib/voyageMetrics';
import { fmtDuration, fmtInt, fmtNumber } from '../../lib/format';
import type { OverviewRoute } from './RouteOverviewMap';

const ratio = (v: number | null) => (v === null ? '—' : `${fmtNumber(v, 2)}×`);
const pct = (v: number | null) => (v === null ? '—' : `${v >= 0 ? '+' : '−'}${fmtNumber(Math.abs(v), 1)} %`);

/**
 * Route geometry compared with the straight line between the requested ports,
 * plus the backend's fuel intensity. These are calculated from stored data and
 * describe the planned route, not how a vessel actually performed.
 */
export function RouteEfficiency({ routes }: { routes: OverviewRoute[] }) {
  const recs = useMemo(() => routes.map((r) => r.rec), [routes]);
  const s = useMemo(() => summarize(recs), [recs]);
  const rows = useMemo(() => routes.map((r) => ({ r, m: voyageMetrics(r.rec) })), [routes]);

  return (
    <div className="mt-5 space-y-5">
      <div className="grid gap-3 sm:grid-cols-3">
        <Tile label="Average detour ratio" value={ratio(s.meanDetour)} note={`Navigable ÷ straight-line distance · ${s.detourN} of ${s.count} voyages`} />
        <Tile
          label="Average extra distance"
          value={s.meanDetour === null ? '—' : pct((s.meanDetour - 1) * 100)}
          note="How much longer the sea route is than the straight line"
        />
        <Tile
          label="Average fuel per nm"
          value={s.meanFuelPerNm === null ? '—' : `${fmtNumber(s.meanFuelPerNm, 1)} kg`}
          note={s.fuelN ? `Engineering estimate · ${s.fuelN} of ${s.count} voyages` : 'No voyage has an available fuel estimate'}
        />
      </div>

      <div className="relative overflow-x-auto">
        <table className="w-full min-w-[720px] border-collapse text-left text-sm">
          <caption className="sr-only">Route efficiency per voyage</caption>
          <thead>
            <tr className="border-b border-navy/15 text-[10px] font-semibold uppercase tracking-[0.16em] text-slateblue">
              <th scope="col" className="py-2.5 pr-4 font-semibold">Voyage</th>
              <th scope="col" className="py-2.5 pr-4 text-right font-semibold">Navigable</th>
              <th scope="col" className="py-2.5 pr-4 text-right font-semibold">Straight line</th>
              <th scope="col" className="py-2.5 pr-4 text-right font-semibold">Detour</th>
              <th scope="col" className="py-2.5 pr-4 text-right font-semibold">Extra</th>
              <th scope="col" className="py-2.5 pr-4 text-right font-semibold">ETA</th>
              <th scope="col" className="py-2.5 text-right font-semibold">Fuel / nm</th>
            </tr>
          </thead>
          <tbody className="font-mono text-[12.5px] tabular-nums text-navy">
            {rows.map(({ r, m }) => (
              <tr key={r.rec.id} className="border-b border-navy/[0.07]">
                <th scope="row" className="max-w-[240px] truncate py-2.5 pr-4 font-sans text-sm font-medium" title={`${r.originName} → ${r.destinationName}`}>
                  {r.originName} → {r.destinationName}
                </th>
                <td className="py-2.5 pr-4 text-right">{m.navigableKm !== null ? `${fmtInt(m.navigableKm)} km` : '—'}</td>
                <td className="py-2.5 pr-4 text-right">{m.straightKm !== null ? `${fmtInt(m.straightKm)} km` : '—'}</td>
                <td className="py-2.5 pr-4 text-right">{ratio(m.detourRatio)}</td>
                <td className="py-2.5 pr-4 text-right">{pct(m.extraPct)}</td>
                <td className="py-2.5 pr-4 text-right">{fmtDuration(m.etaHours)}</td>
                <td className="py-2.5 text-right">{m.fuelPerNmKg !== null ? `${fmtNumber(m.fuelPerNmKg, 1)} kg` : '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="max-w-4xl text-[11px] leading-relaxed text-mist">
        <strong className="font-semibold text-slateblue">Calculated, not measured.</strong> Straight line is the great-circle distance between the
        requested origin and destination; navigable is the backend route distance; detour = navigable ÷ straight line. Fuel per nm is the
        backend&rsquo;s engineering estimate (shown only when the backend marked it available). ETA is the backend&rsquo;s prediction or baseline.
      </p>
    </div>
  );
}

function Tile({ label, value, note }: { label: string; value: ReactNode; note: string }) {
  return (
    <div className="border border-navy/10 bg-white p-4">
      <p className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.18em] text-slateblue">
        <Calculator className="h-3 w-3 text-sunset-ink" aria-hidden /> {label}
      </p>
      <p className="mt-2 font-serif text-[28px] font-semibold leading-none tabular-nums text-navy">{value}</p>
      <p className="mt-2 text-[11px] leading-snug text-mist">{note}</p>
    </div>
  );
}
