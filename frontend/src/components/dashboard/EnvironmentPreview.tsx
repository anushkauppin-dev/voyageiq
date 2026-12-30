import { Link } from 'react-router-dom';
import { ArrowRight } from 'lucide-react';
import type { VoyageRecord } from '../../state/voyageStorage';
import { ENV_FIELDS, envAverages, hasEnvData } from '../../lib/voyageMetrics';
import { fmtNumber } from '../../lib/format';

const PREVIEW_KEYS = ['avg_wind_speed_ms', 'avg_wave_height_m', 'avg_current_velocity_ms', 'avg_sea_surface_temperature_c'];

/**
 * Averages of the environmental snapshots stored with recent voyages. The
 * snapshots were taken when each route was calculated; they are not live
 * conditions or forecasts.
 */
export function EnvironmentPreview({ records }: { records: VoyageRecord[] }) {
  const withData = records.filter(hasEnvData);
  const avg = envAverages(withData);
  const fields = ENV_FIELDS.filter((f) => PREVIEW_KEYS.includes(f.key));

  return (
    <div className="mt-5">
      {withData.length === 0 ? (
        <p className="border border-dashed border-navy/20 p-4 text-sm text-mist">
          None of the recent voyages has stored environmental data (the weather service may have been unavailable when they were calculated).
        </p>
      ) : (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          {fields.map((f) => {
            const a = avg[f.key];
            return (
              <div key={f.key} className="border border-navy/10 bg-white p-4">
                <p className="text-[10px] font-semibold uppercase tracking-[0.18em] text-slateblue">{f.short}</p>
                <p className="mt-2 font-serif text-[26px] font-semibold leading-none tabular-nums text-navy">
                  {a.mean === null ? '—' : fmtNumber(a.mean, f.digits)}
                  <span className="ml-1 font-sans text-xs font-normal text-mist">{a.mean === null ? '' : f.unit}</span>
                </p>
                <p className="mt-2 text-[11px] text-mist">
                  {a.n ? `Mean of ${a.n} voyage${a.n === 1 ? '' : 's'}` : 'No values stored'}
                </p>
              </div>
            );
          })}
        </div>
      )}
      <div className="mt-3 flex flex-wrap items-center justify-between gap-3 text-[11px] text-mist">
        <span>
          Snapshots taken when each route was calculated (Open-Meteo, averaged along the route) · {withData.length} of {records.length} recent voyages have
          data · not live conditions.
        </span>
        <Link to="/environment" className="inline-flex items-center gap-1 font-semibold text-navy underline decoration-sunset decoration-2 underline-offset-4 hover:text-sunset-ink">
          Environmental Insights <ArrowRight className="h-3.5 w-3.5" aria-hidden />
        </Link>
      </div>
    </div>
  );
}
