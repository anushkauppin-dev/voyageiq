/**
 * Backend URL configuration.
 *
 * VITE_API_BASE_URL (e.g. http://127.0.0.1:8000) makes the browser call the
 * FastAPI server directly (the backend allows CORS from any origin).
 * When it is empty, requests go to the same origin under /api: the Vite dev
 * server proxies /api to the backend, and the FastAPI app also mounts every
 * route under /api when it serves the built frontend at /ui.
 */
const rawBase = (import.meta.env.VITE_API_BASE_URL ?? '').trim().replace(/\/+$/, '');

export const API_BASE_URL: string = rawBase === '' ? '/api' : rawBase;

/** Public URL of the backend for links such as the Swagger docs. */
export const BACKEND_DOCS_URL: string =
  rawBase === '' ? (import.meta.env.VITE_BACKEND_PUBLIC_URL || 'http://127.0.0.1:8000') + '/docs' : `${rawBase}/docs`;

/** Route computation over long refined corridors can take a while. */
export const ROUTE_TIMEOUT_MS = Number(import.meta.env.VITE_ROUTE_TIMEOUT_MS) || 180_000;
/** POST /route/options computes up to three routes, each with its own weather lookup, one after another. */
export const ROUTE_OPTIONS_TIMEOUT_MS = Number(import.meta.env.VITE_ROUTE_OPTIONS_TIMEOUT_MS) || 300_000;
/**
 * POST /route/analysis: one route's weather lookup (up to 45 s on the server) plus time
 * queued behind other routes' lookups, which the server runs one at a time.
 */
export const ROUTE_ANALYSIS_TIMEOUT_MS = Number(import.meta.env.VITE_ROUTE_ANALYSIS_TIMEOUT_MS) || 180_000;
export const HEALTH_TIMEOUT_MS = 8_000;
export const HEALTH_POLL_MS = 30_000;

/**
 * Photon geocoder (OpenStreetMap) used for live terminal / harbour search in
 * the Origin and Destination fields. Set VITE_PLACE_SEARCH_URL to a
 * self-hosted Photon instance, or to "off" to use only the bundled port
 * index.
 */
const rawPlaceSearch = (import.meta.env.VITE_PLACE_SEARCH_URL ?? '').trim();
export const PLACE_SEARCH_URL: string =
  rawPlaceSearch.toLowerCase() === 'off' ? '' : (rawPlaceSearch || 'https://photon.komoot.io').replace(/\/+$/, '');
export const PLACE_SEARCH_DEBOUNCE_MS = 350;
