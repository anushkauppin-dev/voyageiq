import type { Coordinate, LonLat } from '../types/api';

/**
 * Converts backend (lon, lat) pairs to Leaflet [lat, lng] pairs and unwraps
 * longitudes so a route crossing the antimeridian stays continuous
 * (e.g. 179 → -179 becomes 179 → 181) instead of jumping across the map.
 */
export function routeToLatLngs(coords: LonLat[]): [number, number][] {
  const out: [number, number][] = [];
  let offset = 0;
  let prevLon: number | null = null;
  for (const [lon, lat] of coords) {
    if (prevLon !== null) {
      const delta = lon - prevLon;
      if (delta > 180) offset -= 360;
      else if (delta < -180) offset += 360;
    }
    prevLon = lon;
    out.push([lat, lon + offset]);
  }
  return out;
}

/** Shifts a point's longitude by ±360 so it sits next to a reference longitude. */
export function alignLon(lon: number, referenceLon: number): number {
  let l = lon;
  while (l - referenceLon > 180) l -= 360;
  while (l - referenceLon < -180) l += 360;
  return l;
}

export function toLatLng(c: Coordinate): [number, number] {
  return [c.lat, c.lon];
}

/** Haversine distance in km (display only: how far an endpoint was snapped). */
export function haversineKm(a: Coordinate, b: Coordinate): number {
  const R = 6371.0088;
  const toRad = (d: number) => (d * Math.PI) / 180;
  const dLat = toRad(b.lat - a.lat);
  const dLon = toRad(b.lon - a.lon);
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(toRad(a.lat)) * Math.cos(toRad(b.lat)) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.asin(Math.min(1, Math.sqrt(h)));
}
