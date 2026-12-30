/**
 * Reference marker positions for the chokepoints defined in
 * app/routing/chokepoints.py. The backend reports traversed chokepoints by
 * `name` and lists supported/unsupported ones by `key` in /health; both are
 * matched here. Positions are approximate centres used only to place markers.
 */
export interface ChokepointRef {
  key: string;
  name: string;
  shortName: string;
  lat: number;
  lon: number;
  zoom: number;
}

export const CHOKEPOINT_REFS: ChokepointRef[] = [
  { key: 'suez_canal', name: 'Suez Canal & Red Sea Corridor', shortName: 'Suez', lat: 30.55, lon: 32.34, zoom: 7 },
  { key: 'bab_el_mandeb', name: 'Bab-el-Mandeb Strait', shortName: 'Bab-el-Mandeb', lat: 12.65, lon: 43.35, zoom: 8 },
  { key: 'strait_of_hormuz', name: 'Strait of Hormuz', shortName: 'Hormuz', lat: 26.5, lon: 56.4, zoom: 8 },
  { key: 'strait_of_malacca', name: 'Strait of Malacca & Singapore Strait', shortName: 'Malacca', lat: 2.2, lon: 102.5, zoom: 7 },
  { key: 'strait_of_gibraltar', name: 'Strait of Gibraltar & Alboran Sea Corridor', shortName: 'Gibraltar', lat: 35.95, lon: -5.6, zoom: 8 },
  { key: 'english_channel', name: 'English Channel & Strait of Dover', shortName: 'Dover', lat: 51.0, lon: 1.45, zoom: 7 },
  { key: 'panama_canal', name: 'Panama Canal', shortName: 'Panama', lat: 9.1, lon: -79.7, zoom: 9 },
];

export function findChokepoint(nameOrKey: string): ChokepointRef | undefined {
  const q = nameOrKey.trim().toLowerCase();
  return CHOKEPOINT_REFS.find((c) => c.key === q || c.name.toLowerCase() === q);
}
