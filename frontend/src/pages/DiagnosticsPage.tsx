import { useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { AlertTriangle, Braces, Bug, ChevronDown, Cpu, Play, ShieldCheck, Square } from 'lucide-react';
import { api, ApiError } from '../services/api';
import type { Coordinate, RefinementLevel, RouteDebugResponse, RouteRequest } from '../types/api';
import { useVoyage } from '../state/VoyageContext';
import { useToast } from '../state/ToastContext';
import { useBackendStatus } from '../state/BackendStatusContext';
import { VoyageMap } from '../components/map/VoyageMap';
import { TextField, SelectField } from '../components/ui/Field';
import { Badge, Button, Callout, Card, EmptyState, KV, KVList, ProgressBar, Stat } from '../components/ui/primitives';
import { cx } from '../lib/cx';
import { fmtInt, fmtNumber } from '../lib/format';
import { previewPoint } from '../lib/validation';
import { errorTitle } from '../lib/errors';
import { RoutingIntelligence } from '../components/dashboard/RoutingIntelligence';

interface DebugRun {
  request: RouteRequest;
  response: RouteDebugResponse;
  elapsedMs: number;
}

/** Last diagnostics run, kept while navigating between pages. */
let lastRun: DebugRun | null = null;

export function DiagnosticsPage() {
  const { current, draft } = useVoyage();
  const { notify } = useToast();
  const { refresh: refreshStatus } = useBackendStatus();

  const seed: RouteRequest | null = lastRun?.request ?? current?.request ?? null;
  const [form, setForm] = useState({
    originLat: seed ? String(seed.origin.lat) : draft.originLat,
    originLon: seed ? String(seed.origin.lon) : draft.originLon,
    destLat: seed ? String(seed.destination.lat) : draft.destLat,
    destLon: seed ? String(seed.destination.lon) : draft.destLon,
    level: (seed?.refinement_level ?? draft.refinementLevel) as RefinementLevel,
  });
  const [run, setRun] = useState<DebugRun | null>(lastRun);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [showCoarse, setShowCoarse] = useState(true);
  const [showRaw, setShowRaw] = useState(false);
  const ctrlRef = useRef<AbortController | null>(null);

  const origin = previewPoint(form.originLat, form.originLon);
  const destination = previewPoint(form.destLat, form.destLon);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (loading) return;
    if (!origin || !destination) {
      setError(new ApiError('validation', 'Enter valid coordinates: latitude −90…90 and longitude −180…180.'));
      return;
    }
    const request: RouteRequest = { origin, destination, refinement_level: form.level };
    const ctrl = new AbortController();
    ctrlRef.current = ctrl;
    setLoading(true);
    setError(null);
    const t0 = performance.now();
    try {
      const response = await api.routeDebug(request, { signal: ctrl.signal });
      const next = { request, response, elapsedMs: performance.now() - t0 };
      lastRun = next;
      setRun(next);
      if (!response.route_found) notify('error', 'No route found', response.error_detail ?? undefined);
    } catch (err) {
      const apiErr = err instanceof ApiError ? err : new ApiError('http', String(err));
      if (apiErr.kind !== 'aborted') {
        setError(apiErr);
        if (apiErr.kind === 'network' || apiErr.kind === 'timeout' || apiErr.kind === 'server') refreshStatus();
        notify('error', errorTitle(apiErr), apiErr.message);
      }
    } finally {
      setLoading(false);
      ctrlRef.current = null;
    }
  };

  const loadFromVoyage = () => {
    if (!current) return;
    const q = current.request;
    setForm({
      originLat: String(q.origin.lat),
      originLon: String(q.origin.lon),
      destLat: String(q.destination.lat),
      destLon: String(q.destination.lon),
      level: q.refinement_level,
    });
  };

  const res = run?.response;
  const dbg = res?.debug ?? null;
  const routeOrigin: Coordinate | null = run ? run.request.origin : origin;
  const routeDest: Coordinate | null = run ? run.request.destination : destination;
  const coarseKm = dbg?.coarse_distance_km;

  return (
    <div className="mx-auto max-w-[1400px] space-y-5 px-4 pb-6 pt-2 lg:px-6">
      <div>
        <div className="flex items-center gap-2">
          <h1 className="text-xl font-semibold text-navy">Route diagnostics</h1>
          <Badge tone="neutral">Advanced</Badge>
        </div>
        <p className="mt-1 max-w-3xl text-xs leading-relaxed text-mist">
          Runs the routing engine through <code className="font-mono text-slateblue">POST /route/debug</code> and shows the graph
          sizes, the coarse global path, the refined route and its land-crossing validation. Intended for technical users. No ETA is
          computed here.
        </p>
      </div>

      <div className="grid gap-5 xl:grid-cols-[340px_minmax(0,1fr)]">
        {/* Input */}
        <Card title="Request" icon={Bug} actions={current ? <Button size="sm" variant="ghost" onClick={loadFromVoyage}>Use current voyage</Button> : undefined}>
          <form onSubmit={submit} noValidate className="space-y-3">
            <div className="grid grid-cols-2 gap-2.5">
              <TextField label="Origin lat" required inputMode="decimal" value={form.originLat} onChange={(e) => setForm({ ...form, originLat: e.target.value })} />
              <TextField label="Origin lon" required inputMode="decimal" value={form.originLon} onChange={(e) => setForm({ ...form, originLon: e.target.value })} />
              <TextField label="Dest. lat" required inputMode="decimal" value={form.destLat} onChange={(e) => setForm({ ...form, destLat: e.target.value })} />
              <TextField label="Dest. lon" required inputMode="decimal" value={form.destLon} onChange={(e) => setForm({ ...form, destLon: e.target.value })} />
            </div>
            <SelectField label="Refinement level" required value={form.level} onChange={(e) => setForm({ ...form, level: Number(e.target.value) as RefinementLevel })}>
              <option value={1}>1 · Coarse</option>
              <option value={2}>2 · Medium</option>
              <option value={3}>3 · High</option>
            </SelectField>
            <div className="flex gap-2 pt-1">
              {loading ? (
                <>
                  <Button variant="primary" className="flex-1" loading disabled>
                    Running…
                  </Button>
                  <Button icon={Square} onClick={() => ctrlRef.current?.abort()}>
                    Cancel
                  </Button>
                </>
              ) : (
                <Button type="submit" variant="primary" icon={Play} className="flex-1">
                  Run diagnostics
                </Button>
              )}
            </div>
            {error && (
              <Callout tone="danger" icon={AlertTriangle} title={errorTitle(error)}>
                {error.message}
              </Callout>
            )}
          </form>

          {res && (
            <label className="mt-4 flex items-center gap-2 border-t border-line pt-4 text-xs text-slateblue">
              <input type="checkbox" checked={showCoarse} onChange={(e) => setShowCoarse(e.target.checked)} className="accent-navy" />
              Show coarse global route on map
            </label>
          )}
        </Card>

        {/* Map */}
        <Card title="Debug map" subtitle="Refined route (solid) and coarse global path (dashed), as returned" bodyClassName="p-0">
          <div className="relative">
            {loading && (
              <div className="absolute inset-x-0 top-0 z-[600]">
                <ProgressBar />
              </div>
            )}
            <VoyageMap
              className="h-[380px] rounded-b-md sm:h-[440px]"
              origin={routeOrigin}
              destination={routeDest}
              route={res?.route_found ? res.coordinates : null}
              routeLabel="Refined route"
              secondaryRoute={showCoarse && dbg?.coarse_route ? dbg.coarse_route : null}
              secondaryLabel="Coarse global route"
              traversedChokepoints={res?.traversed_chokepoints}
              showWaypoints
            />
          </div>
        </Card>
      </div>

      {!res ? (
        <Card>
          <EmptyState icon={Cpu} title="No diagnostics yet">
            Run a request to inspect the routing engine's internals.
          </EmptyState>
        </Card>
      ) : (
        <>
          {!res.route_found && (
            <Callout tone="danger" icon={AlertTriangle} title="Route not found">
              {res.error_detail ?? 'The routing engine did not return a route.'}
            </Callout>
          )}

          <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
            <Stat label="Global nodes" value={fmtInt(res.global_nodes_count)} />
            <Stat label="Global edges" value={fmtInt(res.global_edges_count)} />
            <Stat label="Regional nodes" value={fmtInt(res.regional_nodes_count)} />
            <Stat label="Regional edges" value={fmtInt(res.regional_edges_count)} />
            <Stat label="Level reached" value={`${res.refinement_level_reached}`} unit={`/ ${run!.request.refinement_level}`} />
            <Stat
              label="Compute time"
              value={dbg?.computation_time_ms !== undefined ? fmtNumber(dbg.computation_time_ms / 1000, 2) : '—'}
              unit="s"
              hint={`Round trip ${fmtNumber(run!.elapsedMs / 1000, 2)} s`}
            />
          </div>

          <div className="grid gap-5 xl:grid-cols-2">
            <Card title="Routing summary" icon={Cpu}>
              <KVList>
                <KV label="Route found">
                  <Badge tone={res.route_found ? 'success' : 'danger'}>{res.route_found ? 'Yes' : 'No'}</Badge>
                </KV>
                <KV label="Refined distance" mono>
                  {fmtNumber(res.total_distance_km, 2)} km
                </KV>
                {coarseKm !== undefined && (
                  <KV label="Coarse global distance" mono>
                    {fmtNumber(coarseKm, 2)} km
                  </KV>
                )}
                {coarseKm !== undefined && coarseKm > 0 && res.route_found && (
                  <KV label="Refinement saving" mono>
                    {fmtNumber(coarseKm - res.total_distance_km, 1)} km ({fmtNumber(((coarseKm - res.total_distance_km) / coarseKm) * 100, 1)}%)
                  </KV>
                )}
                <KV label="Refined route points" mono>
                  {fmtInt(res.coordinates.length)}
                </KV>
                {dbg?.coarse_route && (
                  <KV label="Coarse route points" mono>
                    {fmtInt(dbg.coarse_route.length)}
                  </KV>
                )}
                {dbg?.direct_line_of_sight !== undefined && (
                  <KV label="Direct line of sight">
                    <Badge tone={dbg.direct_line_of_sight ? 'sea' : 'neutral'}>{dbg.direct_line_of_sight ? 'Yes — graphs skipped' : 'No'}</Badge>
                  </KV>
                )}
                <KV label="Chokepoints">
                  {res.traversed_chokepoints.length ? (
                    <span className="flex flex-wrap justify-end gap-1">
                      {res.traversed_chokepoints.map((c) => (
                        <Badge key={c} tone="warning" className="whitespace-normal">
                          {c}
                        </Badge>
                      ))}
                    </span>
                  ) : (
                    <span className="text-mist">None</span>
                  )}
                </KV>
              </KVList>
              {res.warnings.length > 0 && (
                <ul className="mt-3 space-y-1">
                  {res.warnings.map((w, i) => (
                    <li key={i} className="flex gap-2 text-xs text-amber-ink">
                      <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden /> {w}
                    </li>
                  ))}
                </ul>
              )}
            </Card>

            <Card title="Geometric validation" icon={ShieldCheck} subtitle="Land-crossing check of the refined route">
              {dbg?.validation_report ? (
                <KVList>
                  <KV label="Valid">
                    <Badge tone={dbg.validation_report.is_valid ? 'success' : 'danger'}>{dbg.validation_report.is_valid ? 'Valid' : 'Invalid'}</Badge>
                  </KV>
                  <KV label="Segments checked" mono>
                    {fmtInt(dbg.validation_report.segment_count)}
                  </KV>
                  <KV label="Invalid segments" mono>
                    {fmtInt(dbg.validation_report.invalid_segments.length)}
                  </KV>
                  <KV label="Validated distance" mono>
                    {fmtNumber(dbg.validation_report.total_distance_km, 2)} km
                  </KV>
                  {dbg.validation_report.error && <KV label="Error">{dbg.validation_report.error}</KV>}
                </KVList>
              ) : (
                <p className="text-xs text-mist">
                  {dbg?.direct_line_of_sight
                    ? 'Not reported: the backend used a direct line-of-sight route.'
                    : 'The backend did not return a validation report for this request.'}
                </p>
              )}
            </Card>
          </div>

          <Card title="Raw response" icon={Braces} bodyClassName="p-0">
            <button
              type="button"
              onClick={() => setShowRaw((s) => !s)}
              aria-expanded={showRaw}
              className="flex w-full items-center justify-between px-4 py-3 text-xs text-slateblue hover:text-navy"
            >
              JSON returned by /route/debug
              <ChevronDown className={cx('h-4 w-4 transition-transform', showRaw && 'rotate-180')} aria-hidden />
            </button>
            {showRaw && (
              <pre className="max-h-[480px] overflow-auto border-t border-line p-4 font-mono text-[11px] leading-relaxed text-slateblue">
                {JSON.stringify(res, null, 2)}
              </pre>
            )}
          </Card>
        </>
      )}

      {/* Moved here from the dashboard: live capability status of the routing engine. */}
      <Card title="Routing engine capabilities" icon={Cpu} subtitle="Live status from GET / (supported functionality) and GET /health" bodyClassName="p-0">
        <RoutingIntelligence />
      </Card>
    </div>
  );
}
