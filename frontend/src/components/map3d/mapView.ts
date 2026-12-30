/**
 * Small, eagerly loaded helpers for the 2D/3D map switch. Everything heavy
 * (MapLibre GL JS, terrain styles) lives in the lazily loaded Maritime3DMap chunk.
 */

export type MapViewMode = '2d' | '3d';

const STORAGE_KEY = 'voyageiq.mapView';

export function loadMapView(): MapViewMode {
  try {
    return localStorage.getItem(STORAGE_KEY) === '3d' ? '3d' : '2d';
  } catch {
    return '2d';
  }
}

export function saveMapView(mode: MapViewMode) {
  try {
    localStorage.setItem(STORAGE_KEY, mode);
  } catch {
    /* storage unavailable: the choice simply is not remembered */
  }
}

let webglCache: boolean | null = null;

/** True when the browser can create a WebGL context (MapLibre needs WebGL 2 or 1). */
export function hasWebGL(): boolean {
  if (webglCache !== null) return webglCache;
  try {
    const c = document.createElement('canvas');
    webglCache = !!(c.getContext('webgl2') || c.getContext('webgl'));
  } catch {
    webglCache = false;
  }
  return webglCache;
}

export const prefersReducedMotion = () =>
  typeof window !== 'undefined' && !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
