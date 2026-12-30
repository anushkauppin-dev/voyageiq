import type { Coordinate, EnvironmentalSummary, RouteETAResponse } from '../types/api';
import type { SavedRoute, VoyageRecord } from '../state/voyageStorage';
import { findChokepoint } from '../data/chokepoints';
import { haversineKm } from './geo';
import { isNum, kmToNm } from './format';

/**
 * Shared calculations over stored voyage records (dashboard, history, saved
 * routes, environmental insights). Every value is read from the stored
 * backend response or calculated from it; when an input is missing or
 * invalid the result is `null`, never a substitute value.
 *
 * "Calculated" metrics (straight-line distance, detour ratio) describe the
 * route geometry; they are not measured voyage performance.
 */

/** Straight-line distances shorter than this make the detour ratio meaningless. */
const MIN_STRAIGHT_KM = 1;

const validCoord = (c: Coordinate | null | undefined): c is Coordinate =>
  !!c && isNum(c.lat) && isNum(c.lon) && Math.abs(c.lat) <= 90 && Math.abs(c.lon) <= 180;

const positive = (v: unknown): number | null => (isNum(v) && v > 0 ? v : null);
const nonNegative = (v: unknown): number | null => (isNum(v) && v >= 0 ? v : null);

export interface VoyageMetrics {
  id: string;
  createdAt: Date | null;
  /** Backend navigable route distance (total_distance_km). */
  navigableKm: number | null;
  /** Great-circle distance between the requested origin and destination. */
  straightKm: number | null;
  /** navigable ÷ straight-line (1.00 = no detour). */
  detourRatio: number | null;
  /** How much longer the navigable route is than the straight line, in %. */
  extraPct: number | null;
  /** Backend ETA in hours. */
  etaHours: number | null;
  /** Backend fuel estimate (engineering estimate), only when the backend marked it available. */
  fuelTonnes: number | null;
  /** kg per nautical mile, as returned by the backend. */
  fuelPerNmKg: number | null;
  /** Chokepoint keys (or backend names when unknown to the frontend). */
  chokepoints: string[];
  /** True when the stored response has a drawable route (≥ 2 coordinates). */
  hasGeometry: boolean;
}

export function voyageMetrics(rec: VoyageRecord): VoyageMetrics {
  const r = rec.response;
  const navigableKm = positive(r.total_distance_km);
  const { origin, destination } = rec.request;
  const straight = validCoord(origin) && validCoord(destination) ? haversineKm(origin, destination) : null;
  const straightKm = straight !== null && straight >= MIN_STRAIGHT_KM ? straight : null;
  const detourRatio = navigableKm !== null && straightKm !== null ? navigableKm / straightKm : null;
  const fuelOk = r.fuel_prediction_available === true;
  const created = new Date(rec.createdAt);

  return {
    id: rec.id,
    createdAt: Number.isNaN(created.getTime()) ? null : created,
    navigableKm,
    straightKm,
    detourRatio,
    extraPct: detourRatio !== null ? (detourRatio - 1) * 100 : null,
    etaHours: nonNegative(r.eta_hours),
    fuelTonnes: fuelOk ? positive(r.fuel_consumption_tonnes) : null,
    fuelPerNmKg: fuelOk ? positive(r.fuel_consumption_per_nm) : null,
    chokepoints: (r.traversed_chokepoints ?? []).map((c) => findChokepoint(c)?.key ?? c),
    hasGeometry: Array.isArray(r.coordinates) && r.coordinates.filter((p) => Array.isArray(p) && isNum(p[0]) && isNum(p[1])).length >= 2,
  };
}

export const navigableNm = (m: VoyageMetrics): number | null => (m.navigableKm !== null ? kmToNm(m.navigableKm) : null);

/* ------------------------------------------------------------------ */
/* Environmental snapshots                                             */
/* ------------------------------------------------------------------ */

export interface EnvField {
  key: keyof EnvironmentalSummary & string;
  label: string;
  short: string;
  unit: string;
  digits: number;
  /** Signed value: + along the direction of travel, − against it. */
  directional?: boolean;
}

/** The environmental_summary fields the backend returns, with units. */
export const ENV_FIELDS: EnvField[] = [
  { key: 'avg_wind_speed_ms', label: 'Average wind speed', short: 'Wind', unit: 'm/s', digits: 1 },
  { key: 'avg_wind_along_route_ms', label: 'Wind along route', short: 'Wind along route', unit: 'm/s', digits: 1, directional: true },
  { key: 'avg_wave_height_m', label: 'Average wave height', short: 'Waves', unit: 'm', digits: 2 },
  { key: 'avg_current_velocity_ms', label: 'Average current velocity', short: 'Current', unit: 'm/s', digits: 2 },
  { key: 'avg_current_along_route_ms', label: 'Current along route', short: 'Current along route', unit: 'm/s', digits: 2, directional: true },
  { key: 'avg_sea_surface_temperature_c', label: 'Sea surface temperature', short: 'Sea temp.', unit: '°C', digits: 1 },
];

/**
 * A stored snapshot with its current values in m/s. Snapshots stored before the backend
 * converted Open-Meteo's km/h (no current_velocity_unit marker) are converted for display;
 * the stored record is not changed.
 */
export function envSummary(r: Pick<RouteETAResponse, 'environmental_summary' | 'weather_sources'>): Partial<EnvironmentalSummary> {
  const s: Partial<EnvironmentalSummary> = { ...r.environmental_summary };
  if (r.weather_sources?.marine?.current_velocity_unit === 'm/s') return s;
  for (const key of ['avg_current_velocity_ms', 'avg_current_along_route_ms'] as const) {
    const v = s[key];
    if (isNum(v)) s[key] = v / 3.6;
  }
  return s;
}

/** One field of one voyage's snapshot, or null when the backend had no value. */
export function envValue(rec: VoyageRecord, key: EnvField['key']): number | null {
  const v = envSummary(rec.response)[key];
  return isNum(v) ? v : null;
}

/** True when the snapshot has at least one value. */
export function hasEnvData(rec: VoyageRecord): boolean {
  return ENV_FIELDS.some((f) => envValue(rec, f.key) !== null);
}

export interface EnvAverage {
  /** Mean over the voyages that have a value; null when none do. */
  mean: number | null;
  /** Number of voyages that contributed. */
  n: number;
  min: number | null;
  max: number | null;
}

/** Per-field averages over voyages, ignoring voyages without a value for that field. */
export function envAverages(records: VoyageRecord[]): Record<EnvField['key'], EnvAverage> {
  const out = {} as Record<EnvField['key'], EnvAverage>;
  for (const f of ENV_FIELDS) {
    const vals = records.map((r) => envValue(r, f.key)).filter((v): v is number => v !== null);
    out[f.key] = vals.length
      ? { mean: vals.reduce((a, b) => a + b, 0) / vals.length, n: vals.length, min: Math.min(...vals), max: Math.max(...vals) }
      : { mean: null, n: 0, min: null, max: null };
  }
  return out;
}

/* ------------------------------------------------------------------ */
/* Collections                                                         */
/* ------------------------------------------------------------------ */

/** History plus saved routes, each voyage once (history entry wins), newest first. */
export function allKnownVoyages(history: VoyageRecord[], saved: SavedRoute[]): VoyageRecord[] {
  const seen = new Set(history.map((h) => h.id));
  const extra = saved.map((s) => s.record).filter((r) => !seen.has(r.id));
  return [...history, ...extra].sort((a, b) => b.createdAt.localeCompare(a.createdAt));
}

export interface VoyageSummary {
  count: number;
  withGeometry: number;
  /** Distinct chokepoint keys across the voyages. */
  chokepoints: Set<string>;
  /** Mean detour ratio over voyages where it can be calculated. */
  meanDetour: number | null;
  detourN: number;
  /** Mean fuel intensity over voyages with an available fuel estimate. */
  meanFuelPerNm: number | null;
  fuelN: number;
}

const mean = (xs: number[]): number | null => (xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : null);

export function summarize(records: VoyageRecord[]): VoyageSummary {
  const ms = records.map(voyageMetrics);
  const detours = ms.map((m) => m.detourRatio).filter((v): v is number => v !== null);
  const fuel = ms.map((m) => m.fuelPerNmKg).filter((v): v is number => v !== null);
  return {
    count: records.length,
    withGeometry: ms.filter((m) => m.hasGeometry).length,
    chokepoints: new Set(ms.flatMap((m) => m.chokepoints)),
    meanDetour: mean(detours),
    detourN: detours.length,
    meanFuelPerNm: mean(fuel),
    fuelN: fuel.length,
  };
}
