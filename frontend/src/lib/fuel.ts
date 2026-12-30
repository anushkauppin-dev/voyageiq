import type { EngineType, FuelType, RouteETAResponse } from '../types/api';

/**
 * Display helpers for the engineering fuel estimate returned by /route/eta.
 * Nothing here calculates fuel: every number shown comes from the backend.
 */

export const ENGINE_TYPE_LABELS: Record<EngineType, string> = {
  slow_speed: 'Slow-speed (2-stroke)',
  medium_speed: 'Medium-speed (4-stroke)',
};

export const FUEL_TYPE_LABELS: Record<FuelType, string> = {
  distillate: 'Distillate (MGO / MDO)',
  residual: 'Residual (HFO)',
};

export const FUEL_SCOPE_LABELS: Record<string, string> = {
  main_engine_only: 'Main engine only',
  main_and_auxiliary_engines: 'Main and auxiliary engines',
};

/**
 * Plain-language titles and next steps for fuel_unavailable_reason codes
 * (app/ml/fuel/fuel_estimator.py). The backend's own warning text is always
 * shown as well; these only add a short title and what the user can do.
 */
export const FUEL_UNAVAILABLE_META: Record<string, { title: string; action?: string }> = {
  missing_vessel_characteristics: {
    title: 'Engine power and maximum speed are needed',
    action: 'In the planner, open "Vessel characteristics" and enter Engine power and Max speed, then generate the route again.',
  },
  implausible_vessel_characteristics: {
    title: 'Vessel values are outside the plausible range',
    action: 'Check the Engine power and Max speed you entered.',
  },
  eta_from_default_speed: {
    title: 'ETA uses a fixed default speed',
    action:
      'Enter your planned sailing speed in the planner. A fuel estimate from the fixed default speed would be several times too high.',
  },
  average_speed_too_low: {
    title: 'Average speed is below the supported range',
    action: 'The method does not cover average speeds below 3 kn. Enter the planned sailing speed if it is higher.',
  },
  speed_inconsistent_with_vessel: {
    title: "Average speed exceeds the vessel's maximum speed",
    action: 'Check the Max speed you entered, or the planned speed.',
  },
  unsupported_vessel_type: { title: 'Vessel type not supported by the fuel method' },
  invalid_engine_type: { title: 'Engine type not recognised' },
  invalid_fuel_type: { title: 'Fuel type not recognised' },
  invalid_route_or_eta: { title: 'Route distance or ETA not usable for a fuel estimate' },
  invalid_estimate: { title: 'The fuel calculation produced an invalid value' },
  fuel_config_unavailable: { title: 'Fuel calibration file not available on the server' },
  fuel_estimation_error: { title: 'The fuel estimate failed on the server' },
  alternative_eta_derived: {
    title: 'Not estimated for this alternative route',
    action: 'Enter your planned sailing speed in the planner to compare fuel across all route options.',
  },
};

export function fuelUnavailableMeta(reason: string | null | undefined): { title: string; action?: string } {
  if (reason && FUEL_UNAVAILABLE_META[reason]) return FUEL_UNAVAILABLE_META[reason];
  return { title: reason ? `Fuel estimate unavailable (${reason})` : 'Fuel estimate unavailable' };
}

export type FuelState = 'available' | 'unavailable' | 'not_recorded';

/**
 * available    - the backend returned an estimate
 * unavailable  - the backend declined to estimate and gave a reason
 * not_recorded - the response has no fuel fields (voyage saved before fuel was displayed)
 */
export function fuelState(r: Partial<RouteETAResponse>): FuelState {
  if (r.fuel_prediction_available === undefined) return 'not_recorded';
  return r.fuel_prediction_available ? 'available' : 'unavailable';
}
