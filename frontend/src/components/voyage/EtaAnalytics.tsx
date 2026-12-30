import { AlertTriangle, BrainCircuit, Calculator, CloudOff, Gauge, Info, User } from 'lucide-react';
import type { RouteETAResponse } from '../../types/api';
import { Badge, Callout, Card, KV, KVList } from '../ui/primitives';
import type { BadgeTone } from '../ui/primitives';
import {
  DISTANCE_BASIS_LABELS,
  ETA_KIND_META,
  FALLBACK_REASON_LABELS,
  SPEED_SOURCE_LABELS,
  etaKind,
  labelOr,
} from '../../lib/eta';
import type { EtaKind } from '../../lib/eta';
import { fmtDateTime, fmtDuration, fmtNumber } from '../../lib/format';

const KIND_STYLE: Record<EtaKind, { tone: BadgeTone; icon: typeof Info }> = {
  ml: { tone: 'violet', icon: BrainCircuit },
  user_speed: { tone: 'sea', icon: User },
  baseline: { tone: 'warning', icon: Calculator },
};

export function EtaKindBadge({ r }: { r: Pick<RouteETAResponse, 'prediction_source' | 'speed_source'> }) {
  const kind = etaKind(r);
  const s = KIND_STYLE[kind];
  return (
    <Badge tone={s.tone}>
      <s.icon className="h-3 w-3" aria-hidden />
      {ETA_KIND_META[kind].short}
    </Badge>
  );
}

function YesNo({ value, warn }: { value: boolean; warn?: boolean }) {
  return value ? <Badge tone={warn ? 'warning' : 'neutral'}>Yes</Badge> : <span className="text-mist">No</span>;
}

interface Props {
  r: RouteETAResponse;
  /** ISO departure used for the arrival estimate (request departure_time or request time). */
  departureIso: string;
  departureIsExplicit: boolean;
}

export function EtaAnalytics({ r, departureIso, departureIsExplicit }: Props) {
  const kind = etaKind(r);
  const meta = ETA_KIND_META[kind];
  const arrival = new Date(new Date(departureIso).getTime() + r.eta_hours * 3_600_000).toISOString();
  const showFallback =
    r.fallback_reason &&
    r.fallback_reason !== 'user_provided_speed' &&
    !(r.fallback_reason === 'input_outside_training_range' && r.outside_training_range);

  return (
    <Card title="ETA analytics" subtitle="How the estimated voyage duration was produced for the generated route" icon={Gauge} actions={<EtaKindBadge r={r} />}>
      <div className="grid gap-5 lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)]">
        {/* Headline */}
        <div className="space-y-4">
          <div className="rounded-lg border border-line bg-wash p-4">
            <p className="text-[11px] font-medium uppercase tracking-wider text-mist">{meta.label}</p>
            <p className="mt-1 font-mono text-3xl font-semibold tabular-nums text-navy">{fmtDuration(r.eta_hours)}</p>
            <p className="mt-1 font-mono text-xs tabular-nums text-mist">
              {fmtNumber(r.eta_hours, 2)} h · {fmtNumber(r.eta_days, 2)} days
            </p>
            <p className="mt-3 text-xs leading-relaxed text-mist">{meta.description}</p>
          </div>

          <div className="rounded-lg border border-line bg-wash p-4 text-xs">
            <p className="text-mist">
              {departureIsExplicit ? 'Planned departure' : 'Departure assumed at request time'}
            </p>
            <p className="mt-0.5 text-navy">{fmtDateTime(departureIso)}</p>
            <p className="mt-2 text-mist">Estimated arrival</p>
            <p className="mt-0.5 text-sm font-medium text-sunset-ink">{fmtDateTime(arrival)}</p>
          </div>

          {r.outside_training_region && (
            <Callout tone="warning" icon={AlertTriangle} title="Outside the model's training region">
              {kind === 'ml'
                ? 'The route endpoints lie outside the Baltic Sea area covered by the AIS voyages the model was trained on. Treat this ETA as an extrapolation.'
                : 'The ML model was trained on Baltic Sea voyages only. This ETA is a formula estimate, not a model prediction.'}
            </Callout>
          )}
          {r.outside_training_range && (
            <Callout tone="warning" icon={AlertTriangle} title="Inputs outside the training range">
              The route distance or a vessel value is outside the range the ML model was trained on, so this ETA uses the baseline
              speed estimate. See the ETA notes.
            </Callout>
          )}
          {showFallback && (
            <Callout tone="info" icon={Info} title="Why the baseline was used">
              {labelOr(FALLBACK_REASON_LABELS, r.fallback_reason)}
            </Callout>
          )}
          {!r.weather_used_in_eta && (
            <Callout tone="info" icon={CloudOff}>
              Weather is <strong className="text-navy">not</strong> an input to this ETA. Conditions are shown for information only.
            </Callout>
          )}
        </div>

        {/* Provenance */}
        <div>
          <KVList>
            <KV label="Prediction source">
              <span className="font-mono">{r.prediction_source}</span>
            </KV>
            <KV label="Speed source">{labelOr(SPEED_SOURCE_LABELS, r.speed_source)}</KV>
            <KV label="Speed over the route" mono>
              {fmtNumber(r.speed_knots, 2)} kn
            </KV>
            {r.predicted_effective_speed_knots !== null && (
              <KV label="ML effective speed (straight line)" mono>
                {fmtNumber(r.predicted_effective_speed_knots, 2)} kn
              </KV>
            )}
            <KV label="Model version" mono>
              {r.model_version ?? <span className="text-mist">—</span>}
            </KV>
            <KV label="Model variant">
              {r.model_variant ? <Badge tone="neutral">{r.model_variant}</Badge> : <span className="text-mist">—</span>}
            </KV>
            <KV label="ETA distance basis">
              <span title={DISTANCE_BASIS_LABELS[r.eta_distance_basis] ?? r.eta_distance_basis}>
                {r.eta_distance_basis === 'straight_line' ? 'Straight line' : r.eta_distance_basis === 'navigable_route' ? 'Sea route' : r.eta_distance_basis}
              </span>
            </KV>
            <KV label="ETA distance" mono>
              {r.eta_distance_km !== null ? `${fmtNumber(r.eta_distance_km, 1)} km` : '—'}
            </KV>
            <KV label="Outside training range">
              {kind === 'ml' || r.outside_training_range ? <YesNo value={r.outside_training_range} warn /> : <span className="text-mist">Not assessed</span>}
            </KV>
            <KV label="Outside training region">
              {kind === 'ml' || r.outside_training_region ? <YesNo value={r.outside_training_region} warn /> : <span className="text-mist">Not assessed</span>}
            </KV>
            <KV label="Fallback reason">
              {r.fallback_reason ? <span className="font-mono text-xs">{r.fallback_reason}</span> : <span className="text-mist">None</span>}
            </KV>
            <KV label="Weather used in ETA">
              <YesNo value={r.weather_used_in_eta} />
            </KV>
          </KVList>

          {r.eta_distance_basis === 'straight_line' && (
            <p className="mt-3 text-[11px] leading-relaxed text-mist">
              The ML model predicts an effective speed over the straight-line distance between the route endpoints. The speed over
              the route is the route distance divided by that predicted duration.
            </p>
          )}

          {!!r.eta_notes?.length && (
            <div className="mt-4">
              <p className="mb-1.5 text-[11px] font-medium uppercase tracking-wider text-mist">ETA notes</p>
              <ul className="space-y-1.5">
                {r.eta_notes.map((n, i) => (
                  <li key={i} className="flex gap-2 text-xs leading-relaxed text-slateblue">
                    <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-mist" aria-hidden />
                    {n}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </div>
    </Card>
  );
}
