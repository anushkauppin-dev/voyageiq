import type { RouteETAResponse, VesselType } from '../types/api';

export const VESSEL_TYPE_LABELS: Record<VesselType, string> = {
  container: 'Container ship',
  bulk_cargo: 'Bulk carrier',
  oil_tanker: 'Oil tanker',
  general_cargo: 'General cargo',
  passenger: 'Passenger ship',
  ro_ro: 'Ro-Ro (roll-on/roll-off)',
};

export function vesselLabel(t: string): string {
  return (VESSEL_TYPE_LABELS as Record<string, string>)[t] ?? t;
}

/** Category used to visually separate the three kinds of ETA. */
export type EtaKind = 'ml' | 'user_speed' | 'baseline';

export function etaKind(r: Pick<RouteETAResponse, 'prediction_source' | 'speed_source'>): EtaKind {
  if (r.prediction_source === 'ml') return 'ml';
  if (r.speed_source === 'user_provided') return 'user_speed';
  return 'baseline';
}

export const ETA_KIND_META: Record<EtaKind, { label: string; short: string; description: string }> = {
  ml: {
    label: 'ML-predicted ETA',
    short: 'ML prediction',
    description: 'Duration predicted by the trained ETA model from historical AIS voyages.',
  },
  user_speed: {
    label: 'ETA at your entered speed',
    short: 'User-provided speed',
    description: 'Baseline formula: distance ÷ the speed you entered. The ML model was not used.',
  },
  baseline: {
    label: 'Estimated ETA',
    short: 'Baseline estimate',
    description: 'Formula estimate: distance ÷ a reference speed for this vessel type. Not an ML prediction.',
  },
};

export const SPEED_SOURCE_LABELS: Record<string, string> = {
  ml_predicted: 'ML-predicted',
  estimated: 'Vessel-type default speed',
  user_provided: 'User-provided',
  calibrated_from_ais: 'AIS-calibrated median speed',
};

export const FALLBACK_REASON_LABELS: Record<string, string> = {
  user_provided_speed: 'A speed was provided, so the baseline formula was used instead of the ML model.',
  vessel_type_not_in_training_data: 'The ML model has no training voyages for this vessel type.',
  model_unavailable: 'The ML model artifacts could not be loaded on the server.',
  input_outside_training_range: 'One or more inputs are outside the range the ML model was trained on.',
  model_did_not_beat_baseline: 'For this configuration the ML model did not outperform the baseline during evaluation, so it is disabled.',
  model_prediction_error: 'The ML model raised an error during prediction.',
  invalid_model_prediction: 'The ML model returned an invalid speed.',
};

export function labelOr(map: Record<string, string>, key: string | null | undefined): string {
  if (!key) return '—';
  return map[key] ?? key.replace(/_/g, ' ');
}

export const DISTANCE_BASIS_LABELS: Record<string, string> = {
  straight_line: 'Straight-line (great-circle) distance between route endpoints',
  navigable_route: 'Sea route distance',
};
