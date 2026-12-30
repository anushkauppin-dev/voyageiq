import { Link, useNavigate } from 'react-router-dom';
import { ArrowRight, CheckCircle2, Compass, FileDown, History, Pencil, Plus, Ship } from 'lucide-react';
import { useVoyage } from '../state/VoyageContext';
import { useToast } from '../state/ToastContext';
import { RouteMap } from '../components/map3d/RouteMap';
import { VoyageStats } from '../components/voyage/VoyageStats';
import { EtaAnalytics } from '../components/voyage/EtaAnalytics';
import { FuelAnalysis } from '../components/voyage/FuelAnalysis';
import { EnvironmentalConditions } from '../components/voyage/EnvironmentalConditions';
import { RouteDetails } from '../components/voyage/RouteDetails';
import { SaveRouteButton } from '../components/voyage/SaveRouteButton';
import { Badge, Button, Card, EmptyState } from '../components/ui/primitives';
import { fmtCoord, fmtDateTime, fmtNumber } from '../lib/format';
import { vesselLabel } from '../lib/eta';
import { selectedPortName } from '../services/portSearch';
import { NoValidatedRoute, RouteOptions } from '../components/voyage/RouteOptions';
import { LIMITATION_LABEL, routingLimitations, routeOptionName, routeValidation, ROUTE_OPTION_COLORS, ROUTE_VALIDATION_META, weatherRetry } from '../lib/routeOptions';
import { MAP_COLORS } from '../theme';

export function VoyagePage() {
  const { current, history, saved, clearCurrent, selectRouteOption, retryWeather } = useVoyage();
  const { notify } = useToast();
  const navigate = useNavigate();
  const selectRoute = (index: number) => {
    if (!selectRouteOption(index)) notify('error', 'Could not switch route', 'Browser storage refused the change, so the route shown was not changed.');
  };

  if (!current) {
    return (
      <div className="mx-auto max-w-3xl space-y-6 px-4 pb-10 pt-4">
        <Card>
          <EmptyState
            icon={Compass}
            title="No voyage selected"
            action={
              <Link to="/plan">
                <Button variant="primary" icon={Plus}>
                  Plan a route
                </Button>
              </Link>
            }
          >
            Generate a route in the planner, or open a stored voyage from Voyage History or Saved Routes, to see its map, ETA analytics and
            sea conditions.
          </EmptyState>
        </Card>
        {(history.length > 0 || saved.length > 0) && (
          <div className="flex flex-wrap justify-center gap-3 text-sm">
            {history.length > 0 && (
              <Link to="/history" className="inline-flex items-center gap-1.5 font-semibold text-navy underline decoration-sunset decoration-2 underline-offset-4 hover:text-sunset-ink">
                <History className="h-4 w-4" aria-hidden /> Voyage History ({history.length}) <ArrowRight className="h-3.5 w-3.5" aria-hidden />
              </Link>
            )}
            {saved.length > 0 && (
              <Link to="/saved" className="inline-flex items-center gap-1.5 font-semibold text-navy underline decoration-sunset decoration-2 underline-offset-4 hover:text-sunset-ink">
                Saved Routes ({saved.length}) <ArrowRight className="h-3.5 w-3.5" aria-hidden />
              </Link>
            )}
          </div>
        )}
      </div>
    );
  }

  const { request: req, response: r, options } = current;
  const departureIso = req.departure_time ?? current.createdAt;
  const sel = options?.selected ?? 0;
  // Only a route that passed the land-crossing validation is called "navigable".
  const validation = routeValidation(r);
  const limited = routingLimitations(current).length > 0;
  const routeKind = limited ? LIMITATION_LABEL : validation === 'passed' ? 'Navigable route' : ROUTE_VALIDATION_META[validation].long;
  const otherRoutes = options
    ? options.routes
        .map((o, i) => ({ key: String(i), coords: o.coordinates, color: ROUTE_OPTION_COLORS[i], label: `${routeOptionName(i)} · ${o.route_option.label}` }))
        .filter((_, i) => i !== sel)
    : undefined;

  return (
    <div className="mx-auto max-w-[1400px] space-y-5 px-4 pb-6 pt-2 lg:px-6">
      {/* Header */}
      <div className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-semibold text-navy">Voyage analysis</h1>
            <Badge tone="success">
              <CheckCircle2 className="h-3 w-3" aria-hidden /> Route found
            </Badge>
            <Badge tone="neutral" className="font-mono">
              {r.voyage_id}
            </Badge>
          </div>
          <p className="mt-1.5 text-xs text-mist">
            <Ship className="mr-1 inline h-3.5 w-3.5 align-[-2px]" aria-hidden />
            {vesselLabel(r.vessel_type)} · {fmtCoord(req.origin)} → {fmtCoord(req.destination)} · generated {fmtDateTime(current.createdAt)}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <SaveRouteButton id={current.id} />
          <Button size="sm" icon={Pencil} onClick={() => navigate('/plan')}>
            Edit in planner
          </Button>
          {/* Only rendered for a successful route (this branch has a current voyage with route_found). */}
          <Button
            size="sm"
            variant="primary"
            icon={FileDown}
            disabled={!r.route_found || r.coordinates.length < 2}
            onClick={() => navigate(`/report/${encodeURIComponent(current.id)}?print=1`)}
          >
            Download Captain&rsquo;s Voyage Report
          </Button>
          <Button
            size="sm"
            variant="ghost"
            icon={Plus}
            onClick={() => {
              clearCurrent();
              navigate('/plan');
            }}
          >
            New route
          </Button>
        </div>
      </div>

      {/* Several routes, a single route with a known limitation or discarded candidates to explain, or a route without a passed land-crossing validation. */}
      {options && (options.routes.length > 1 || !!options.limitations?.length || !!options.discarded?.length || options.routes.some((o) => routeValidation(o) !== 'passed')) && (
        <RouteOptions options={options} onSelect={selectRoute} />
      )}

      {/* A voyage stored without route options (older single-route flow) whose route has no passed validation. */}
      {!options && validation !== 'passed' && <NoValidatedRoute routes={[r]} />}

      <VoyageStats r={r} />

      <Card title="Route map" subtitle={`${fmtNumber(r.total_distance_km, 1)} km ${limited ? 'route · known routing limitation, not a realistic route' : validation === 'passed' ? 'navigable route' : `route · ${ROUTE_VALIDATION_META[validation].long.toLowerCase()}`} · ${r.coordinates.length} route points from the backend routing engine`} bodyClassName="p-0">
        <RouteMap
          className="h-[380px] rounded-b-md sm:h-[460px]"
          origin={req.origin}
          destination={req.destination}
          originName={selectedPortName(req.origin.lat, req.origin.lon)}
          destinationName={selectedPortName(req.destination.lat, req.destination.lon)}
          route={r.coordinates}
          routeLabel={`${options ? `${routeOptionName(sel)} · ` : ''}${routeKind} · ${fmtNumber(r.total_distance_km, 1)} km`}
          routeColor={options ? ROUTE_OPTION_COLORS[sel] : MAP_COLORS.route}
          otherRoutes={otherRoutes}
          onSelectOtherRoute={(k) => selectRoute(Number(k))}
          traversedChokepoints={r.traversed_chokepoints}
          showWaypoints
        />
      </Card>

      <EtaAnalytics r={r} departureIso={departureIso} departureIsExplicit={!!req.departure_time} />

      <FuelAnalysis r={r} />

      <div className="grid gap-5 xl:grid-cols-2">
        <EnvironmentalConditions
          r={r}
          retry={options?.routes[sel] ? weatherRetry(options.routes[sel]) : undefined}
          onRetry={() => {
            if (!retryWeather(sel)) notify('info', 'Weather not retried', 'This route is already waiting for weather, or a retry is not possible right now.');
          }}
        />
        <RouteDetails req={req} r={r} />
      </div>
    </div>
  );
}
