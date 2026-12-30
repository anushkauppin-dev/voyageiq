import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { flushSync } from 'react-dom';
import { ApiError, api } from '../services/api';
import type { RouteETARequest, RouteETAResponse, RouteOptionsResponse, RouteWeatherFields, WeatherRequestFailure, WeatherRequestFields } from '../types/api';
import { applyRouteWeather, hasPendingWeather, pendingAnalyses, recommendRoute, weatherFailure, weatherRetry, weatherRetryFailure, weatherRetryPending } from '../lib/routeOptions';
import { EMPTY_FORM, fromEtaRequest } from '../lib/validation';
import type { PlannerFormValues } from '../lib/validation';
import { loadCurrentId, loadHistory, loadRouteCount, loadSaved, saveCurrentId, saveHistory, saveRouteCount, saveSaved, HISTORY_LIMIT, SAVED_LIMIT } from './voyageStorage';
import type { SavedRoute, VoyageRecord } from './voyageStorage';

/** Result of bookmarking a voyage, for the caller to report. */
export type SaveRouteResult = 'saved' | 'already_saved' | 'not_found' | 'limit' | 'storage_full' | 'storage_unavailable';

interface VoyageState {
  /** Planner form values survive navigation between pages. */
  draft: PlannerFormValues;
  setDraft: (next: PlannerFormValues | ((prev: PlannerFormValues) => PlannerFormValues)) => void;

  current: VoyageRecord | null;
  history: VoyageRecord[];
  isPlanning: boolean;
  /** Successful route calculations made in this browser (never decreases). */
  routesAnalyzed: number;
  lastError: ApiError | null;

  /**
   * Calls POST /route/plan (up to three routes with ETA and fuel, no weather; falls back to
   * /route/options, then /route/eta). Resolves to the stored record as soon as the routes are
   * known, or throws ApiError. Weather then arrives route by route from POST /route/analysis.
   */
  planVoyage: (req: RouteETARequest) => Promise<VoyageRecord>;
  /**
   * Shows another of the current voyage's route options, in every stored copy (History and
   * Saved Routes). Returns false when browser storage refused the change (nothing changed).
   */
  selectRouteOption: (index: number) => boolean;
  /**
   * Puts one route of the current voyage back in the weather queue (same route, signature,
   * ETA and fuel; nothing is planned again). False when a retry is not allowed or already queued.
   */
  retryWeather: (index: number) => boolean;
  cancelPlanning: () => void;
  selectVoyage: (id: string) => void;
  clearCurrent: () => void;
  removeFromHistory: (id: string) => void;
  clearHistory: () => void;

  /** Bookmarked voyages, stored separately from the rolling history (newest first). */
  saved: SavedRoute[];
  isSaved: (id: string) => boolean;
  saveRoute: (id: string) => SaveRouteResult;
  /** Returns false when browser storage refused the change. */
  removeSaved: (id: string) => boolean;
  clearSaved: () => boolean;
}

const Ctx = createContext<VoyageState | null>(null);

export function VoyageProvider({ children }: { children: ReactNode }) {
  const [history, setHistory] = useState<VoyageRecord[]>(() => loadHistory());
  const [saved, setSaved] = useState<SavedRoute[]>(() => loadSaved());
  const [currentId, setCurrentId] = useState<string | null>(() => {
    const id = loadCurrentId();
    return id && (loadHistory().some((h) => h.id === id) || loadSaved().some((s) => s.record.id === id)) ? id : null;
  });
  const [draft, setDraft] = useState<PlannerFormValues>(() => {
    const id = loadCurrentId();
    const rec = loadHistory().find((h) => h.id === id) ?? loadSaved().find((s) => s.record.id === id)?.record;
    if (!rec) return EMPTY_FORM;
    // Restore the last voyage's inputs (lazy import avoided: helper is pure)
    return draftFromRecord(rec);
  });
  const [isPlanning, setIsPlanning] = useState(false);
  const [routesAnalyzed, setRoutesAnalyzed] = useState(() => loadRouteCount(loadHistory().length));
  const [lastError, setLastError] = useState<ApiError | null>(null);
  const controllerRef = useRef<AbortController | null>(null);
  const inFlightRef = useRef(false);

  const setCurrent = useCallback((id: string | null) => {
    setCurrentId(id);
    saveCurrentId(id);
  }, []);

  const planVoyage = useCallback(
    async (req: RouteETARequest) => {
      // Guard against duplicate submissions (double-clicks, Enter + click).
      if (inFlightRef.current) throw new ApiError('aborted', 'A route request is already in progress.');
      inFlightRef.current = true;
      const ctrl = new AbortController();
      controllerRef.current = ctrl;
      setIsPlanning(true);
      setLastError(null);
      try {
        let options: VoyageRecord['options'];
        let response: RouteETAResponse;
        const notAvailable = (e: unknown) => e instanceof ApiError && (e.status === 404 || e.status === 405);
        // Phase 1 (two-phase flow); a backend without it answers 404 and the older single request is used.
        const planOrOptions = async (): Promise<RouteOptionsResponse> => {
          try {
            return await api.routePlan(req, { signal: ctrl.signal });
          } catch (e) {
            if (!notAvailable(e)) throw e;
            return api.routeOptions(req, { signal: ctrl.signal });
          }
        };
        try {
          const res = await planOrOptions();
          const rec = recommendRoute(res.routes, res.comparison);
          const selected = rec?.index ?? 0;
          options = {
            routes: res.routes,
            note: res.note,
            selected,
            limitations: res.limitations,
            discarded: res.discarded,
            comparison: res.comparison,
          };
          response = res.routes[selected];
        } catch (e) {
          // A backend without POST /route/options: plan the single route as before.
          if (!notAvailable(e)) throw e;
          response = await api.routeEta(req, { signal: ctrl.signal });
        }
        if (!response || !response.route_found) {
          throw new ApiError('route', response?.error_detail || 'No valid maritime route was found.');
        }
        const record: VoyageRecord = {
          id: options ? options.routes[0].voyage_id : response.voyage_id,
          createdAt: new Date().toISOString(),
          request: req,
          response,
          ...(options ? { options } : {}),
        };
        setHistory((prev) => {
          const next = [record, ...prev.filter((h) => h.id !== record.id)].slice(0, HISTORY_LIMIT);
          saveHistory(next);
          return next;
        });
        setRoutesAnalyzed((n) => {
          saveRouteCount(n + 1);
          return n + 1;
        });
        setCurrent(record.id);
        return record;
      } catch (e) {
        const err = e instanceof ApiError ? e : new ApiError('http', e instanceof Error ? e.message : String(e));
        if (err.kind !== 'aborted') setLastError(err);
        throw err;
      } finally {
        inFlightRef.current = false;
        controllerRef.current = null;
        setIsPlanning(false);
      }
    },
    [setCurrent],
  );

  const cancelPlanning = useCallback(() => controllerRef.current?.abort(), []);

  // ---- Phase 2: weather for each planned route (POST /route/analysis) ----------
  // One route at a time (the server also runs lookups one at a time). After every request
  // the queue looks at the latest stored voyage, so the route shown now goes next. An answer
  // is applied only to the route with the same voyage id and route signature, so it can
  // never land on another route or another voyage.
  const analysisRef = useRef<{ id: string; ctrl: AbortController } | null>(null);
  /** Route signatures already requested in this page session (no duplicates; cleared by a manual retry). */
  const requestedRef = useRef<Set<string>>(new Set());
  /** The signature whose request is in flight, if any. */
  const analysisInFlightRef = useRef<string | null>(null);
  const historyRef = useRef(history);
  const savedRef = useRef(saved);
  useEffect(() => {
    historyRef.current = history;
    savedRef.current = saved;
  }, [history, saved]);
  const latestRecord = useCallback(
    (id: string) => historyRef.current.find((h) => h.id === id) ?? savedRef.current.find((s) => s.record.id === id)?.record ?? null,
    [],
  );
  // Bumped when a queue run ends, so a route put back in the queue meanwhile is picked up.
  const [queueTick, setQueueTick] = useState(0);

  const applyWeather = useCallback((recordId: string, voyageId: string, signature: string, weather: Partial<RouteWeatherFields> & WeatherRequestFields) => {
    setHistory((prev) => {
      let changed = false;
      const next = prev.map((h) => {
        if (h.id !== recordId) return h;
        const u = applyRouteWeather(h, voyageId, signature, weather);
        if (u !== h) changed = true;
        return u;
      });
      if (!changed) return prev;
      saveHistory(next);
      return next;
    });
    setSaved((prev) => {
      let changed = false;
      const next = prev.map((sv) => {
        if (sv.record.id !== recordId) return sv;
        const u = applyRouteWeather(sv.record, voyageId, signature, weather);
        if (u === sv.record) return sv;
        changed = true;
        return { ...sv, record: u };
      });
      // Like every saved-route change: state follows only what browser storage accepted.
      return changed && saveSaved(next).ok ? next : prev;
    });
  }, []);

  const runAnalysis = useCallback(
    async (rec: VoyageRecord) => {
      if (analysisRef.current?.id === rec.id) return; // already loading this voyage's weather
      analysisRef.current?.ctrl.abort(); // another voyage was opened: its routes stay 'pending' and resume when reopened
      const ctrl = new AbortController();
      analysisRef.current = { id: rec.id, ctrl };
      try {
        for (;;) {
          if (ctrl.signal.aborted) return;
          // The latest stored copy: the selection may have changed, or a route been retried.
          const latest = latestRecord(rec.id) ?? rec;
          const route = pendingAnalyses(latest).find((r) => !requestedRef.current.has(r.route_signature));
          if (!route) break;
          const sig = route.route_signature;
          requestedRef.current.add(sig);
          analysisInFlightRef.current = sig;
          const body = {
            voyage_id: route.voyage_id,
            route_signature: sig,
            coordinates: route.coordinates,
            total_distance_km: route.total_distance_km,
          };
          try {
            let res;
            try {
              res = await api.routeAnalysis(body, { signal: ctrl.signal });
            } catch (e) {
              // One automatic retry, about 3 s later, only when the request itself did not complete.
              if (!(e instanceof ApiError) || !autoRetryable(e)) throw e;
              await abortableDelay(ANALYSIS_RETRY_DELAY_MS, ctrl.signal);
              res = await api.routeAnalysis(body, { signal: ctrl.signal });
            }
            if (res.voyage_id !== route.voyage_id || res.route_signature !== sig) {
              applyWeather(rec.id, route.voyage_id, sig, weatherFailure('the answer belonged to another route', 'other'));
              continue;
            }
            applyWeather(rec.id, route.voyage_id, sig, {
              total_segments: res.total_segments,
              environmental_summary: res.environmental_summary,
              weather_status: res.weather_status,
              weather_available: res.weather_available,
              weather_sources: res.weather_sources,
              weather_warnings: res.weather_warnings,
              weather_request_failure: undefined,
              weather_retry_from: undefined,
            });
          } catch (e) {
            if ((e instanceof ApiError && e.kind === 'aborted') || ctrl.signal.aborted) {
              requestedRef.current.delete(sig); // not answered: asked again when the voyage is reopened
              return;
            }
            const { kind, reason } = analysisFailure(e);
            const now = (latestRecord(rec.id) ?? rec).options?.routes.find((r) => r.route_signature === sig) ?? route;
            applyWeather(rec.id, route.voyage_id, sig, weatherRetryFailure(now, reason, kind));
          } finally {
            if (analysisInFlightRef.current === sig) analysisInFlightRef.current = null;
          }
        }
      } finally {
        if (analysisRef.current?.ctrl === ctrl) {
          analysisRef.current = null;
          if (!ctrl.signal.aborted) setQueueTick((t) => t + 1);
        }
      }
    },
    [applyWeather, latestRecord],
  );

  const retryWeather = useCallback(
    (index: number): boolean => {
      const rec = currentId ? latestRecord(currentId) : null;
      const route = rec?.options?.routes[index];
      if (!rec || !route || !route.route_signature || !weatherRetry(route).enabled) return false;
      if (analysisInFlightRef.current === route.route_signature || route.weather_status === 'pending') return false; // already queued
      requestedRef.current.delete(route.route_signature);
      applyWeather(rec.id, route.voyage_id, route.route_signature, weatherRetryPending(route));
      return true;
    },
    [currentId, latestRecord, applyWeather],
  );

  // The selected route is applied to every stored copy of the voyage (History and Saved
  // Routes hold separate copies), so a saved-only voyage can switch routes and both pages
  // always show the same selection. Both updates build on the latest state (like the
  // weather updates), so a weather result arriving at the same moment is never lost.
  // Saved Routes goes first and synchronously (flushSync): if browser storage refuses it,
  // nothing changes and false is returned for the caller to report.
  const selectRouteOption = useCallback(
    (index: number): boolean => {
      if (!currentId) return true;
      let ok = true;
      flushSync(() => {
        setSaved((prev) => {
          const next = prev.map((sv) => {
            const record = sv.record.id === currentId ? withSelectedRoute(sv.record, index) : sv.record;
            return record === sv.record ? sv : { ...sv, record };
          });
          if (next.every((sv, i) => sv === prev[i])) return prev;
          ok = saveSaved(next).ok;
          return ok ? next : prev;
        });
      });
      if (!ok) return false;
      setHistory((prev) => {
        const next = prev.map((h) => (h.id === currentId ? withSelectedRoute(h, index) : h));
        if (next.every((h, i) => h === prev[i])) return prev;
        saveHistory(next);
        return next;
      });
      return true;
    },
    [currentId],
  );

  const selectVoyage = useCallback(
    (id: string) => {
      // A bookmarked voyage stays openable after it has left the 12-entry history.
      const rec = history.find((h) => h.id === id) ?? saved.find((s) => s.record.id === id)?.record;
      if (!rec) return;
      setCurrent(id);
      setDraft(draftFromRecord(rec));
      setLastError(null);
    },
    [history, saved, setCurrent],
  );

  const clearCurrent = useCallback(() => {
    setCurrent(null);
    setLastError(null);
  }, [setCurrent]);

  const removeFromHistory = useCallback(
    (id: string) => {
      setHistory((prev) => {
        const next = prev.filter((h) => h.id !== id);
        saveHistory(next);
        return next;
      });
      if (id === currentId && !saved.some((s) => s.record.id === id)) setCurrent(null);
    },
    [currentId, saved, setCurrent],
  );

  const clearHistory = useCallback(() => {
    setHistory([]);
    saveHistory([]);
    if (!saved.some((s) => s.record.id === currentId)) setCurrent(null);
  }, [saved, currentId, setCurrent]);

  // ---- Saved routes (bookmarks) ----------------------------------------
  // State only changes after browser storage accepted the write, so what the
  // page shows is always what will still be there after a reload.
  const savedIds = useMemo(() => new Set(saved.map((s) => s.record.id)), [saved]);
  const isSaved = useCallback((id: string) => savedIds.has(id), [savedIds]);

  const saveRoute = useCallback(
    (id: string): SaveRouteResult => {
      if (savedIds.has(id)) return 'already_saved';
      const rec = history.find((h) => h.id === id);
      if (!rec) return 'not_found';
      if (saved.length >= SAVED_LIMIT) return 'limit';
      const next = [{ savedAt: new Date().toISOString(), record: rec }, ...saved];
      const res = saveSaved(next);
      if (!res.ok) return res.reason === 'quota' ? 'storage_full' : 'storage_unavailable';
      setSaved(next);
      return 'saved';
    },
    [history, saved, savedIds],
  );

  const removeSaved = useCallback(
    (id: string) => {
      const next = saved.filter((s) => s.record.id !== id);
      if (!saveSaved(next).ok) return false;
      setSaved(next);
      if (id === currentId && !history.some((h) => h.id === id)) setCurrent(null);
      return true;
    },
    [saved, history, currentId, setCurrent],
  );

  const clearSaved = useCallback(() => {
    if (!saveSaved([]).ok) return false;
    setSaved([]);
    if (!history.some((h) => h.id === currentId)) setCurrent(null);
    return true;
  }, [history, currentId, setCurrent]);

  const current = useMemo(
    () => history.find((h) => h.id === currentId) ?? saved.find((s) => s.record.id === currentId)?.record ?? null,
    [history, saved, currentId],
  );

  // Starts (or, after a reload, resumes) the weather lookups of the open voyage.
  // No cleanup abort on purpose: a remount must not cancel and repeat a lookup.
  useEffect(() => {
    if (current && hasPendingWeather(current)) void runAnalysis(current);
  }, [current, runAnalysis, queueTick]);

  const value = useMemo<VoyageState>(
    () => ({
      draft,
      setDraft,
      current,
      history,
      isPlanning,
      routesAnalyzed,
      lastError,
      planVoyage,
      selectRouteOption,
      retryWeather,
      cancelPlanning,
      selectVoyage,
      clearCurrent,
      removeFromHistory,
      clearHistory,
      saved,
      isSaved,
      saveRoute,
      removeSaved,
      clearSaved,
    }),
    [draft, current, history, isPlanning, routesAnalyzed, lastError, planVoyage, selectRouteOption, retryWeather, cancelPlanning, selectVoyage, clearCurrent, removeFromHistory, clearHistory, saved, isSaved, saveRoute, removeSaved, clearSaved],
  );

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

/** The record showing route option `index` (its own ETA, fuel and weather); the same object when nothing changes. */
function withSelectedRoute(rec: VoyageRecord, index: number): VoyageRecord {
  const opts = rec.options;
  if (!opts || !opts.routes[index] || (opts.selected === index && rec.response === opts.routes[index])) return rec;
  return { ...rec, response: opts.routes[index], options: { ...opts, selected: index } };
}

function draftFromRecord(rec: VoyageRecord): PlannerFormValues {
  return fromEtaRequest(rec.request);
}

// oxlint-disable-next-line react/only-export-components
export function useVoyage(): VoyageState {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error('useVoyage must be used inside VoyageProvider');
  return ctx;
}

/** Delay before the single automatic retry of a weather request that did not complete. */
export const ANALYSIS_RETRY_DELAY_MS = 3_000;

/**
 * Retried once automatically: the request did not complete in the browser, or the dev
 * proxy could not reach the backend. Not retried: HTTP 409 (the route signature is no
 * longer accepted), validation and server errors, and timeouts (the backend may still be
 * working on the first request, so a retry could duplicate it).
 */
function autoRetryable(e: ApiError): boolean {
  return e.kind === 'network' && !e.message.startsWith('The backend returned a non-JSON');
}

function abortableDelay(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) return reject(new ApiError('aborted', 'Request cancelled.'));
    const t = setTimeout(() => {
      signal.removeEventListener('abort', onAbort);
      resolve();
    }, ms);
    const onAbort = () => {
      clearTimeout(t);
      reject(new ApiError('aborted', 'Request cancelled.'));
    };
    signal.addEventListener('abort', onAbort, { once: true });
  });
}

/** What the failure of a weather request actually tells us, in words that claim no more than that. */
function analysisFailure(e: unknown): { kind: WeatherRequestFailure; reason: string } {
  if (!(e instanceof ApiError)) return { kind: 'other', reason: e instanceof Error ? e.message : String(e) };
  if (e.kind === 'network') {
    if (e.status) {
      return { kind: 'proxy', reason: `The development server could not reach the VoyageIQ backend (HTTP ${e.status}), so the weather request was not processed. It was tried twice` };
    }
    if (e.message.startsWith('The backend returned a non-JSON')) return { kind: 'other', reason: e.message };
    return {
      kind: 'network',
      reason: 'The weather request could not be completed from this browser (it was tried twice). The backend may not have received it. This can happen when the network drops or the browser suspends a background tab',
    };
  }
  if (e.kind === 'timeout') return { kind: 'timeout', reason: `${e.message} The backend may still have been looking up the weather` };
  if (e.status === 409) return { kind: 'conflict', reason: e.message };
  if (e.kind === 'server') return { kind: 'server', reason: e.message };
  return { kind: 'other', reason: e.message };
}
