import { API_BASE_URL, HEALTH_TIMEOUT_MS, ROUTE_ANALYSIS_TIMEOUT_MS, ROUTE_OPTIONS_TIMEOUT_MS, ROUTE_TIMEOUT_MS } from '../config';
import type {
  HealthResponse,
  RootResponse,
  RouteDebugResponse,
  RouteETARequest,
  RouteETAResponse,
  RouteAnalysisRequest,
  RouteAnalysisResponse,
  RouteOptionsResponse,
  RoutePlanResponse,
  RouteRequest,
  RouteResponse,
  ValidationErrorItem,
} from '../types/api';

export type ApiErrorKind = 'network' | 'timeout' | 'aborted' | 'validation' | 'route' | 'server' | 'http';

/** Normalised error for every failure mode of a backend call. */
export class ApiError extends Error {
  readonly kind: ApiErrorKind;
  readonly status: number | null;
  /** Field-level messages from a Pydantic 422, keyed by dotted body path (e.g. "origin.lat"). */
  readonly fieldErrors: Record<string, string>;

  constructor(kind: ApiErrorKind, message: string, status: number | null = null, fieldErrors: Record<string, string> = {}) {
    super(message);
    this.name = 'ApiError';
    this.kind = kind;
    this.status = status;
    this.fieldErrors = fieldErrors;
  }
}

interface RequestOptions {
  signal?: AbortSignal;
  timeoutMs?: number;
}

function isValidationList(detail: unknown): detail is ValidationErrorItem[] {
  return Array.isArray(detail) && detail.every((d) => d && typeof d === 'object' && 'msg' in d && 'loc' in d);
}

function cleanPydanticMessage(msg: string): string {
  return msg.replace(/^Value error,\s*/i, '');
}

const UNREACHABLE_MESSAGE = `Cannot reach the VoyageIQ backend at ${API_BASE_URL}. Check that the FastAPI server is running.`;

async function toApiError(response: Response): Promise<ApiError> {
  let detail: unknown = null;
  let isJson = false;
  try {
    const body = await response.json();
    detail = body?.detail ?? body;
    isJson = true;
  } catch {
    // non-JSON body
  }

  // A gateway error without a JSON body comes from a proxy (e.g. the Vite dev
  // server) that could not reach FastAPI, not from the backend itself.
  if (!isJson && [502, 503, 504].includes(response.status)) {
    return new ApiError('network', UNREACHABLE_MESSAGE, response.status);
  }

  if (response.status === 422 && isValidationList(detail)) {
    const fieldErrors: Record<string, string> = {};
    for (const item of detail) {
      const path = item.loc.filter((p) => p !== 'body').join('.');
      fieldErrors[path || '_'] = cleanPydanticMessage(item.msg);
    }
    const summary = Object.entries(fieldErrors)
      .map(([k, v]) => (k === '_' ? v : `${k}: ${v}`))
      .join('; ');
    return new ApiError('validation', `The backend rejected the request — ${summary}`, 422, fieldErrors);
  }

  const text = typeof detail === 'string' ? detail : detail ? JSON.stringify(detail) : response.statusText;

  // /route/eta answers 422 with a plain string when no navigable route exists
  if (response.status === 422) return new ApiError('route', text || 'No valid maritime route found.', 422);
  if (response.status === 400) return new ApiError('route', text || 'The request could not be processed.', 400);
  if (response.status >= 500) return new ApiError('server', text || `Backend error (HTTP ${response.status}).`, response.status);
  return new ApiError('http', text || `Unexpected HTTP ${response.status}.`, response.status);
}

async function request<T>(path: string, init: RequestInit, opts: RequestOptions = {}): Promise<T> {
  const controller = new AbortController();
  const timeoutMs = opts.timeoutMs ?? ROUTE_TIMEOUT_MS;
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);
  const onAbort = () => controller.abort();
  opts.signal?.addEventListener('abort', onAbort);

  try {
    let response: Response;
    try {
      response = await fetch(`${API_BASE_URL}${path}`, { ...init, signal: controller.signal });
    } catch {
      if (timedOut) {
        throw new ApiError('timeout', `The backend did not answer within ${Math.round(timeoutMs / 1000)} s.`);
      }
      if (opts.signal?.aborted) throw new ApiError('aborted', 'Request cancelled.');
      throw new ApiError('network', UNREACHABLE_MESSAGE);
    }

    if (!response.ok) throw await toApiError(response);

    // The Vite dev proxy answers with an HTML error page or a 5xx when the
    // backend is down; guard against non-JSON success bodies too.
    const contentType = response.headers.get('content-type') ?? '';
    if (!contentType.includes('application/json')) {
      throw new ApiError('network', 'The backend returned a non-JSON response. Is the API URL configured correctly?');
    }
    return (await response.json()) as T;
  } finally {
    clearTimeout(timer);
    opts.signal?.removeEventListener('abort', onAbort);
  }
}

function postJson<T>(path: string, body: unknown, opts?: RequestOptions): Promise<T> {
  return request<T>(
    path,
    { method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'application/json' }, body: JSON.stringify(body) },
    opts,
  );
}

export const api = {
  root(opts?: RequestOptions) {
    return request<RootResponse>('/', { method: 'GET' }, { timeoutMs: HEALTH_TIMEOUT_MS, ...opts });
  },

  health(opts?: RequestOptions) {
    return request<HealthResponse>('/health', { method: 'GET' }, { timeoutMs: HEALTH_TIMEOUT_MS, ...opts });
  },

  route(body: RouteRequest, opts?: RequestOptions) {
    return postJson<RouteResponse>('/route', body, opts);
  },

  routeDebug(body: RouteRequest, opts?: RequestOptions) {
    return postJson<RouteDebugResponse>('/route/debug', body, opts);
  },

  /** Up to three distinct routes, each with ETA, weather and fuel; routes[0] equals routeEta. */
  routeOptions(body: RouteETARequest, opts?: RequestOptions) {
    // Up to three routes, each with its own weather lookup, run one after another.
    return postJson<RouteOptionsResponse>('/route/options', body, { timeoutMs: ROUTE_OPTIONS_TIMEOUT_MS, ...opts });
  },

  /** Phase 1: the routes with ETA, fuel and comparison, without waiting for weather. */
  routePlan(body: RouteETARequest, opts?: RequestOptions) {
    return postJson<RoutePlanResponse>('/route/plan', body, { timeoutMs: ROUTE_TIMEOUT_MS, ...opts });
  },

  /** Phase 2: weather for one route from routePlan. Never generates a route. */
  routeAnalysis(body: RouteAnalysisRequest, opts?: RequestOptions) {
    return postJson<RouteAnalysisResponse>('/route/analysis', body, { timeoutMs: ROUTE_ANALYSIS_TIMEOUT_MS, ...opts });
  },

  /** Returns the backend response unchanged, including the fuel_* fields. */
  routeEta(body: RouteETARequest, opts?: RequestOptions) {
    return postJson<RouteETAResponse>('/route/eta', body, opts);
  },
};
