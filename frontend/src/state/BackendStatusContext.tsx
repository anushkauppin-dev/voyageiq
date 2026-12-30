import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { HEALTH_POLL_MS } from '../config';
import { ApiError, api } from '../services/api';
import type { HealthResponse, RootResponse } from '../types/api';

export type ConnectionState = 'checking' | 'online' | 'degraded' | 'offline';

interface BackendStatus {
  state: ConnectionState;
  health: HealthResponse | null;
  root: RootResponse | null;
  error: string | null;
  lastChecked: Date | null;
  refresh: () => void;
}

const Ctx = createContext<BackendStatus | null>(null);

export function BackendStatusProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<ConnectionState>('checking');
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [root, setRoot] = useState<RootResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [lastChecked, setLastChecked] = useState<Date | null>(null);
  const inFlight = useRef<AbortController | null>(null);

  const check = useCallback(async () => {
    inFlight.current?.abort();
    const ctrl = new AbortController();
    inFlight.current = ctrl;
    try {
      const [h, r] = await Promise.all([
        api.health({ signal: ctrl.signal }),
        api.root({ signal: ctrl.signal }).catch(() => null),
      ]);
      if (ctrl.signal.aborted) return;
      setHealth(h);
      setRoot(r);
      setError(null);
      setState(h.status === 'healthy' && h.data_loaded && h.graph_loaded ? 'online' : 'degraded');
    } catch (e) {
      if (ctrl.signal.aborted || (e instanceof ApiError && e.kind === 'aborted')) return;
      setState('offline');
      setError(e instanceof Error ? e.message : 'Backend unreachable');
    } finally {
      if (!ctrl.signal.aborted) setLastChecked(new Date());
    }
  }, []);

  useEffect(() => {
    // Initial check plus periodic polling; check() only sets state after awaiting the network.
    const first = window.setTimeout(check, 0);
    const id = window.setInterval(check, HEALTH_POLL_MS);
    return () => {
      window.clearTimeout(first);
      window.clearInterval(id);
      inFlight.current?.abort();
    };
  }, [check]);

  const value = useMemo(
    () => ({ state, health, root, error, lastChecked, refresh: check }),
    [state, health, root, error, lastChecked, check],
  );

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

// oxlint-disable-next-line react/only-export-components
export function useBackendStatus(): BackendStatus {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error('useBackendStatus must be used inside BackendStatusProvider');
  return ctx;
}
