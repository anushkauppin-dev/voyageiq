import { AlertTriangle, Archive, Fuel, Info, ListChecks, Ruler } from 'lucide-react';
import type { RouteETAResponse } from '../../types/api';
import { Badge, Callout, Card, KV, KVList } from '../ui/primitives';
import { cx } from '../../lib/cx';
import { fmtDuration, isNum } from '../../lib/format';
import { FUEL_SCOPE_LABELS, fuelState, fuelUnavailableMeta } from '../../lib/fuel';

/**
 * Fuel analysis for a voyage: shows the backend's engineering fuel estimate
 * exactly as returned by /route/eta. Nothing is calculated or defaulted here.
 */

/** Shows a backend value without re-rounding (the backend already rounds to 3 significant figures). */
function fmtValue(v: number | null | undefined): string {
  return isNum(v) ? v.toLocaleString('en-US', { maximumFractionDigits: 3 }) : '—';
}

function isRange(x: unknown): x is [number, number] {
  return Array.isArray(x) && x.length === 2 && isNum(x[0]) && isNum(x[1]);
}

function TransparencyNotice() {
  return (
    <div className="rounded-lg border border-line border-l-4 border-l-sunset bg-white px-4 py-3">
      <p className="text-xs font-semibold uppercase tracking-[0.12em] text-navy">
        Engineering estimate — not measured fuel consumption
      </p>
      <p className="mt-1 text-xs leading-relaxed text-slateblue">
        <span className="font-semibold text-navy">Not a trained ML model.</span> VoyageIQ fuel figures come from the published ICCT/IMO
        bottom-up method, using the route distance, the ETA, and the vessel's engine power and maximum speed. No measured fuel data
        was available to train or validate it.
      </p>
    </div>
  );
}

function Metric({ label, value, unit, hint }: { label: string; value: string; unit: string; hint?: string }) {
  return (
    <div className="min-w-0 rounded-lg border border-line bg-white p-3">
      <p className="text-[11px] font-medium uppercase tracking-wider text-mist">{label}</p>
      <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-navy">
        {value} <span className="text-xs font-normal text-mist">{unit}</span>
      </p>
      {hint && <p className="mt-0.5 text-[11px] text-mist">{hint}</p>}
    </div>
  );
}

function RangeRow({
  label,
  range,
  scale,
  central,
  emptyText,
}: {
  label: string;
  range: [number, number] | null;
  scale: [number, number] | null;
  central: number | null | undefined;
  emptyText: string;
}) {
  const pos = (v: number) => (scale && scale[1] > scale[0] ? ((v - scale[0]) / (scale[1] - scale[0])) * 100 : 50);
  return (
    <div>
      <div className="flex items-baseline justify-between gap-3 text-xs">
        <span className="text-slateblue">{label}</span>
        {range ? (
          <span className="font-mono tabular-nums text-navy">
            {fmtValue(range[0])} – {fmtValue(range[1])} t
          </span>
        ) : (
          <span className="text-mist">Not computed</span>
        )}
      </div>
      {range ? (
        <div className="relative mt-1.5 h-2 rounded-full bg-navy/5" aria-hidden>
          <div
            className="absolute inset-y-0 rounded-full bg-slateblue/35"
            style={{ left: `${pos(range[0])}%`, width: `${Math.max(pos(range[1]) - pos(range[0]), 1)}%` }}
          />
          {isNum(central) && (
            <div className="absolute -top-1 h-4 w-[3px] -translate-x-1/2 rounded bg-sunset" style={{ left: `${pos(central)}%` }} />
          )}
        </div>
      ) : (
        <p className="mt-1 text-[11px] text-mist">{emptyText}</p>
      )}
    </div>
  );
}

function TextList({ items, tone }: { items: string[]; tone: 'warning' | 'neutral' }) {
  return (
    <ul className="space-y-1.5">
      {items.map((t, i) => (
        <li key={i} className={cx('flex gap-2 text-xs leading-relaxed', tone === 'warning' ? 'text-amber-ink' : 'text-slateblue')}>
          {tone === 'warning' ? (
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
          ) : (
            <span className="mt-[7px] h-1 w-1 shrink-0 rounded-full bg-slateblue" aria-hidden />
          )}
          <span className="min-w-0">{t}</span>
        </li>
      ))}
    </ul>
  );
}

function FuelEstimate({ r }: { r: RouteETAResponse }) {
  const u = r.fuel_uncertainty ?? null;
  const assumption = isRange(u?.assumption_range_tonnes) ? u.assumption_range_tonnes : null;
  const withEta = isRange(u?.range_including_eta_error_tonnes) ? u.range_including_eta_error_tonnes : null;
  const ends = [...(assumption ?? []), ...(withEta ?? []), ...(isNum(r.fuel_consumption_tonnes) ? [r.fuel_consumption_tonnes] : [])];
  const scale: [number, number] | null = ends.length ? [Math.min(...ends), Math.max(...ends)] : null;

  const main = r.fuel_main_engine_tonnes;
  const aux = r.fuel_auxiliary_tonnes;
  const auxIncluded = isNum(aux);
  const mainShare = isNum(main) && auxIncluded && main + aux > 0 ? (main / (main + aux)) * 100 : 100;
  const warnings = r.fuel_warnings ?? [];
  const assumptions = r.fuel_assumptions ?? [];
  const etaError = u?.eta_relative_error_used;

  return (
    <div className="space-y-5">
      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        {/* A. Summary + B. Engines */}
        <div className="space-y-4">
          <div className="rounded-lg border border-line border-t-[3px] border-t-sunset bg-white p-4">
            <p className="text-[11px] font-medium uppercase tracking-wider text-mist">Estimated fuel for this voyage</p>
            <p className="mt-1 font-mono text-3xl font-semibold tabular-nums text-navy">
              {fmtValue(r.fuel_consumption_tonnes)} <span className="text-base font-normal text-mist">t</span>
            </p>
            <p className="mt-1 font-mono text-xs tabular-nums text-mist">{fmtValue(r.fuel_consumption_kg)} kg</p>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <Metric label="Per nautical mile" value={fmtValue(r.fuel_consumption_per_nm)} unit="kg/nm" />
            <Metric label="Per hour" value={fmtValue(r.fuel_consumption_per_hour)} unit="kg/h" />
          </div>

          <div className="rounded-lg border border-line p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-[11px] font-medium uppercase tracking-wider text-mist">Engine breakdown</p>
              <Badge tone={r.fuel_scope === 'main_and_auxiliary_engines' ? 'neutral' : 'warning'}>
                {r.fuel_scope ? (FUEL_SCOPE_LABELS[r.fuel_scope] ?? r.fuel_scope) : 'Scope not reported'}
              </Badge>
            </div>
            <div className="mt-3 flex h-2.5 overflow-hidden rounded-full bg-navy/5" aria-hidden>
              <div className="h-full bg-navy" style={{ width: `${mainShare}%` }} />
              {auxIncluded && <div className="h-full flex-1 bg-sunset" />}
            </div>
            <KVList>
              <KV
                label={
                  <span className="flex items-center gap-1.5">
                    <span className="h-2 w-2 rounded-full bg-navy" aria-hidden /> Main engine
                  </span>
                }
                mono
              >
                {fmtValue(main)} t
              </KV>
              <KV
                label={
                  <span className="flex items-center gap-1.5">
                    <span className={cx('h-2 w-2 rounded-full', auxIncluded ? 'bg-sunset' : 'bg-line-strong')} aria-hidden />{' '}
                    Auxiliary engines
                  </span>
                }
                mono={auxIncluded}
              >
                {auxIncluded ? `${fmtValue(aux)} t` : <span className="text-xs text-amber-ink">Not included — see warnings</span>}
              </KV>
            </KVList>
            <p className="mt-1 text-[11px] text-mist">Boilers, manoeuvring and port time are not included.</p>
          </div>
        </div>

        {/* C. Uncertainty + inputs used */}
        <div className="space-y-4">
          <div className="rounded-lg border border-line p-4">
            <p className="text-[11px] font-medium uppercase tracking-wider text-mist">Uncertainty</p>
            <p className="mt-0.5 text-[11px] text-mist">Indicative ranges, not statistical confidence intervals.</p>
            <div className="mt-3 space-y-4">
              <RangeRow
                label="Low – high from the method's assumptions"
                range={assumption}
                scale={scale}
                central={r.fuel_consumption_tonnes}
                emptyText="The backend did not return this range."
              />
              <RangeRow
                label="Range including ETA error"
                range={withEta}
                scale={scale}
                central={r.fuel_consumption_tonnes}
                emptyText="Not computed for this ETA: its typical error is unknown (for example, an ETA from a speed you supplied)."
              />
            </div>
            <p className="mt-3 flex items-center gap-1.5 text-[11px] text-mist">
              <span className="h-3 w-[3px] rounded bg-sunset" aria-hidden /> Central estimate
            </p>
            {u?.interpretation && <p className="mt-3 text-[11px] leading-relaxed text-mist">{u.interpretation}</p>}
          </div>

          <div className="rounded-lg border border-line px-4 py-1">
            <KVList>
              <KV label="Voyage duration used" mono>
                {isNum(r.fuel_duration_hours_used) ? `${fmtDuration(r.fuel_duration_hours_used)} (${fmtValue(r.fuel_duration_hours_used)} h)` : '—'}
              </KV>
              <KV label="Average speed used" mono>
                {isNum(r.fuel_average_speed_knots_used) ? `${fmtValue(r.fuel_average_speed_knots_used)} kn` : '—'}
              </KV>
              <KV label="ETA error allowed for" mono>
                {isNum(etaError) ? `± ${fmtValue(Math.round(etaError * 1000) / 10)} %` : 'Not included'}
              </KV>
              <KV label="Outside calibration range">
                {r.fuel_outside_calibration_range ? <Badge tone="warning">Yes</Badge> : <span className="text-mist">No</span>}
              </KV>
              <KV label="Weather used in fuel">{r.weather_used_in_fuel ? 'Yes' : <span className="text-mist">No</span>}</KV>
              <KV label="Method version" mono>
                {r.fuel_model_version ?? '—'}
              </KV>
            </KVList>
          </div>
        </div>
      </div>

      {/* D. Explanation */}
      <div className="grid gap-5 lg:grid-cols-2">
        <div>
          <p className="mb-2 flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wider text-mist">
            <AlertTriangle className="h-3.5 w-3.5" aria-hidden /> Warnings ({warnings.length})
          </p>
          {warnings.length ? <TextList items={warnings} tone="warning" /> : <p className="text-xs text-mist">No warnings for this estimate.</p>}
        </div>
        <div>
          <p className="mb-2 flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wider text-mist">
            <ListChecks className="h-3.5 w-3.5" aria-hidden /> Assumptions
          </p>
          {assumptions.length ? <TextList items={assumptions} tone="neutral" /> : <p className="text-xs text-mist">None reported.</p>}
        </div>
      </div>
      {r.fuel_estimation_method && (
        <p className="flex gap-2 border-t border-line pt-3 text-[11px] leading-relaxed text-mist">
          <Ruler className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
          <span>
            <span className="font-medium text-slateblue">Method: </span>
            {r.fuel_estimation_method}
          </span>
        </p>
      )}
    </div>
  );
}

function FuelUnavailable({ r }: { r: RouteETAResponse }) {
  const meta = fuelUnavailableMeta(r.fuel_unavailable_reason);
  const warnings = r.fuel_warnings ?? [];
  return (
    <div className="space-y-3">
      <Callout tone="warning" icon={AlertTriangle} title={`No fuel estimate: ${meta.title}`}>
        {warnings.length > 0 && (
          <ul className="mt-1 space-y-1">
            {warnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        )}
        {meta.action && <p className="mt-2 font-medium text-navy">{meta.action}</p>}
      </Callout>
      <p className="text-[11px] text-mist">
        Reason code from the backend: <code className="font-mono text-slateblue">{r.fuel_unavailable_reason ?? 'not given'}</code>
        {r.fuel_outside_calibration_range && ' · inputs outside the calibration range'}
      </p>
    </div>
  );
}

export function FuelAnalysis({ r }: { r: RouteETAResponse }) {
  const state = fuelState(r);
  return (
    <Card
      title="Fuel analysis"
      subtitle="Estimated fuel burned on this voyage"
      icon={Fuel}
      actions={
        state === 'available' ? (
          <Badge tone="neutral">Engineering estimate</Badge>
        ) : state === 'unavailable' ? (
          <Badge tone="warning">Unavailable</Badge>
        ) : (
          <Badge tone="neutral">Not recorded</Badge>
        )
      }
    >
      <div className="space-y-5">
        <TransparencyNotice />
        {state === 'available' && <FuelEstimate r={r} />}
        {state === 'unavailable' && <FuelUnavailable r={r} />}
        {state === 'not_recorded' && (
          <Callout tone="info" icon={Archive} title="Fuel was not recorded for this voyage">
            This voyage was saved before VoyageIQ showed fuel estimates, so its stored result contains no fuel data. Use{' '}
            <span className="font-medium text-navy">Edit in planner</span> and generate the route again to get a fuel estimate.
          </Callout>
        )}
        {state !== 'available' && (
          <p className="flex gap-2 text-[11px] leading-relaxed text-mist">
            <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
            {state === 'unavailable'
              ? 'No fuel figures are shown because the backend did not return an estimate.'
              : 'No fuel figures are shown because none were stored with this voyage.'}{' '}
            VoyageIQ never fills in a value itself.
          </p>
        )}
      </div>
    </Card>
  );
}
