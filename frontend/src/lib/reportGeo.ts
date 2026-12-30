import type { LonLat } from '../types/api';
import { KM_PER_NM } from './format';

/**
 * Small navigation helpers for the Captain's Voyage Report. They only describe
 * the route the backend returned (leg lengths and initial courses between its
 * waypoints); nothing here changes or recalculates the route itself.
 */

const R_KM = 6371.0088; // mean Earth radius (spherical approximation)
const rad = (d: number) => (d * Math.PI) / 180;
const deg = (r: number) => (r * 180) / Math.PI;

/** Great-circle distance (spherical Earth) between two [lon, lat] points, in nautical miles. */
export function legNm(a: LonLat, b: LonLat): number {
  const [lon1, lat1] = a;
  const [lon2, lat2] = b;
  const dLat = rad(lat2 - lat1);
  const dLon = rad(lon2 - lon1);
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(rad(lat1)) * Math.cos(rad(lat2)) * Math.sin(dLon / 2) ** 2;
  return (2 * R_KM * Math.asin(Math.min(1, Math.sqrt(h)))) / KM_PER_NM;
}

/** Initial great-circle course from a to b, degrees true (0–360). */
export function initialCourse(a: LonLat, b: LonLat): number {
  const [lon1, lat1] = a;
  const [lon2, lat2] = b;
  const y = Math.sin(rad(lon2 - lon1)) * Math.cos(rad(lat2));
  const x = Math.cos(rad(lat1)) * Math.sin(rad(lat2)) - Math.sin(rad(lat1)) * Math.cos(rad(lat2)) * Math.cos(rad(lon2 - lon1));
  return (deg(Math.atan2(y, x)) + 360) % 360;
}

/** Degrees and decimal minutes, e.g. 51°57.0′N. */
export function fmtDegMin(value: number, axis: 'lat' | 'lon'): string {
  const hemi = axis === 'lat' ? (value >= 0 ? 'N' : 'S') : value >= 0 ? 'E' : 'W';
  const abs = Math.abs(value);
  let d = Math.floor(abs);
  let m = Math.round((abs - d) * 600) / 10;
  if (m >= 60) {
    d += 1;
    m = 0;
  }
  const dd = String(d).padStart(axis === 'lat' ? 2 : 3, '0');
  return `${dd}°${m.toFixed(1).padStart(4, '0')}′${hemi}`;
}

export interface WaypointRow {
  index: number;
  lon: number;
  lat: number;
  /** Course and distance to the next waypoint; null on the last row. */
  courseToNext: number | null;
  legNmToNext: number | null;
  /** Distance sailed from the first waypoint to this one. */
  cumulativeNm: number;
}

export function waypointRows(coords: LonLat[]): WaypointRow[] {
  let cum = 0;
  return coords.map((c, i) => {
    const next = coords[i + 1];
    const row: WaypointRow = {
      index: i + 1,
      lon: c[0],
      lat: c[1],
      courseToNext: next ? initialCourse(c, next) : null,
      legNmToNext: next ? legNm(c, next) : null,
      cumulativeNm: cum,
    };
    if (next) cum += legNm(c, next);
    return row;
  });
}
