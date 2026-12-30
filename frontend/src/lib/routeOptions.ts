import type { RouteOptionResponse, RouteOptionsComparison, RouteWeatherFields, WeatherRequestFailure, WeatherRequestFields } from '../types/api';
import type { VoyageRecord, VoyageRouteOptions } from '../state/voyageStorage';
import { MAP_COLORS } from '../theme';
import { fmtDuration, fmtInt } from './format';

/** Fixed colour per route option (route A keeps the usual route orange). */
export const ROUTE_OPTION_COLORS = [MAP_COLORS.route, '#2F6DB3', '#8A4FB8'] as const;
export const ROUTE_OPTION_LETTERS = ['A', 'B', 'C'] as const;

export const routeOptionName = (i: number) => `Route ${ROUTE_OPTION_LETTERS[i] ?? i + 1}`;

export const hasFuel = (r: RouteOptionResponse) => r.fuel_prediction_available && r.fuel_consumption_tonnes != null;

/** Index of the route with the shortest final distance (the backend's flag, or the minimum for older voyages). */
export function shortestIndex(routes: RouteOptionResponse[]): number {
  const flagged = routes.findIndex((r) => r.route_option.is_shortest);
  if (flagged >= 0) return flagged;
  return routes.reduce((best, r, i) => (r.total_distance_km < routes[best].total_distance_km ? i : best), 0);
}

/**
 * Which figures can be compared across the routes. From the backend; for voyages
 * stored before the backend reported it, derived the same way from the stored values.
 */
export function routeComparison(options: Pick<VoyageRouteOptions, 'routes' | 'comparison'>): RouteOptionsComparison {
  if (options.comparison) return options.comparison;
  const rs = options.routes;
  const many = rs.length > 1;
  const navigable = rs.every((r) => r.eta_distance_basis === 'navigable_route');
  const sameSource = new Set(rs.map((r) => `${r.prediction_source}|${r.speed_source}`)).size === 1;
  const etaComparable = many && navigable && sameSource;
  return {
    eta_basis: navigable && sameSource ? (rs[0].speed_source === 'user_provided' ? 'planned_speed' : 'vessel_type_speed') : 'mixed',
    eta_comparable: etaComparable,
    fuel_comparable: etaComparable && rs.every(hasFuel),
    environment_comparable: many && rs.every((r) => r.weather_status === 'complete'),
    notes: [],
  };
}

export interface RouteRecommendation {
  index: number;
  /** Facts supporting the recommended route, one per line. */
  reasons: string[];
  /** When another route could be the better choice. */
  considerations: string[];
  /** The rule used, what was compared, and what was not. */
  basis: string;
}

const pct = (a: number, b: number) => Math.round((Math.abs(a - b) / b) * 100);

/**
 * Land-crossing validation of a stored route, as the backend reported it:
 *  - passed:     route_option.validation is exactly "passed";
 *  - flagged:    the backend flagged it ("flagged", or, for a route stored without route
 *                options, the backend's flagged-segments notice in its warnings);
 *  - unverified: no validation result is stored, or a value VoyageIQ does not recognise.
 * Only "passed" counts as validated; nothing is assumed for older records.
 */
export type RouteValidation = 'passed' | 'flagged' | 'unverified';

/** Notice the routing engine adds to `warnings` when the refined route fails its land-crossing check. */
const BACKEND_FLAGGED_NOTICE = 'flagged during rigorous edge validation';

export function routeValidation(r: { route_option?: { validation?: string | null } | null; warnings?: string[] | null }): RouteValidation {
  const v = r.route_option?.validation;
  if (v === 'passed') return 'passed';
  if (v === 'flagged') return 'flagged';
  if (v == null && (r.warnings ?? []).some((w) => w.includes(BACKEND_FLAGGED_NOTICE))) return 'flagged';
  return 'unverified';
}

export const ROUTE_VALIDATION_META: Record<RouteValidation, { label: string; long: string; tone: 'success' | 'warning' | 'neutral'; sentence: string }> = {
  passed: { label: 'Passed', long: 'Land-crossing validation passed', tone: 'success', sentence: 'passed the land-crossing validation' },
  flagged: { label: 'Land-crossing warning', long: 'Land-crossing warning', tone: 'warning', sentence: 'was flagged by the land-crossing validation (part of it may cross land)' },
  unverified: { label: 'Not verified', long: 'Land-crossing validation not verified', tone: 'neutral', sentence: 'has no land-crossing validation result stored' },
};

/**
 * Known routing limitations the backend reported for a voyage (antimeridian, Panama).
 * Such a route can pass the land-crossing check and still not be a realistic route.
 */
export const routingLimitations = (rec: { options?: { limitations?: string[] } | null }): string[] =>
  (rec.options?.limitations ?? []).map((t) => t.replace(/^Known routing limitation:\s*/, ''));

export const LIMITATION_LABEL = 'Known routing limitation';

/** "This route …" sentence for a route's validation, naming an unrecognised backend value. */
export function validationSentence(r: Parameters<typeof routeValidation>[0]): string {
  const v = routeValidation(r);
  const raw = r.route_option?.validation;
  return v === 'unverified' && raw ? `has a land-crossing validation result VoyageIQ does not recognise (“${raw}”)` : ROUTE_VALIDATION_META[v].sentence;
}

/**
 * Transparent default rule, not an ML choice: the shortest final navigable
 * distance among the routes that passed the land-crossing validation. Travel
 * time and fuel are cited only when the backend reports them as comparable
 * (same speed basis for every route). All numbers come from the backend.
 *
 * Only routes whose validation is "passed" are eligible. Returns null when no
 * route passed (flagged or unverified only): then no route is recommended.
 */
export function recommendRoute(routes: RouteOptionResponse[], comparison?: RouteOptionsComparison): RouteRecommendation | null {
  if (routes.length === 0) return null;
  const cmp = comparison ?? routeComparison({ routes });
  const all = routes.map((r, i) => ({ r, i }));
  const eligible = all.filter(({ r }) => routeValidation(r) === 'passed');
  if (eligible.length === 0) return null;
  const best = eligible.reduce((a, c) => (c.r.total_distance_km < a.r.total_distance_km ? c : a)).i;
  const b = routes[best];
  const others = all.filter(({ i }) => i !== best);

  const compared = [
    'navigable distance',
    ...(cmp.eta_comparable ? ['travel time at the same speed'] : []),
    ...(cmp.fuel_comparable ? ['fuel engineering estimate'] : []),
  ];
  const basis =
    'Default rule, not an ML choice: the shortest navigable distance among the routes that passed the land-crossing validation. ' +
    `Compared: ${compared.join(', ')}. ` +
    (cmp.eta_comparable ? '' : 'Travel time is not compared because the ETAs do not use the same speed basis. ') +
    (cmp.fuel_comparable ? '' : 'Fuel is not compared. ') +
    'Environmental snapshots, canal fees, waiting time, traffic and security risk are not part of the comparison.';

  if (others.length === 0) {
    return { index: best, reasons: ['It is the only genuinely different navigable route found for this voyage.'], considerations: [], basis };
  }

  const reasons: string[] = [];
  const nextKm = Math.min(...others.map(({ r }) => r.total_distance_km));
  if (nextKm > b.total_distance_km) {
    reasons.push(
      `Shortest navigable distance: ${fmtInt(b.total_distance_km)} km, ${fmtInt(nextKm - b.total_distance_km)} km (${pct(nextKm, b.total_distance_km)}%) less than the next route.`,
    );
  }
  if (cmp.eta_comparable) {
    const nextEta = Math.min(...others.map(({ r }) => r.eta_hours));
    if (nextEta > b.eta_hours) {
      reasons.push(`Shortest estimated time at the same speed: about ${fmtDuration(b.eta_hours)}, ${fmtDuration(nextEta - b.eta_hours)} less than the next route.`);
    }
  }
  if (cmp.fuel_comparable) {
    const nextFuel = Math.min(...others.map(({ r }) => r.fuel_consumption_tonnes ?? Infinity));
    if ((b.fuel_consumption_tonnes ?? Infinity) < nextFuel) {
      reasons.push(
        `Lowest fuel engineering estimate: about ${fmtInt(b.fuel_consumption_tonnes)} t, ${fmtInt(nextFuel - (b.fuel_consumption_tonnes ?? 0))} t less than the next route.`,
      );
    }
  }
  if (reasons.length === 0) {
    reasons.push(
      eligible.length === 1
        ? 'It is the only route that passed the land-crossing validation.'
        : 'It has the shortest navigable distance of the routes that passed validation.',
    );
  }

  const considerations: string[] = [];
  for (const { r, i } of others) {
    const v = routeValidation(r);
    if (v === 'flagged') {
      considerations.push(`${routeOptionName(i)} was flagged by the land-crossing validation, so it is not recommended.`);
      continue;
    }
    if (v === 'unverified') {
      considerations.push(`${routeOptionName(i)} ${validationSentence(r)}, so it is not recommended.`);
      continue;
    }
    const avoided = b.traversed_chokepoints.filter((c) => !r.traversed_chokepoints.includes(c));
    if (avoided.length === 0) continue;
    const extraKm = r.total_distance_km - b.total_distance_km;
    const time = cmp.eta_comparable ? ` and ${r.eta_hours >= b.eta_hours ? '+' : '−'}${fmtDuration(Math.abs(r.eta_hours - b.eta_hours))}` : '';
    considerations.push(
      `${routeOptionName(i)} avoids ${avoided.join(', ')} for ${extraKm >= 0 ? '+' : '−'}${fmtInt(Math.abs(extraKm))} km${time}. Choose it if that passage is closed, congested or judged unsafe for this voyage.`,
    );
  }
  return { index: best, reasons, considerations, basis };
}

// ---- Two-phase flow: weather arrives after the routes (POST /route/analysis) ----

/** Same wording as the backend's compare_route_results. */
const ENV_INCOMPLETE_NOTE =
  'Environmental snapshots are incomplete for at least one route, so they are shown per route but not compared.';

export const isWeatherPending = (r: { weather_status?: string }) => r.weather_status === 'pending';

/** The routes of a voyage still waiting for POST /route/analysis, the shown route first. */
export function pendingAnalyses(rec: VoyageRecord): (RouteOptionResponse & { route_signature: string })[] {
  const routes = rec.options?.routes ?? [];
  const sel = rec.options?.selected ?? 0;
  const order = [sel, ...routes.map((_, i) => i).filter((i) => i !== sel)];
  return order
    .map((i) => routes[i])
    .filter((r): r is RouteOptionResponse & { route_signature: string } => !!r && isWeatherPending(r) && !!r.route_signature);
}

export const hasPendingWeather = (rec: VoyageRecord) => pendingAnalyses(rec).length > 0;

/** Weather fields for a route whose analysis failed: the route, ETA and fuel stay as they are. */
export function weatherFailure(
  reason: string,
  kind?: WeatherRequestFailure,
): Omit<RouteWeatherFields, 'total_segments' | 'environmental_summary'> & WeatherRequestFields {
  return {
    weather_status: 'unavailable',
    weather_available: false,
    weather_sources: {},
    weather_warnings: [`Weather and sea conditions could not be loaded: ${reason.trim().replace(/\.?$/, '.')} The route, ETA and fuel estimate are unaffected.`],
    weather_request_failure: kind,
    weather_retry_from: undefined,
  };
}

/**
 * A failed manual retry of a route that already had a weather answer from the backend: the
 * earlier answer (its data, coverage and warnings) is kept, with the failure added.
 */
export function weatherRetryFailure(r: RouteOptionResponse, reason: string, kind: WeatherRequestFailure): Partial<RouteWeatherFields> & WeatherRequestFields {
  const hadAnswer = !!r.weather_retry_from && Object.keys(r.weather_sources ?? {}).length > 0;
  if (!hadAnswer) return weatherFailure(reason, kind);
  return {
    weather_status: r.weather_retry_from,
    weather_retry_from: undefined,
    weather_request_failure: kind,
    weather_warnings: [
      ...(r.weather_warnings ?? []).filter((w) => !w.startsWith('Retrying the weather lookup failed')),
      `Retrying the weather lookup failed: ${reason.trim().replace(/\.?$/, '.')} The conditions shown are from the earlier lookup.`,
    ],
  };
}

/** Fields that put a route back in the weather queue for a manual retry (data shown so far is kept until the answer). */
export const weatherRetryPending = (r: RouteOptionResponse): Partial<RouteWeatherFields> & WeatherRequestFields => ({
  weather_status: 'pending',
  weather_retry_from: r.weather_status,
  weather_request_failure: undefined,
  // A request that never got a backend answer left only its own failure notice: clear it while retrying.
  ...(Object.keys(r.weather_sources ?? {}).length === 0 ? { weather_warnings: [] } : {}),
});

const fmtUtc = (ms: number) => `${new Date(ms).toISOString().slice(0, 16).replace('T', ' ')} UTC`;

export interface WeatherRetryState {
  /** Show the Retry weather action at all. */
  show: boolean;
  enabled: boolean;
  /** Why it is disabled, or what a retry cannot fix. */
  note: string | null;
}

/**
 * Whether a manual "Retry weather" makes sense for a route: only for finished lookups that are
 * partial or unavailable, only with a route signature (the route is not planned again), never
 * after HTTP 409, and not while every failing source is under a known Open-Meteo daily or hourly
 * limit (a retry before it resets cannot load more data).
 */
export function weatherRetry(r: RouteOptionResponse, now = Date.now()): WeatherRetryState {
  if (r.weather_status !== 'partial' && r.weather_status !== 'unavailable') return { show: false, enabled: false, note: null };
  if (!r.route_signature) {
    return { show: true, enabled: false, note: 'This voyage was stored without a route signature, so its weather cannot be requested again. Plan the route again to load weather.' };
  }
  if (r.weather_request_failure === 'conflict') {
    return { show: true, enabled: false, note: 'The backend no longer recognises this route (it was restarted or the route changed). Plan the route again to load weather.' };
  }
  const failing = Object.entries(r.weather_sources ?? {}).filter(([, s]) => s.status !== 'ok');
  const limited = failing
    .map(([name, s]) => ({ name, until: typeof s.retry_after_utc === 'string' ? Date.parse(s.retry_after_utc) : NaN, limit: s.rate_limit }))
    .filter((c) => c.until > now);
  // One clause per source, e.g. "marine data until 2026-12-25 00:00 UTC (daily limit)".
  const blocked = limited.map((c) => `${c.name} data until ${fmtUtc(c.until)}${c.limit ? ` (${c.limit} limit)` : ''}`).join(' and ');
  if (failing.length > 0 && limited.length === failing.length) {
    return { show: true, enabled: false, note: `Open-Meteo request limits block ${blocked}; retrying before then cannot load more data.` };
  }
  const note = limited.length ? `Open-Meteo request limits block ${blocked}; a retry can only fill in the rest.` : null;
  return { show: true, enabled: true, note };
}

/** environment_comparable, decided once no route is waiting for weather (the backend rule). */
function withEnvironmentComparison(c: RouteOptionsComparison, routes: RouteOptionResponse[]): RouteOptionsComparison {
  if (routes.some(isWeatherPending)) return c;
  const many = routes.length > 1;
  const comparable = many && routes.every((r) => r.weather_status === 'complete');
  const notes = c.notes.filter((n) => n !== ENV_INCOMPLETE_NOTE);
  if (many && !comparable) notes.push(ENV_INCOMPLETE_NOTE);
  return { ...c, environment_comparable: comparable, notes };
}

/**
 * Merges one route's weather into a stored voyage. Applied only to the route with this
 * voyage id AND signature, so a late or stale answer can never land on another route.
 * Returns the same object when nothing matched.
 */
export function applyRouteWeather(
  rec: VoyageRecord,
  voyageId: string,
  signature: string,
  weather: Partial<RouteWeatherFields> & WeatherRequestFields,
): VoyageRecord {
  const matches = (r: { voyage_id: string; route_signature?: string }) =>
    r.voyage_id === voyageId && r.route_signature === signature;
  const opts = rec.options;
  if (!opts || !opts.routes.some(matches)) return rec;
  const routes = opts.routes.map((r) => (matches(r) ? { ...r, ...weather } : r));
  const response = matches(rec.response as RouteOptionResponse) ? { ...rec.response, ...weather } : rec.response;
  const comparison = opts.comparison ? withEnvironmentComparison(opts.comparison, routes) : opts.comparison;
  return { ...rec, response, options: { ...opts, routes, comparison } };
}
