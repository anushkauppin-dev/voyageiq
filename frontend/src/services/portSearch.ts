/**
 * Global seaport / coastal-location search for the Origin and Destination fields.
 *
 * Two sources are combined:
 *
 * 1. A bundled port index (src/data/ports.generated.json, built by
 *    scripts/build_port_index.py from the NGA World Port Index). It holds every
 *    listed port that lies within 40 km of mapped sea water (OSM water
 *    polygons, the backend's own water dataset), so inland river and lake ports
 *    are excluded. It is searched locally, so there are no rate limits. It is
 *    loaded lazily on first use.
 *
 * 2. Photon (https://photon.komoot.io), an OpenStreetMap geocoder built for
 *    type-ahead search. Only terminals, harbours, marinas and piers are
 *    requested, and a result is kept only if it lies within 40 km of an
 *    indexed seaport, which drops piers on inland lakes and reservoirs. It
 *    fills gaps the World Port Index does not list.
 *
 * Neither source guarantees that the coordinates are navigable water. The
 * backend still snaps them to water and validates connectivity.
 */
import { PLACE_SEARCH_URL } from '../config';
import { haversineKm } from '../lib/geo';
import { PORTS } from '../data/presets';

export type PlaceSource = 'port' | 'osm';

export interface PlaceResult {
  id: string;
  name: string;
  /** Second line: subdivision / city and country. */
  detail: string;
  country: string;
  lat: number;
  lon: number;
  source: PlaceSource;
  /** Short type label, e.g. "Seaport", "Ferry terminal". */
  kind: string;
  /** UN/LOCODE, where the World Port Index gives one (port results only). */
  locode?: string;
  /** Distance from the listed position to mapped sea water (port results only). */
  waterKm?: number;
}

/** Label shown with a selected place: "Rotterdam, Netherlands". */
export function placeLabel(p: Pick<PlaceResult, 'name' | 'country'>): string {
  return p.country ? `${p.name}, ${p.country}` : p.name;
}

// ---------------------------------------------------------------------------
// Local port index (World Port Index)
// ---------------------------------------------------------------------------

type RawPort = [name: string, ascii: string, cc: string, sub: string, lat: number, lon: number, locode: string, waterKm: number];

interface IndexedPort {
  result: PlaceResult;
  /** Normalised "name ascii-name" text. */
  nameKey: string;
  /** Normalised name without any bracketed part: "Kochi (Cochin)" -> "kochi". */
  exactKey: string;
  countryKey: string;
  locodeKey: string;
}

export interface PortIndex {
  ports: IndexedPort[];
  /** 1°×1° grid buckets of port positions for proximity checks. */
  grid: Map<string, Array<{ lat: number; lon: number }>>;
  maxWaterKm: number;
}

interface PortIndexFile {
  countries: Record<string, string>;
  ports: RawPort[];
  maxWaterKm: number;
}

let indexPromise: Promise<PortIndex> | null = null;

export function loadPortIndex(): Promise<PortIndex> {
  if (!indexPromise) {
    indexPromise = import('../data/ports.generated.json')
      .then((mod) => buildIndex(mod.default as unknown as PortIndexFile))
      .catch((err: unknown) => {
        indexPromise = null; // allow a retry
        throw err;
      });
  }
  return indexPromise;
}

const cellKey = (lat: number, lon: number) => `${Math.floor(lat)}:${Math.floor(lon)}`;

function buildIndex(data: PortIndexFile): PortIndex {
  const grid: PortIndex['grid'] = new Map();
  const ports = data.ports.map(([name, ascii, cc, sub, lat, lon, locode, waterKm], i): IndexedPort => {
    const country = data.countries[cc] ?? cc;
    const key = cellKey(lat, lon);
    let bucket = grid.get(key);
    if (!bucket) grid.set(key, (bucket = []));
    bucket.push({ lat, lon });
    return {
      result: {
        id: `wpi:${i}`,
        name,
        detail: [sub && `${sub} ·`, country].filter(Boolean).join(' '),
        country,
        lat,
        lon,
        source: 'port',
        kind: waterKm > 10 ? `Seaport · listed ${Math.round(waterKm)} km from sea` : 'Seaport',
        locode: locode || undefined,
        waterKm,
      },
      nameKey: normalise(`${name} ${ascii}`),
      exactKey: normalise(name.split('(')[0]),
      countryKey: normalise(`${country} ${cc}`),
      locodeKey: locode.toLowerCase(),
    };
  });
  return { ports, grid, maxWaterKm: data.maxWaterKm };
}

/** Lower-case, strip diacritics and punctuation. */
export function normalise(s: string): string {
  return s
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, ' ')
    .trim();
}

/** Words people add around a port name that the index mostly does not use. */
const FILLER = new Set(['port', 'ports', 'of', 'the', 'harbour', 'harbor', 'seaport', 'terminal', 'terminals', 'docks']);

/** Splits a query into search tokens, dropping filler words like "Port of". */
export function queryTokens(query: string): string[] {
  const all = normalise(query).split(' ').filter(Boolean);
  const meaningful = all.filter((t) => !FILLER.has(t));
  return meaningful.length > 0 ? meaningful : all;
}

function wordStart(hay: string, token: string): boolean {
  return hay.startsWith(token) || hay.includes(` ${token}`);
}

/** Ranked local search. Every token must match the name, country or LOCODE. */
export function searchPortIndex(index: PortIndex, query: string, limit = 8): PlaceResult[] {
  const tokens = queryTokens(query);
  if (tokens.length === 0) return [];
  const scored: Array<{ p: IndexedPort; score: number }> = [];
  for (const p of index.ports) {
    let score = 0;
    let nameHits = 0;
    let ok = true;
    for (const t of tokens) {
      let nameScore = 0;
      if (p.nameKey.startsWith(t)) nameScore = 4;
      else if (wordStart(p.nameKey, t)) nameScore = 3;

      if (p.locodeKey === t) score += 6;
      else if (nameScore > 0) {
        score += nameScore;
        nameHits++;
      } else if (wordStart(p.countryKey, t)) score += 1;
      else {
        ok = false;
        break;
      }
    }
    if (!ok || (nameHits === 0 && !tokens.some((t) => t === p.locodeKey))) continue;
    // Exact name match ranks first; then prefer ports right on the water.
    const wanted = tokens.join(' ');
    if (p.exactKey === wanted) score += 4;
    else if (p.nameKey === wanted || p.nameKey.split(' ')[0] === wanted) score += 3;
    score -= Math.min(p.result.waterKm ?? 0, 40) / 40;
    scored.push({ p, score });
  }
  scored.sort((a, b) => b.score - a.score || a.p.result.name.length - b.p.result.name.length);
  return scored.slice(0, limit).map((s) => s.p.result);
}

/** True when a point lies within `km` of any indexed seaport. */
export function nearIndexedPort(index: PortIndex, lat: number, lon: number, km: number): boolean {
  const span = Math.ceil(km / 111) + 1;
  const la0 = Math.floor(lat);
  const lo0 = Math.floor(lon);
  for (let dla = -span; dla <= span; dla++) {
    for (let dlo = -span; dlo <= span; dlo++) {
      let lo = lo0 + dlo;
      if (lo < -180) lo += 360;
      else if (lo >= 180) lo -= 360;
      const bucket = index.grid.get(`${la0 + dla}:${lo}`);
      if (!bucket) continue;
      for (const p of bucket) if (haversineKm({ lat, lon }, p) <= km) return true;
    }
  }
  return false;
}

// ---------------------------------------------------------------------------
// Photon (OpenStreetMap) live search
// ---------------------------------------------------------------------------

/** OSM tags requested from Photon: maritime facilities only. */
const PHOTON_TAGS = ['amenity:ferry_terminal', 'landuse:port', 'industrial:port', 'harbour', 'leisure:marina', 'man_made:pier', 'waterway:dock'];

const KIND_LABELS: Record<string, string> = {
  ferry_terminal: 'Ferry / cruise terminal',
  port: 'Port area',
  marina: 'Harbour / marina',
  pier: 'Pier',
  dock: 'Dock',
};

interface PhotonFeature {
  geometry: { coordinates: [number, number] };
  properties: {
    osm_type?: string;
    osm_id?: number;
    osm_key?: string;
    osm_value?: string;
    name?: string;
    city?: string;
    county?: string;
    state?: string;
    country?: string;
  };
}

const photonCache = new Map<string, PlaceResult[]>();

/** Live OSM search via Photon. Throws on network/HTTP errors (aborts included). */
export async function searchPhoton(index: PortIndex, query: string, signal: AbortSignal, limit = 6): Promise<PlaceResult[]> {
  if (!PLACE_SEARCH_URL) return [];
  const cacheKey = normalise(query);
  const cached = photonCache.get(cacheKey);
  if (cached) return cached;

  // Send only the meaningful words: "Port of Rotterdam" -> "Rotterdam", otherwise
  // Photon ranks unrelated places that are literally named "Port of …".
  const tokens = queryTokens(query);
  if (tokens.length === 0) return [];
  const url = new URL('/api/', PLACE_SEARCH_URL);
  url.searchParams.set('q', tokens.join(' '));
  url.searchParams.set('limit', '20');
  url.searchParams.set('lang', 'en');
  for (const tag of PHOTON_TAGS) url.searchParams.append('osm_tag', tag);

  const res = await fetch(url, { signal, headers: { Accept: 'application/json' } });
  if (!res.ok) throw new Error(`Place search failed (HTTP ${res.status})`);
  const body = (await res.json()) as { features?: PhotonFeature[] };

  const out: PlaceResult[] = [];
  const seen = new Set<string>();
  for (const f of body.features ?? []) {
    const p = f.properties;
    const [lon, lat] = f.geometry?.coordinates ?? [];
    if (!p.name || !Number.isFinite(lat) || !Number.isFinite(lon)) continue;
    // Coastal filter: must be near a known seaport (drops inland lake piers).
    if (!nearIndexedPort(index, lat, lon, index.maxWaterKm)) continue;
    const place = p.city ?? p.county ?? p.state ?? '';
    // Relevance: every query word must appear in the name, place or country
    // (drops fuzzy matches such as a Bangkok pier for "Mumbai").
    const hay = normalise(`${p.name} ${place} ${p.country ?? ''}`);
    if (!tokens.every((t) => wordStart(hay, t))) continue;
    const dedupe = `${normalise(p.name)}|${lat.toFixed(2)}|${lon.toFixed(2)}`;
    if (seen.has(dedupe)) continue;
    seen.add(dedupe);
    out.push({
      id: `osm:${p.osm_type ?? ''}${p.osm_id ?? dedupe}`,
      name: p.name,
      detail: [place && place !== p.name && `${place} ·`, p.country].filter(Boolean).join(' '),
      country: p.country ?? '',
      lat: Number(lat.toFixed(5)),
      lon: Number(lon.toFixed(5)),
      source: 'osm',
      kind: KIND_LABELS[p.osm_value ?? ''] ?? (p.osm_key === 'harbour' ? 'Harbour' : 'Maritime facility'),
    });
    if (out.length >= limit) break;
  }
  photonCache.set(cacheKey, out);
  return out;
}

/** Drops OSM results that duplicate a port index result (same name, within 5 km). */
export function mergeResults(local: PlaceResult[], osm: PlaceResult[]): PlaceResult[] {
  const extra = osm.filter(
    (o) => !local.some((l) => haversineKm(l, o) < 5 && normalise(l.name).split(' ')[0] === normalise(o.name).split(' ')[0]),
  );
  return [...local, ...extra];
}

// ---------------------------------------------------------------------------
// Remembered selections (so a selected port's name survives navigation/swap)
// ---------------------------------------------------------------------------

const LABELS_KEY = 'voyageiq.placeLabels';

const coordKey = (lat: number | string, lon: number | string) => `${Number(lat).toFixed(5)},${Number(lon).toFixed(5)}`;

function readLabels(): Record<string, string> {
  try {
    return JSON.parse(sessionStorage.getItem(LABELS_KEY) ?? '{}') as Record<string, string>;
  } catch {
    return {};
  }
}

export function rememberPlaceLabel(lat: number, lon: number, label: string): void {
  try {
    const labels = readLabels();
    labels[coordKey(lat, lon)] = label;
    const keys = Object.keys(labels);
    for (const k of keys.slice(0, Math.max(0, keys.length - 40))) delete labels[k];
    sessionStorage.setItem(LABELS_KEY, JSON.stringify(labels));
  } catch {
    /* storage unavailable: labels are cosmetic */
  }
}

/** Name of the place selected for these exact coordinates, if any. */
export function placeLabelFor(lat: string, lon: string): string | undefined {
  if (lat.trim() === '' || lon.trim() === '' || !Number.isFinite(Number(lat)) || !Number.isFinite(Number(lon))) return undefined;
  return readLabels()[coordKey(lat, lon)];
}

/**
 * The listed seaport closest to a position, if one lies within
 * `maxKm`. Used to name saved voyage endpoints (the voyage itself stores only
 * coordinates), so a miss is shown as coordinates rather than guessed.
 */
export function nearestPort(index: PortIndex, lat: number, lon: number, maxKm = 15): PlaceResult | null {
  let best: PlaceResult | null = null;
  let bestKm = maxKm;
  for (const { result } of index.ports) {
    if (Math.abs(result.lat - lat) > 1 || Math.abs(result.lon - lon) > 2) continue; // cheap pre-filter
    const km = haversineKm({ lat, lon }, { lat: result.lat, lon: result.lon });
    if (km <= bestKm) {
      bestKm = km;
      best = result;
    }
  }
  return best;
}

/**
 * Name of the port selected for a position: the place picked in the port
 * search (remembered for these exact coordinates), else a named port from the
 * application's example routes at exactly this position. Undefined for points
 * entered by hand or picked on the map, which have no port name.
 */
export function selectedPortName(lat: number | string, lon: number | string): string | undefined {
  const fromSearch = placeLabelFor(String(lat), String(lon));
  if (fromSearch) return fromSearch;
  const key = coordKey(lat, lon);
  const known = PORTS.find((p) => coordKey(p.lat, p.lon) === key);
  return known ? `${known.name}, ${known.country}` : undefined;
}
