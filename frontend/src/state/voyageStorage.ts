import type { DiscardedRouteCandidate, RouteETARequest, RouteETAResponse, RouteOptionResponse, RouteOptionsComparison } from '../types/api';

export interface VoyageRecord {
  id: string; // voyage_id from the backend
  createdAt: string; // ISO time the response was received
  request: RouteETARequest;
  /** The route shown in Voyage Analysis: options.routes[options.selected] when options exist. */
  response: RouteETAResponse;
  /** Alternative routes from POST /route/options (absent for voyages planned before alternatives). */
  options?: VoyageRouteOptions;
}

export interface VoyageRouteOptions {
  routes: RouteOptionResponse[];
  note: string | null;
  selected: number;
  /** Absent in voyages stored before the backend returned them. */
  limitations?: string[];
  discarded?: DiscardedRouteCandidate[];
  comparison?: RouteOptionsComparison;
}

const HISTORY_KEY = 'voyageiq.history.v1';
const CURRENT_KEY = 'voyageiq.current.v1';
export const HISTORY_LIMIT = 12;

function isRecord(x: unknown): x is VoyageRecord {
  if (!x || typeof x !== 'object') return false;
  const r = x as VoyageRecord;
  return typeof r.id === 'string' && !!r.request && !!r.response && Array.isArray(r.response.coordinates);
}

export function loadHistory(): VoyageRecord[] {
  try {
    const raw = localStorage.getItem(HISTORY_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed.filter(isRecord).slice(0, HISTORY_LIMIT) : [];
  } catch {
    return [];
  }
}

export function saveHistory(history: VoyageRecord[]): void {
  try {
    localStorage.setItem(HISTORY_KEY, JSON.stringify(history.slice(0, HISTORY_LIMIT)));
  } catch {
    // Quota exceeded or storage disabled: keep the in-memory history only.
  }
}

export function loadCurrentId(): string | null {
  try {
    return sessionStorage.getItem(CURRENT_KEY);
  } catch {
    return null;
  }
}

export function saveCurrentId(id: string | null): void {
  try {
    if (id) sessionStorage.setItem(CURRENT_KEY, id);
    else sessionStorage.removeItem(CURRENT_KEY);
  } catch {
    // ignore
  }
}

/*
 * Count of successful route calculations made in this browser. Unlike the
 * history (capped at HISTORY_LIMIT and user-removable) it only ever grows.
 * When it was never recorded (data saved before the counter existed) the
 * saved history is the best known lower bound.
 */
const ROUTE_COUNT_KEY = 'voyageiq.routeCount.v1';

export function loadRouteCount(fallback: number): number {
  try {
    const n = Number(localStorage.getItem(ROUTE_COUNT_KEY));
    return Number.isInteger(n) && n > 0 ? Math.max(n, fallback) : fallback;
  } catch {
    return fallback;
  }
}

export function saveRouteCount(n: number): void {
  try {
    localStorage.setItem(ROUTE_COUNT_KEY, String(n));
  } catch {
    // ignore
  }
}

/*
 * Saved routes (bookmarks). Kept under their own key, separate from the
 * rolling 12-entry history, so a bookmarked voyage is never pushed out when
 * new voyages are calculated. Each entry holds the full record (request +
 * backend response): that is what Voyage Analysis needs to reopen it after it
 * has left the history.
 */
const SAVED_KEY = 'voyageiq.saved.v1';
/** Upper bound so bookmarks cannot fill browser storage unnoticed. */
export const SAVED_LIMIT = 30;

export interface SavedRoute {
  savedAt: string; // ISO time the user bookmarked it
  record: VoyageRecord;
}

/** Outcome of a write to browser storage. */
export type StorageWrite = { ok: true } | { ok: false; reason: 'quota' | 'unavailable' };

function writeJson(key: string, value: unknown): StorageWrite {
  try {
    localStorage.setItem(key, JSON.stringify(value));
    return { ok: true };
  } catch (e) {
    const quota = e instanceof DOMException && (e.name === 'QuotaExceededError' || e.code === 22);
    return { ok: false, reason: quota ? 'quota' : 'unavailable' };
  }
}

export function loadSaved(): SavedRoute[] {
  try {
    const raw = localStorage.getItem(SAVED_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed)
      ? parsed.filter((s): s is SavedRoute => !!s && typeof s === 'object' && typeof s.savedAt === 'string' && isRecord(s.record))
      : [];
  } catch {
    return [];
  }
}

export function saveSaved(saved: SavedRoute[]): StorageWrite {
  return writeJson(SAVED_KEY, saved);
}

/** Approximate bytes a key occupies in localStorage (UTF-16: two bytes per character). */
export function storedBytes(key: 'history' | 'saved'): number | null {
  try {
    const raw = localStorage.getItem(key === 'history' ? HISTORY_KEY : SAVED_KEY);
    return raw ? raw.length * 2 : 0;
  } catch {
    return null;
  }
}
