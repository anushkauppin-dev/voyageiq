import { ENGINE_TYPES, FUEL_TYPES, ICE_CLASSES, VESSEL_TYPES } from '../types/api';
import type { EngineType, FuelType, IceClass, RefinementLevel, RouteETARequest, VesselType } from '../types/api';

/** Raw form state: every input is kept as a string until submission. */
export interface PlannerFormValues {
  originLat: string;
  originLon: string;
  destLat: string;
  destLon: string;
  vesselType: VesselType | '';
  speedKnots: string;
  dwt: string;
  powerKw: string;
  draftM: string;
  breadthM: string;
  maxSpeedKnots: string;
  iceClass: IceClass | '';
  departureTime: string; // datetime-local value
  refinementLevel: RefinementLevel;
  // Optional fuel-estimate inputs (the estimate also needs powerKw and maxSpeedKnots)
  engineType: EngineType | '';
  fuelType: FuelType | '';
  grossTonnage: string;
  teuCapacity: string;
}

export type PlannerField = keyof PlannerFormValues;
export type FieldErrors = Partial<Record<PlannerField, string>>;

export const EMPTY_FORM: PlannerFormValues = {
  originLat: '',
  originLon: '',
  destLat: '',
  destLon: '',
  vesselType: '',
  speedKnots: '',
  dwt: '',
  powerKw: '',
  draftM: '',
  breadthM: '',
  maxSpeedKnots: '',
  iceClass: '',
  departureTime: '',
  refinementLevel: 1,
  engineType: '',
  fuelType: '',
  grossTonnage: '',
  teuCapacity: '',
};

/** Maps backend 422 locations (body path) to form fields. */
export const BACKEND_FIELD_MAP: Record<string, PlannerField> = {
  'origin.lat': 'originLat',
  'origin.lon': 'originLon',
  'destination.lat': 'destLat',
  'destination.lon': 'destLon',
  vessel_type: 'vesselType',
  speed_knots: 'speedKnots',
  dwt: 'dwt',
  power_kw: 'powerKw',
  draft_m: 'draftM',
  breadth_m: 'breadthM',
  vessel_max_speed_knots: 'maxSpeedKnots',
  ice_class: 'iceClass',
  departure_time: 'departureTime',
  refinement_level: 'refinementLevel',
  engine_type: 'engineType',
  fuel_type: 'fuelType',
  gross_tonnage: 'grossTonnage',
  teu_capacity: 'teuCapacity',
};

function parseNum(s: string): number | null {
  if (s.trim() === '') return null;
  const n = Number(s.trim().replace(',', '.'));
  return Number.isFinite(n) ? n : NaN;
}

function requireRange(s: string, min: number, max: number, label: string): string | undefined {
  const n = parseNum(s);
  if (n === null) return `${label} is required.`;
  if (Number.isNaN(n)) return `${label} must be a number.`;
  if (n < min || n > max) return `${label} must be between ${min} and ${max}.`;
  return undefined;
}

function optionalPositive(s: string, label: string, max?: number): string | undefined {
  const n = parseNum(s);
  if (n === null) return undefined;
  if (Number.isNaN(n)) return `${label} must be a number.`;
  if (n <= 0) return `${label} must be greater than 0.`;
  if (max !== undefined && n > max) return `${label} looks unrealistic (max ${max}).`;
  return undefined;
}

/** Client-side validation mirroring the rules in app/api/schemas.py. */
export function validatePlanner(v: PlannerFormValues): FieldErrors {
  const e: FieldErrors = {};
  e.originLat = requireRange(v.originLat, -90, 90, 'Origin latitude');
  e.originLon = requireRange(v.originLon, -180, 180, 'Origin longitude');
  e.destLat = requireRange(v.destLat, -90, 90, 'Destination latitude');
  e.destLon = requireRange(v.destLon, -180, 180, 'Destination longitude');

  if (!e.originLat && !e.originLon && !e.destLat && !e.destLon) {
    if (parseNum(v.originLat) === parseNum(v.destLat) && parseNum(v.originLon) === parseNum(v.destLon)) {
      e.destLat = 'Destination must differ from the origin.';
    }
  }

  if (!v.vesselType) e.vesselType = 'Select a vessel type.';
  else if (!VESSEL_TYPES.includes(v.vesselType)) e.vesselType = 'Unsupported vessel type.';

  e.speedKnots = optionalPositive(v.speedKnots, 'Speed', 60);
  e.dwt = optionalPositive(v.dwt, 'DWT', 1_000_000);
  e.powerKw = optionalPositive(v.powerKw, 'Engine power', 200_000);
  e.draftM = optionalPositive(v.draftM, 'Draft', 40);
  e.breadthM = optionalPositive(v.breadthM, 'Breadth', 100);
  e.maxSpeedKnots = optionalPositive(v.maxSpeedKnots, 'Maximum speed', 60);

  if (v.iceClass && !ICE_CLASSES.includes(v.iceClass)) e.iceClass = 'Unsupported ice class.';
  if (v.engineType && !ENGINE_TYPES.includes(v.engineType)) e.engineType = 'Unsupported engine type.';
  if (v.fuelType && !FUEL_TYPES.includes(v.fuelType)) e.fuelType = 'Unsupported fuel type.';
  // Upper bounds only catch typing mistakes (largest ships: ~240,000 GT, ~24,000 TEU).
  e.grossTonnage = optionalPositive(v.grossTonnage, 'Gross tonnage', 500_000);
  e.teuCapacity = optionalPositive(v.teuCapacity, 'TEU capacity', 50_000);
  if (v.departureTime && Number.isNaN(new Date(v.departureTime).getTime())) e.departureTime = 'Invalid date.';
  if (![1, 2, 3].includes(v.refinementLevel)) e.refinementLevel = 'Refinement level must be 1, 2 or 3.';

  for (const k of Object.keys(e) as PlannerField[]) if (!e[k]) delete e[k];
  return e;
}

/** Builds the exact RouteETARequest body; optional fields are omitted when empty. */
export function toEtaRequest(v: PlannerFormValues): RouteETARequest {
  const n = (s: string) => {
    const x = parseNum(s);
    return x === null || Number.isNaN(x) ? undefined : x;
  };
  const body: RouteETARequest = {
    origin: { lat: n(v.originLat)!, lon: n(v.originLon)! },
    destination: { lat: n(v.destLat)!, lon: n(v.destLon)! },
    refinement_level: v.refinementLevel,
    vessel_type: v.vesselType as VesselType,
  };
  const optional: [keyof RouteETARequest, number | undefined][] = [
    ['speed_knots', n(v.speedKnots)],
    ['dwt', n(v.dwt)],
    ['power_kw', n(v.powerKw)],
    ['draft_m', n(v.draftM)],
    ['breadth_m', n(v.breadthM)],
    ['vessel_max_speed_knots', n(v.maxSpeedKnots)],
    ['gross_tonnage', n(v.grossTonnage)],
    ['teu_capacity', n(v.teuCapacity)],
  ];
  for (const [key, val] of optional) if (val !== undefined) (body as unknown as Record<string, unknown>)[key] = val;
  if (v.iceClass) body.ice_class = v.iceClass;
  if (v.engineType) body.engine_type = v.engineType;
  if (v.fuelType) body.fuel_type = v.fuelType;
  if (v.departureTime) body.departure_time = new Date(v.departureTime).toISOString();
  return body;
}

export function fromEtaRequest(r: RouteETARequest): PlannerFormValues {
  const s = (x: number | undefined) => (x === undefined ? '' : String(x));
  let departure = '';
  if (r.departure_time) {
    const d = new Date(r.departure_time);
    if (!Number.isNaN(d.getTime())) {
      const local = new Date(d.getTime() - d.getTimezoneOffset() * 60_000);
      departure = local.toISOString().slice(0, 16);
    }
  }
  return {
    originLat: String(r.origin.lat),
    originLon: String(r.origin.lon),
    destLat: String(r.destination.lat),
    destLon: String(r.destination.lon),
    vesselType: r.vessel_type,
    speedKnots: s(r.speed_knots),
    dwt: s(r.dwt),
    powerKw: s(r.power_kw),
    draftM: s(r.draft_m),
    breadthM: s(r.breadth_m),
    maxSpeedKnots: s(r.vessel_max_speed_knots),
    iceClass: r.ice_class ?? '',
    departureTime: departure,
    refinementLevel: r.refinement_level,
    // Requests saved before fuel inputs existed simply lack these fields.
    engineType: r.engine_type ?? '',
    fuelType: r.fuel_type ?? '',
    grossTonnage: s(r.gross_tonnage),
    teuCapacity: s(r.teu_capacity),
  };
}

/** Parses the coordinate inputs if valid, for showing pins before submission. */
export function previewPoint(latS: string, lonS: string): { lat: number; lon: number } | null {
  const lat = parseNum(latS);
  const lon = parseNum(lonS);
  if (lat === null || lon === null || Number.isNaN(lat) || Number.isNaN(lon)) return null;
  if (lat < -90 || lat > 90 || lon < -180 || lon > 180) return null;
  return { lat, lon };
}
