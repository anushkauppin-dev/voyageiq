import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, CloudOff, CloudSun, Info } from 'lucide-react';
import { useVoyage } from '../state/VoyageContext';
import { ENV_FIELDS, allKnownVoyages, envAverages, envValue, hasEnvData } from '../lib/voyageMetrics';
import type { EnvField } from '../lib/voyageMetrics';
import { placeName, usePortIndex } from '../lib/voyagePlaces';
import { fmtDateTime, fmtNumber, titleCase } from '../lib/format';
import { cx } from '../lib/cx';
import { PageHeader } from '../components/layout/PageHeader';
import { Callout, EmptyState } from '../components/ui/primitives';
import { HBarChart } from '../components/charts/BarCharts';

/** Unsigned fields can be compared as bars; signed along-route values are listed in the table only. */
const COMPARABLE = ENV_FIELDS.filter((f) => !f.directional && f.key !== 'avg_sea_surface_temperature_c');

const fmtEnv = (f: EnvField, v: number | null) => (v === null ? '—' : `${f.directional && v > 0 ? '+' : ''}${fmtNumber(v, f.digits)} ${f.unit}`);

/**
 * Environmental snapshots stored with calculated voyages. Each snapshot is
 * what the backend fetched from Open-Meteo when the route was calculated,
 * averaged over the route segments. They are not live weather or forecasts.
 */
export function EnvironmentPage() {
  const { history, saved } = useVoyage();
  const voyages = useMemo(() => allKnownVoyages(history, saved), [history, saved]);
  const index = usePortIndex(voyages.length > 0);
  const withData = voyages.filter(hasEnvData);
  const avg = useMemo(() => envAverages(withData), [withData]);
  const [metric, setMetric] = useState<EnvField['key']>(COMPARABLE[0].key);
  const field = ENV_FIELDS.find((f) => f.key === metric)!;

  const named = voyages.map((rec) => {
    const o = placeName(rec.request.origin, index);
    const d = placeName(rec.request.destination, index);
    return { rec, label: `${o.name ?? o.detail} → ${d.name ?? d.detail}` };
  });

  const bars = named
    .map(({ rec, label }) => ({ rec, label, v: envValue(rec, metric) }))
    .filter((x): x is { rec: typeof x.rec; label: string; v: number } => x.v !== null && x.v >= 0)
    .map(({ rec, label, v }) => ({ id: rec.id, label, value: v, valueLabel: fmtEnv(field, v), tooltip: [`Calculated ${fmtDateTime(rec.createdAt)}`] }));

  return (
    <div className="mx-auto max-w-[1320px] space-y-8 px-5 pb-8 pt-3 lg:px-10">
      <PageHeader eyebrow="Insights" title="Environmental Insights">
        Sea and weather conditions recorded with the voyages stored in this browser ({history.length} in history, {saved.length} saved).
      </PageHeader>

      <Callout tone="info" icon={Info} title="Snapshots, not live weather">
        Each value is a <strong className="text-navy">snapshot</strong> the backend took from Open-Meteo when that route was calculated, averaged over
        the route&rsquo;s segments. They are not current conditions and not a forecast for a voyage, and they are not used in the ETA or the fuel
        estimate.
      </Callout>

      {voyages.length === 0 ? (
        <EmptyState
          icon={CloudSun}
          title="No stored voyages"
          action={
            <Link to="/plan" className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-sunset px-4 text-sm font-semibold text-navy hover:bg-sunset-600">
              Plan a route <ArrowRight className="h-4 w-4" aria-hidden />
            </Link>
          }
        >
          Environmental snapshots appear here once routes have been calculated.
        </EmptyState>
      ) : withData.length === 0 ? (
        <EmptyState icon={CloudOff} title="No environmental data stored">
          None of the {voyages.length} stored voyages has environmental values; the weather service may have been unavailable when they were
          calculated.
        </EmptyState>
      ) : (
        <>
          {/* Averages */}
          <section aria-labelledby="env-avg">
            <h2 id="env-avg" className="text-[10px] font-semibold uppercase tracking-[0.2em] text-slateblue">
              Averages across {withData.length} voyage{withData.length === 1 ? '' : 's'} with data
            </h2>
            <div className="mt-3 grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
              {ENV_FIELDS.map((f) => {
                const a = avg[f.key];
                return (
                  <div key={f.key} className="rounded-lg border border-line bg-white p-4">
                    <p className="text-[11px] text-mist">{f.label}</p>
                    <p className="mt-1.5 font-mono text-lg font-semibold tabular-nums text-navy">{fmtEnv(f, a.mean)}</p>
                    <p className="mt-1 text-[11px] text-mist">
                      {a.n ? `${a.n} voyage${a.n === 1 ? '' : 's'}${a.n > 1 ? ` · ${fmtEnv(f, a.min)} to ${fmtEnv(f, a.max)}` : ''}` : 'No values stored'}
                    </p>
                  </div>
                );
              })}
            </div>
            <p className="mt-2 text-[11px] text-mist">
              Along-route values are signed: + means wind or current in the direction of travel, − against it.
            </p>
          </section>

          {/* Comparison */}
          <section aria-labelledby="env-compare" className="rounded-lg border border-line bg-white p-5">
            <div className="flex flex-wrap items-end justify-between gap-3">
              <h2 id="env-compare" className="font-serif text-lg font-semibold text-navy">
                Compare voyages
              </h2>
              <div className="flex flex-wrap gap-1.5" role="radiogroup" aria-label="Measure to compare">
                {COMPARABLE.map((f) => (
                  <button
                    key={f.key}
                    type="button"
                    role="radio"
                    aria-checked={metric === f.key}
                    onClick={() => setMetric(f.key)}
                    className={cx(
                      'rounded-full border px-3 py-1 text-xs font-medium transition-colors',
                      metric === f.key ? 'border-navy bg-navy text-sail' : 'border-line-strong text-slateblue hover:border-navy',
                    )}
                  >
                    {f.short}
                  </button>
                ))}
              </div>
            </div>
            <p className="mt-1 text-xs text-mist">
              {field.label} ({field.unit}) per voyage · {bars.length} of {voyages.length} voyages have a value
            </p>
            <div className="mt-4">
              {bars.length ? <HBarChart data={bars} ariaLabel={`${field.label} by voyage`} /> : <p className="text-sm text-mist">No voyage has this value.</p>}
            </div>
          </section>

          {/* Table (all values, including signed ones) */}
          <section aria-labelledby="env-table">
            <h2 id="env-table" className="text-[10px] font-semibold uppercase tracking-[0.2em] text-slateblue">
              All snapshots
            </h2>
            <div className="mt-3 overflow-x-auto rounded-lg border border-line bg-white">
              <table className="w-full min-w-[980px] border-collapse text-left text-sm">
                <caption className="sr-only">Environmental snapshot per voyage</caption>
                <thead>
                  <tr className="border-b border-line bg-wash text-[10px] font-semibold uppercase tracking-[0.12em] text-slateblue">
                    <th scope="col" className="px-4 py-2.5 font-semibold">Voyage</th>
                    {ENV_FIELDS.map((f) => (
                      <th key={f.key} scope="col" className="px-3 py-2.5 text-right font-semibold">
                        {f.short} <span className="normal-case tracking-normal text-mist">({f.unit})</span>
                      </th>
                    ))}
                    <th scope="col" className="px-3 py-2.5 font-semibold">Weather data</th>
                  </tr>
                </thead>
                <tbody className="font-mono text-[12.5px] tabular-nums text-navy">
                  {named.map(({ rec, label }) => (
                    <tr key={rec.id} className="border-b border-line last:border-0">
                      <th scope="row" className="max-w-[240px] px-4 py-2.5 font-sans font-medium">
                        <span className="block truncate" title={label}>
                          {label}
                        </span>
                        <span className="block text-[11px] font-normal text-mist">{fmtDateTime(rec.createdAt)}</span>
                      </th>
                      {ENV_FIELDS.map((f) => {
                        const v = envValue(rec, f.key);
                        return (
                          <td key={f.key} className="px-3 py-2.5 text-right">
                            {v === null ? '—' : `${f.directional && v > 0 ? '+' : ''}${fmtNumber(v, f.digits)}`}
                          </td>
                        );
                      })}
                      <td className="px-3 py-2.5 font-sans text-xs text-slateblue">{titleCase(rec.response.weather_status ?? 'unknown')}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="mt-2 text-[11px] text-mist">— means the backend returned no value for that measure.</p>
          </section>
        </>
      )}
    </div>
  );
}
