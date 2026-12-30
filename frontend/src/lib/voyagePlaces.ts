import { useEffect, useState } from 'react';
import type { Coordinate } from '../types/api';
import type { VoyageRecord } from '../state/voyageStorage';
import { loadPortIndex, nearestPort, selectedPortName } from '../services/portSearch';
import type { PortIndex } from '../services/portSearch';
import { fmtCoord } from './format';

/**
 * Names for stored voyage endpoints, shared by every voyage list.
 *   1. the port name the user picked in the planner (remembered this session), else
 *   2. the nearest listed seaport within 15 km of the requested point, else
 *   3. nothing: callers show the coordinates.
 */

/** Loads the bundled port index once something needs it (null until loaded or if it fails). */
export function usePortIndex(enabled = true): PortIndex | null {
  const [index, setIndex] = useState<PortIndex | null>(null);
  useEffect(() => {
    if (!enabled) return;
    let alive = true;
    loadPortIndex()
      .then((ix) => alive && setIndex(ix))
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [enabled]);
  return index;
}

export interface PlaceName {
  /** Port name ("Rotterdam"), or null when no name is known. */
  name: string | null;
  /** Country or coordinates line. */
  detail: string;
  /** Where the name came from (for tooltips). */
  source: 'selected' | 'nearest' | null;
}

export function placeName(c: Coordinate, index: PortIndex | null): PlaceName {
  const coords = fmtCoord(c, 2);
  const picked = selectedPortName(c.lat, c.lon);
  if (picked) {
    const [name, ...rest] = picked.split(',');
    return { name: name.trim(), detail: rest.join(',').trim() || coords, source: 'selected' };
  }
  const port = index ? nearestPort(index, c.lat, c.lon) : null;
  if (port) return { name: port.name, detail: `${port.country} · ${coords}`, source: 'nearest' };
  return { name: null, detail: coords, source: null };
}

/** Short "Origin → Destination" label for lists and charts. */
export function voyageLabel(rec: VoyageRecord, index: PortIndex | null): string {
  const a = placeName(rec.request.origin, index);
  const b = placeName(rec.request.destination, index);
  return `${a.name ?? fmtCoord(rec.request.origin, 1)} → ${b.name ?? fmtCoord(rec.request.destination, 1)}`;
}
