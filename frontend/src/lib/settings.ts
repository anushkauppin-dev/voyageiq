import type { BaseLayerId } from '../components/map/basemaps';

/**
 * Display preferences kept in this browser. Only settings the frontend
 * actually applies live here (see pages/SettingsPage.tsx).
 */
export interface AppSettings {
  /** Basemap every application map starts with (the map's layer menu can still switch it). */
  defaultBasemap: BaseLayerId;
}

const SETTINGS_KEY = 'voyageiq.settings.v1';
export const DEFAULT_SETTINGS: AppSettings = { defaultBasemap: 'ocean' };
const BASEMAPS: BaseLayerId[] = ['ocean', 'dark', 'satellite'];

export function loadSettings(): AppSettings {
  try {
    const raw = localStorage.getItem(SETTINGS_KEY);
    const parsed = raw ? (JSON.parse(raw) as Partial<AppSettings>) : {};
    return {
      defaultBasemap: BASEMAPS.includes(parsed.defaultBasemap as BaseLayerId) ? (parsed.defaultBasemap as BaseLayerId) : DEFAULT_SETTINGS.defaultBasemap,
    };
  } catch {
    return DEFAULT_SETTINGS;
  }
}

/** Returns false when browser storage refused the write. */
export function saveSettings(s: AppSettings): boolean {
  try {
    localStorage.setItem(SETTINGS_KEY, JSON.stringify(s));
    return true;
  } catch {
    return false;
  }
}
