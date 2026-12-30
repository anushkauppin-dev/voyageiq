import { AlertTriangle, CloudOff, Loader2, Navigation2, RotateCw, Thermometer, Waves, Wind } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import type { RouteETAResponse, WeatherRequestFields } from '../../types/api';
import type { WeatherRetryState } from '../../lib/routeOptions';
import { Badge, Button, Callout, Card } from '../ui/primitives';
import { cx } from '../../lib/cx';
import { envSummary } from '../../lib/voyageMetrics';
import type { BadgeTone } from '../ui/primitives';
import { fmtNumber, isNum, titleCase } from '../../lib/format';

interface Metric {
  key: keyof RouteETAResponse['environmental_summary'];
  label: string;
  unit: string;
  icon: LucideIcon;
  directional?: boolean;
  digits?: number;
}

const METRICS: Metric[] = [
  { key: 'avg_wind_speed_ms', label: 'Average wind speed', unit: 'm/s', icon: Wind },
  { key: 'avg_wind_along_route_ms', label: 'Wind along route', unit: 'm/s', icon: Navigation2, directional: true },
  { key: 'avg_current_velocity_ms', label: 'Average current velocity', unit: 'm/s', icon: Waves, digits: 2 },
  { key: 'avg_current_along_route_ms', label: 'Current along route', unit: 'm/s', icon: Navigation2, directional: true, digits: 2 },
  { key: 'avg_wave_height_m', label: 'Average wave height', unit: 'm', icon: Waves, digits: 2 },
  { key: 'avg_sea_surface_temperature_c', label: 'Sea surface temperature', unit: '°C', icon: Thermometer },
];

const STATUS_TONE: Record<string, BadgeTone> = {
  complete: 'success',
  ok: 'success',
  partial: 'warning',
  unavailable: 'danger',
};

function directionText(v: number): string {
  if (Math.abs(v) < 0.05) return 'negligible';
  return v > 0 ? 'assisting — along the direction of travel' : 'opposing — against the direction of travel';
}

export function EnvironmentalConditions({
  r,
  retry,
  onRetry,
}: {
  r: RouteETAResponse & WeatherRequestFields;
  /** Whether "Retry weather" applies to this route (see weatherRetry). */
  retry?: WeatherRetryState;
  onRetry?: () => void;
}) {
  const pending = r.weather_status === 'pending';
  const env = envSummary(r);
  const sources = Object.entries(r.weather_sources ?? {});

  return (
    <Card
      title="Weather & sea conditions"
      subtitle="Current conditions averaged over the route segments (Open-Meteo)"
      icon={Wind}
      actions={<Badge tone={STATUS_TONE[r.weather_status] ?? 'neutral'}>Weather: {pending ? 'loading…' : r.weather_status}</Badge>}
    >
      <div className="space-y-4">
        {!r.weather_used_in_eta && (
          <Callout tone="info" icon={CloudOff}>
            These conditions are <strong className="text-navy">not used</strong> by the ETA model. They describe the sea state
            along the route right now, not a forecast for the voyage.
          </Callout>
        )}
        {pending && (
          <Callout tone="info" icon={Loader2} title="Loading weather and sea conditions">
            The route, ETA and fuel estimate are already final; these conditions are being fetched from Open-Meteo and
            appear here when ready. Long routes can take up to a minute per route.
            {r.weather_retry_from === 'partial' && ' The values below are from the earlier, partial lookup until the new one finishes.'}
          </Callout>
        )}
        {!pending && !r.weather_available && (
          <Callout tone="warning" icon={AlertTriangle} title="Weather data unavailable">
            No weather or sea conditions could be loaded for this route; the reasons are listed below. The route, ETA and fuel
            estimate are unaffected.
          </Callout>
        )}
        {retry?.show && onRetry && (
          <div className="flex flex-wrap items-center gap-3 rounded-lg border border-line bg-wash px-3 py-2">
            <Button size="sm" icon={RotateCw} disabled={!retry.enabled} onClick={onRetry}>
              Retry weather
            </Button>
            <span className="min-w-0 flex-1 text-xs text-slateblue">
              {retry.note ?? 'Looks up the conditions for this same route again. The route, ETA and fuel estimate are not recalculated.'}
            </span>
          </div>
        )}

        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 xl:grid-cols-3">
          {METRICS.map((m) => {
            const v = env[m.key];
            const has = isNum(v);
            return (
              <div key={m.key} className="rounded-lg border border-line bg-wash p-3">
                <div className="flex items-center gap-1.5 text-[11px] text-mist">
                  <m.icon className="h-3.5 w-3.5 text-sunset-ink" aria-hidden />
                  {m.label}
                </div>
                {has ? (
                  <>
                    <p className="mt-1.5 font-mono text-lg font-semibold tabular-nums text-navy">
                      {m.directional && v > 0 ? '+' : ''}
                      {fmtNumber(v, m.digits ?? 1)}
                      <span className="ml-1 text-xs font-normal text-mist">{m.unit}</span>
                    </p>
                    {m.directional && <p className="text-[11px] text-mist">{directionText(v)}</p>}
                  </>
                ) : (
                  <p className="mt-1.5 text-sm text-mist">{pending ? 'Loading…' : 'Unavailable'}</p>
                )}
              </div>
            );
          })}
        </div>

        <p className="text-[11px] leading-relaxed text-mist">
          Along-route values project the wind/current vector onto the direction of travel: positive means it pushes the vessel
          forward, negative means it opposes it. The route has {r.total_segments} segment{r.total_segments === 1 ? '' : 's'}; each average uses
          only the segments with data (see coverage under Data sources).
        </p>

        {sources.length > 0 && (
          <div>
            <p className="mb-1.5 text-[11px] font-medium uppercase tracking-wider text-mist">Data sources</p>
            <ul className="divide-y divide-line rounded-lg border border-line">
              {sources.map(([name, s]) => (
                <li key={name} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-xs">
                  <span className="text-slateblue">{titleCase(name)}</span>
                  <span className="flex items-center gap-2">
                    {isNum(s.segments_with_data) && (
                      <span className="font-mono text-mist">
                        {s.segments_with_data}/{r.total_segments} segments
                      </span>
                    )}
                    <Badge tone={STATUS_TONE[s.status] ?? 'warning'}>{s.status}</Badge>
                  </span>
                  {s.error && <span className={cx('w-full break-words text-[11px] text-amber-ink')}>{s.error}</span>}
                </li>
              ))}
            </ul>
          </div>
        )}

        {!!r.weather_warnings?.length && (
          <ul className="space-y-1">
            {r.weather_warnings.map((w, i) => (
              <li key={i} className="flex gap-2 text-xs text-amber-ink">
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
                {w}
              </li>
            ))}
          </ul>
        )}
      </div>
    </Card>
  );
}
