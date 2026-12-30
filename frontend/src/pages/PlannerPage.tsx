import { useCallback, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { AlertTriangle, ArrowRight, Clock, Route as RouteIcon, X } from 'lucide-react';
import { RoutePlannerForm } from '../components/planner/RoutePlannerForm';
import { RouteMap } from '../components/map3d/RouteMap';
import type { PickTarget } from '../components/map/VoyageMap';
import { EtaKindBadge } from '../components/voyage/EtaAnalytics';
import { Button, ProgressBar } from '../components/ui/primitives';
import { useVoyage } from '../state/VoyageContext';
import { useBackendStatus } from '../state/BackendStatusContext';
import { useToast } from '../state/ToastContext';
import { ApiError } from '../services/api';
import { BACKEND_FIELD_MAP, EMPTY_FORM, previewPoint, toEtaRequest, validatePlanner } from '../lib/validation';
import type { FieldErrors, PlannerField, PlannerFormValues } from '../lib/validation';
import { applyPreset } from '../data/presets';
import { selectedPortName } from '../services/portSearch';
import type { RoutePreset } from '../data/presets';
import type { Coordinate, RouteETARequest } from '../types/api';
import { fmtDuration, fmtNumber } from '../lib/format';
import { ETA_KIND_META, etaKind, vesselLabel } from '../lib/eta';
import { errorTitle } from '../lib/errors';
import { LIMITATION_LABEL, routeValidation, routingLimitations, ROUTE_VALIDATION_META } from '../lib/routeOptions';

function sameCoords(req: RouteETARequest, v: PlannerFormValues): boolean {
  const o = previewPoint(v.originLat, v.originLon);
  const d = previewPoint(v.destLat, v.destLon);
  return (
    !!o &&
    !!d &&
    o.lat === req.origin.lat &&
    o.lon === req.origin.lon &&
    d.lat === req.destination.lat &&
    d.lon === req.destination.lon
  );
}

export function PlannerPage() {
  const { draft, setDraft, current, isPlanning, planVoyage, cancelPlanning, clearCurrent, lastError } = useVoyage();
  const { state: connection, refresh: refreshStatus } = useBackendStatus();
  const { notify } = useToast();
  const navigate = useNavigate();
  const [errors, setErrors] = useState<FieldErrors>({});
  const [pickTarget, setPickTarget] = useState<PickTarget | null>(null);
  const [submitError, setSubmitError] = useState<ApiError | null>(lastError);

  const onChange = useCallback(
    (field: PlannerField, value: string | number) => {
      setDraft((d) => ({ ...d, [field]: value }));
      setErrors((e) => {
        if (!e[field]) return e;
        const next = { ...e };
        delete next[field];
        return next;
      });
    },
    [setDraft],
  );

  const setPoint = useCallback(
    (target: PickTarget, lat: number, lon: number) => {
      setDraft((d) =>
        target === 'origin' ? { ...d, originLat: String(lat), originLon: String(lon) } : { ...d, destLat: String(lat), destLon: String(lon) },
      );
      setErrors((e) => {
        const next = { ...e };
        if (target === 'origin') {
          delete next.originLat;
          delete next.originLon;
        } else {
          delete next.destLat;
          delete next.destLon;
        }
        return next;
      });
    },
    [setDraft],
  );

  const onPick = useCallback(
    (target: PickTarget, c: Coordinate) => {
      setPoint(target, c.lat, c.lon);
      setPickTarget(null);
    },
    [setPoint],
  );

  const onSwap = () =>
    setDraft((d) => ({ ...d, originLat: d.destLat, originLon: d.destLon, destLat: d.originLat, destLon: d.originLon }));

  const onApplyPreset = (p: RoutePreset) => {
    setDraft((d) => applyPreset(d, p));
    setErrors({});
    setSubmitError(null);
  };

  const onReset = () => {
    setDraft(EMPTY_FORM);
    setErrors({});
    setSubmitError(null);
    setPickTarget(null);
    clearCurrent();
  };

  const onSubmit = async () => {
    setPickTarget(null);
    const v = validatePlanner(draft);
    setErrors(v);
    if (Object.keys(v).length > 0) return;
    setSubmitError(null);
    try {
      const rec = await planVoyage(toEtaRequest(draft));
      const r = rec.response;
      notify(
        'success',
        'Route generated',
        `${fmtNumber(r.total_distance_km, 1)} km · ETA ${fmtDuration(r.eta_hours)} (${ETA_KIND_META[etaKind(r)].short})`,
      );
    } catch (e) {
      const err = e instanceof ApiError ? e : new ApiError('http', String(e));
      if (err.kind === 'aborted') {
        notify('info', 'Route request cancelled');
        return;
      }
      setSubmitError(err);
      if (err.kind === 'network' || err.kind === 'timeout' || err.kind === 'server') refreshStatus();
      if (err.kind === 'validation') {
        const mapped: FieldErrors = {};
        for (const [path, msg] of Object.entries(err.fieldErrors)) {
          const f = BACKEND_FIELD_MAP[path];
          if (f) mapped[f] = msg;
        }
        setErrors(mapped);
      }
      notify('error', errorTitle(err), err.message);
    }
  };

  const originPt = useMemo(() => previewPoint(draft.originLat, draft.originLon), [draft.originLat, draft.originLon]);
  const destPt = useMemo(() => previewPoint(draft.destLat, draft.destLon), [draft.destLat, draft.destLon]);
  // Names of the selected ports, re-read whenever the coordinates change (port search or example route).
  const originName = originPt ? selectedPortName(draft.originLat, draft.originLon) : undefined;
  const destName = destPt ? selectedPortName(draft.destLat, draft.destLon) : undefined;
  const r = current?.response;
  const stale = current ? !sameCoords(current.request, draft) : false;
  const limited = !!current && routingLimitations(current).length > 0;

  return (
    <div className="flex flex-col lg:h-full lg:flex-row">
      {/* Form panel */}
      <aside className="shrink-0 border-line bg-white lg:h-full lg:w-[420px] lg:overflow-y-auto lg:border-r">
        <div className="px-4 pt-5 lg:px-5">
          <h1 className="text-lg font-semibold text-navy">Route Planner</h1>
          <p className="mt-1 text-xs leading-relaxed text-mist">
            Enter where the voyage starts and ends and what kind of vessel is sailing. VoyageIQ computes a navigable sea route and
            estimates the time of arrival.
          </p>
          <div className="mt-5">
            <RoutePlannerForm
              values={draft}
              errors={errors}
              onChange={onChange}
              onSetPoint={setPoint}
              onSwap={onSwap}
              onApplyPreset={onApplyPreset}
              onReset={onReset}
              onSubmit={onSubmit}
              onCancel={cancelPlanning}
              isPlanning={isPlanning}
              pickTarget={pickTarget}
              onPickTarget={setPickTarget}
              backendOffline={connection === 'offline'}
            />
          </div>
        </div>
      </aside>

      {/* Map */}
      <section className="relative h-[65vh] min-h-[380px] shrink-0 lg:h-auto lg:min-h-0 lg:flex-1 lg:shrink">
        {isPlanning && (
          <div className="absolute inset-x-0 top-0 z-[600]">
            <ProgressBar />
          </div>
        )}
        <div className="absolute inset-0">
        <RouteMap
          className="h-full w-full"
          origin={originPt}
          destination={destPt}
          originName={originName}
          destinationName={destName}
          route={r?.coordinates}
          routeLabel={r ? `${limited ? LIMITATION_LABEL : routeValidation(r) === 'passed' ? 'Navigable route' : ROUTE_VALIDATION_META[routeValidation(r)].long} · ${fmtNumber(r.total_distance_km, 1)} km` : undefined}
          traversedChokepoints={r?.traversed_chokepoints}
          pickTarget={pickTarget}
          onPick={onPick}
        />
        </div>

        {/* Error banner */}
        {submitError && !isPlanning && (
          <div className="absolute left-3 right-14 top-3 z-[550] sm:left-1/2 sm:right-auto sm:w-[460px] sm:-translate-x-1/2">
            <div className="fade-up flex gap-3 rounded-lg border border-brick/40 bg-white p-3 shadow-xl" role="alert">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-brick" aria-hidden />
              <div className="min-w-0 flex-1 text-xs">
                <p className="font-semibold text-brick">{errorTitle(submitError)}</p>
                <p className="mt-0.5 break-words text-slateblue">{submitError.message}</p>
                {submitError.kind === 'route' && (
                  <p className="mt-1 text-mist">Try moving the point off the coast into open water, or choose another location.</p>
                )}
              </div>
              <button type="button" onClick={() => setSubmitError(null)} className="h-fit rounded p-0.5 text-mist hover:text-navy" aria-label="Dismiss error">
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        )}

        {/* Result summary */}
        {r && current && !isPlanning && (
          <div className="absolute bottom-4 left-3 right-3 z-[550] sm:left-auto sm:right-14 sm:w-[400px]">
            <div className="fade-up rounded-md border border-line-strong bg-white p-4 shadow-2xl">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="text-[11px] uppercase tracking-wider text-mist">Voyage {r.voyage_id}</p>
                  <p className="mt-0.5 text-sm font-medium text-navy">{vesselLabel(r.vessel_type)}</p>
                </div>
                <EtaKindBadge r={r} />
              </div>
              <div className="mt-3 grid grid-cols-2 gap-3">
                <div>
                  <p className="flex items-center gap-1 text-[11px] text-mist">
                    <RouteIcon className="h-3 w-3" aria-hidden /> Distance
                  </p>
                  <p className="font-mono text-lg font-semibold tabular-nums text-navy">
                    {fmtNumber(r.total_distance_km, 1)} <span className="text-xs font-normal text-mist">km</span>
                  </p>
                </div>
                <div>
                  <p className="flex items-center gap-1 text-[11px] text-mist">
                    <Clock className="h-3 w-3" aria-hidden /> ETA
                  </p>
                  <p className="font-mono text-lg font-semibold tabular-nums text-sunset-ink">{fmtDuration(r.eta_hours)}</p>
                </div>
              </div>
              {r.speed_source === 'estimated' && (
                <p className="mt-2 text-[11px] text-amber-ink">
                  Based on a default speed, which ran well short of real Baltic voyage times in tests. Enter your planned speed.
                </p>
              )}
              {routeValidation(r) !== 'passed' && (
                <p className="mt-2 text-[11px] font-medium text-brick">
                  {ROUTE_VALIDATION_META[routeValidation(r)].long}: do not rely on this route.
                </p>
              )}
              {limited && (
                <p className="mt-2 text-[11px] font-medium text-brick">{LIMITATION_LABEL}: this is not a realistic route. Details in voyage analysis.</p>
              )}
              {stale && (
                <p className="mt-2 text-[11px] text-amber-ink">The coordinates changed since this route was generated. Generate again to update.</p>
              )}
              <div className="mt-3 flex gap-2">
                <Button variant="primary" size="sm" className="flex-1" onClick={() => navigate('/voyage')}>
                  Open voyage analysis <ArrowRight className="h-3.5 w-3.5" aria-hidden />
                </Button>
                <Button size="sm" variant="ghost" onClick={clearCurrent}>
                  Clear route
                </Button>
              </div>
            </div>
          </div>
        )}
      </section>
    </div>
  );
}

