/**
 * Types mirroring the FastAPI schemas in app/api/schemas.py.
 * Coordinates returned by the backend are ordered (lon, lat).
 */

export interface Coordinate {
  lon: number;
  lat: number;
}

/** [lon, lat] as returned by the backend */
export type LonLat = [number, number];

export const VESSEL_TYPES = [
  'container',
  'bulk_cargo',
  'oil_tanker',
  'general_cargo',
  'passenger',
  'ro_ro',
] as const;
export type VesselType = (typeof VESSEL_TYPES)[number];

export const ICE_CLASSES = ['IAS', 'IA', 'IB', 'IC', 'II', 'III'] as const;
export type IceClass = (typeof ICE_CLASSES)[number];

export type RefinementLevel = 1 | 2 | 3;

/** Main-engine type accepted by the fuel estimate (RouteETARequest.engine_type validator). */
export const ENGINE_TYPES = ['slow_speed', 'medium_speed'] as const;
export type EngineType = (typeof ENGINE_TYPES)[number];

/** Fuel type accepted by the fuel estimate (RouteETARequest.fuel_type validator). */
export const FUEL_TYPES = ['distillate', 'residual'] as const;
export type FuelType = (typeof FUEL_TYPES)[number];

export interface RouteRequest {
  origin: Coordinate;
  destination: Coordinate;
  refinement_level: RefinementLevel;
}

export interface RouteETARequest extends RouteRequest {
  vessel_type: VesselType;
  speed_knots?: number;
  dwt?: number;
  power_kw?: number;
  draft_m?: number;
  breadth_m?: number;
  vessel_max_speed_knots?: number;
  ice_class?: IceClass;
  /** ISO 8601 */
  departure_time?: string;
  /** Optional fuel-estimate inputs. Fuel also needs power_kw and vessel_max_speed_knots. */
  engine_type?: EngineType;
  fuel_type?: FuelType;
  /** Auxiliary-engine fuel of passenger and ro-ro ships */
  gross_tonnage?: number;
  /** Auxiliary-engine fuel of container ships */
  teu_capacity?: number;
}

export interface RouteResponse {
  route_found: boolean;
  coordinates: LonLat[];
  total_distance_km: number;
  global_nodes_count: number;
  global_edges_count: number;
  regional_nodes_count: number;
  regional_edges_count: number;
  refinement_level_reached: number;
  traversed_chokepoints: string[];
  warnings: string[];
  error_detail?: string | null;
}

export interface ValidationReport {
  is_valid: boolean;
  total_distance_km: number;
  segment_count: number;
  invalid_segments: unknown[];
  error: string | null;
}

/** Shape of RouteDebugResponse.debug as produced by routing_service.py */
export interface RouteDebugData {
  coarse_route?: LonLat[];
  coarse_distance_km?: number;
  refined_route?: LonLat[];
  global_nodes_count?: number;
  global_edges_count?: number;
  regional_nodes_count?: number;
  regional_edges_count?: number;
  validation_report?: ValidationReport;
  computation_time_ms?: number;
  direct_line_of_sight?: boolean;
  narrow_passages_preserved?: string[];
  [key: string]: unknown;
}

export interface RouteDebugResponse extends RouteResponse {
  debug?: RouteDebugData | null;
}

export type SpeedSource =
  | 'ml_predicted'
  | 'estimated'
  | 'user_provided'
  | 'calibrated_from_ais'
  | (string & {});

export type FallbackReason =
  | 'user_provided_speed'
  | 'vessel_type_not_in_training_data'
  | 'model_unavailable'
  | 'input_outside_training_range'
  | 'model_did_not_beat_baseline'
  | 'model_prediction_error'
  | 'invalid_model_prediction'
  | (string & {});

export interface EnvironmentalSummary {
  avg_wind_speed_ms: number | null;
  avg_wind_along_route_ms: number | null;
  avg_current_velocity_ms: number | null;
  avg_current_along_route_ms: number | null;
  avg_wave_height_m: number | null;
  avg_sea_surface_temperature_c: number | null;
  [key: string]: number | null;
}

export interface WeatherSourceStatus {
  status: string;
  segments_with_data?: number;
  error?: string | null;
  /** Set while an Open-Meteo daily or hourly request limit blocks this source. */
  rate_limit?: 'daily' | 'hourly' | (string & {});
  /** ISO time (UTC) after which the backend asks this source again. */
  retry_after_utc?: string;
  [key: string]: unknown;
}

/** Codes set by app/ml/fuel/fuel_estimator.py in fuel_unavailable_reason. */
export type FuelUnavailableReason =
  | 'missing_vessel_characteristics'
  | 'implausible_vessel_characteristics'
  | 'eta_from_default_speed'
  | 'average_speed_too_low'
  | 'speed_inconsistent_with_vessel'
  | 'unsupported_vessel_type'
  | 'invalid_engine_type'
  | 'invalid_fuel_type'
  | 'invalid_route_or_eta'
  | 'invalid_estimate'
  | 'fuel_config_unavailable'
  | 'fuel_estimation_error'
  | (string & {});

/** RouteETAResponse.fuel_uncertainty as built by fuel_estimator.estimate_fuel(). */
export interface FuelUncertainty {
  /** [low, high] tonnes from the published ranges of the method's assumptions */
  assumption_range_tonnes?: [number, number] | null;
  /** [low, high] tonnes that also moves the duration by the ETA's typical relative error */
  range_including_eta_error_tonnes?: [number, number] | null;
  eta_relative_error_used?: number | null;
  interpretation?: string | null;
  [key: string]: unknown;
}

/**
 * Engineering fuel estimate (ICCT/IMO bottom-up method), not a trained ML
 * model and not measured fuel. Field names follow RouteETAResponse in
 * app/api/schemas.py. The current backend always returns every field, but
 * they are optional here because voyages saved in the browser before fuel was
 * displayed do not contain them.
 */
export interface FuelEstimateFields {
  fuel_prediction_available?: boolean;
  fuel_prediction_source?: 'engineering_estimate' | (string & {}) | null;
  fuel_model_version?: string | null;
  fuel_consumption_tonnes?: number | null;
  fuel_consumption_kg?: number | null;
  /** kg per nautical mile */
  fuel_consumption_per_nm?: number | null;
  /** kg per hour */
  fuel_consumption_per_hour?: number | null;
  fuel_main_engine_tonnes?: number | null;
  fuel_auxiliary_tonnes?: number | null;
  fuel_scope?: 'main_engine_only' | 'main_and_auxiliary_engines' | (string & {}) | null;
  fuel_duration_hours_used?: number | null;
  fuel_average_speed_knots_used?: number | null;
  fuel_estimation_method?: string | null;
  fuel_uncertainty?: FuelUncertainty | null;
  fuel_assumptions?: string[];
  fuel_warnings?: string[];
  fuel_unavailable_reason?: FuelUnavailableReason | null;
  fuel_outside_calibration_range?: boolean;
  weather_used_in_fuel?: boolean;
}

export interface RouteETAResponse extends RouteResponse, FuelEstimateFields {
  voyage_id: string;
  total_segments: number;
  vessel_type: string;
  speed_knots: number;
  speed_source: SpeedSource;
  eta_hours: number;
  eta_days: number;
  environmental_summary: EnvironmentalSummary;

  prediction_source: 'ml' | 'baseline' | (string & {});
  model_version: string | null;
  model_variant: 'full' | 'basic' | (string & {}) | null;
  predicted_effective_speed_knots: number | null;
  eta_distance_basis: 'straight_line' | 'navigable_route' | (string & {});
  eta_distance_km: number | null;
  outside_training_range: boolean;
  outside_training_region: boolean;
  fallback_reason: FallbackReason | null;
  weather_used_in_eta: boolean;
  eta_notes: string[];

  /** 'pending' while the two-phase flow's POST /route/analysis has not answered yet. */
  weather_status: 'complete' | 'partial' | 'unavailable' | 'pending' | (string & {});
  weather_available: boolean;
  weather_sources: Record<string, WeatherSourceStatus>;
  weather_warnings: string[];
}

export interface HealthResponse {
  status: string;
  data_loaded: boolean;
  features_count: number;
  graph_loaded: boolean;
  graph_nodes: number;
  graph_edges: number;
  supported_chokepoints: string[];
  unsupported_chokepoints: string[];
}

export interface RootResponse {
  app_name: string;
  version: string;
  status: string;
  supported_functionality: string[];
}

/** FastAPI / Pydantic 422 item */
export interface ValidationErrorItem {
  type?: string;
  loc: (string | number)[];
  msg: string;
  input?: unknown;
}

/** POST /route/options: up to three genuinely different routes. routes[0] equals POST /route/eta. */
export interface RouteOptionMeta {
  kind: 'primary' | 'avoid_chokepoint' | 'penalty' | (string & {});
  label: string;
  avoided_chokepoint: string | null;
  /** Shortest final (refined) distance of the returned routes. Optional in voyages stored before it existed. */
  is_shortest?: boolean;
  /** Distance / shortest returned distance (older stored voyages: / route A). */
  distance_ratio: number;
  /** Smallest share of the route lying more than 60 km from another returned route. */
  different_share?: number | null;
  /** 'passed', or 'flagged' (route A only; flagged alternatives are discarded by the backend). */
  validation?: 'passed' | 'flagged' | (string & {});
}

export interface RouteOptionResponse extends RouteETAResponse, WeatherRequestFields {
  route_option: RouteOptionMeta;
  /** Present on routes from POST /route/plan: proves the route to POST /route/analysis. */
  route_signature?: string;
}

/**
 * Why the last POST /route/analysis request for a route got no weather answer (stored
 * with the voyage by the frontend; never sent by the backend):
 *  - network: the browser could not complete the request (the backend may not have received it);
 *  - proxy:   the development server answered that it could not reach the backend (HTTP 502/503/504);
 *  - timeout: no answer in time (the backend may still have been working on it);
 *  - conflict: HTTP 409, the backend no longer recognises the route signature;
 *  - server:  the backend answered with an error;
 *  - other:   any other rejected request.
 */
export type WeatherRequestFailure = 'network' | 'proxy' | 'timeout' | 'conflict' | 'server' | 'other';

export interface WeatherRequestFields {
  weather_request_failure?: WeatherRequestFailure;
  /** Set while a manual "Retry weather" is pending: the status the route had before it. */
  weather_retry_from?: string;
}

export interface DiscardedRouteCandidate {
  kind: string;
  label: string;
  reason: string;
}

/** Which per-route figures can be compared across the routes (each route keeps its own values). */
export interface RouteOptionsComparison {
  eta_basis: 'planned_speed' | 'vessel_type_speed' | 'straight_line' | 'mixed' | (string & {});
  eta_comparable: boolean;
  fuel_comparable: boolean;
  environment_comparable: boolean;
  notes: string[];
}

export interface RouteOptionsResponse {
  routes: RouteOptionResponse[];
  note: string | null;
  limitations: string[];
  discarded: DiscardedRouteCandidate[];
  comparison: RouteOptionsComparison;
}

/** Phase 1 (POST /route/plan): routes, ETA, fuel and comparison; weather_status is 'pending'. */
export interface RoutePlanResponse extends RouteOptionsResponse {
  routes: (RouteOptionResponse & { route_signature: string })[];
  analysis_endpoint: string;
}

/** Phase 2 (POST /route/analysis): one route exactly as POST /route/plan returned it. */
export interface RouteAnalysisRequest {
  voyage_id: string;
  route_signature: string;
  coordinates: LonLat[];
  total_distance_km: number;
}

export type RouteWeatherFields = Pick<
  RouteETAResponse,
  'total_segments' | 'environmental_summary' | 'weather_status' | 'weather_available' | 'weather_sources' | 'weather_warnings'
>;

export interface RouteAnalysisResponse extends RouteWeatherFields {
  voyage_id: string;
  route_signature: string;
}
