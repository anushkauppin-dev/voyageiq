import { useEffect, useRef } from 'react';
import L from 'leaflet';
import type { LonLat } from '../../types/api';
import { oceanLayers } from '../map/basemaps';
import { chokeIcon, pinIcon } from '../map/mapIcons';
import { findChokepoint } from '../../data/chokepoints';
import { MAP_COLORS } from '../../theme';

export type ReportMapStatus = 'loading' | 'ready' | 'failed';

/** How long the basemap may take before the map is left out of the report. */
const TILE_TIMEOUT_MS = 15000;

interface Props {
  coordinates: LonLat[];
  originName: string;
  destinationName: string;
  chokepoints: string[];
  onStatus: (s: ReportMapStatus) => void;
}

/**
 * Static (non-interactive) Leaflet map of one stored voyage for the printed
 * report: the existing ocean basemap, the route exactly as returned by the
 * backend, origin and destination pins and the traversed chokepoints.
 *
 * It reports 'ready' only after every basemap tile has loaded without error,
 * and 'failed' on a tile error or after a timeout, so the report can leave the
 * map out instead of printing a blank or partial image.
 */
export function ReportMap({ coordinates, originName, destinationName, chokepoints, onStatus }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const statusRef = useRef(onStatus);
  useEffect(() => {
    statusRef.current = onStatus;
  }, [onStatus]);

  useEffect(() => {
    const el = ref.current;
    if (!el || coordinates.length < 2) {
      statusRef.current('failed');
      return;
    }
    let done = false;
    const finish = (s: ReportMapStatus) => {
      if (done) return;
      done = true;
      statusRef.current(s);
    };

    const map = L.map(el, {
      zoomControl: false,
      attributionControl: true,
      dragging: false,
      scrollWheelZoom: false,
      doubleClickZoom: false,
      boxZoom: false,
      keyboard: false,
      touchZoom: false,
      zoomAnimation: false,
      fadeAnimation: false,
      markerZoomAnimation: false,
    });
    map.attributionControl.setPrefix(false);

    const latlngs = coordinates.map(([lon, lat]) => L.latLng(lat, lon));
    map.fitBounds(L.latLngBounds(latlngs), { padding: [36, 36], maxZoom: 9 });

    // Wait for every tile layer of the basemap group to finish loading.
    const group = oceanLayers();
    const tiles: L.TileLayer[] = [];
    group.eachLayer((l) => {
      if (l instanceof L.TileLayer) tiles.push(l);
    });
    let pending = tiles.length;
    for (const t of tiles) {
      t.once('load', () => {
        pending -= 1;
        if (pending === 0) finish('ready');
      });
      t.on('tileerror', () => finish('failed'));
    }
    group.addTo(map);
    if (tiles.length === 0) finish('failed');
    const timer = window.setTimeout(() => finish('failed'), TILE_TIMEOUT_MS);

    L.polyline(latlngs, { color: MAP_COLORS.ship, weight: 6, opacity: 0.85, interactive: false }).addTo(map);
    L.polyline(latlngs, { color: MAP_COLORS.route, weight: 3, opacity: 1, interactive: false }).addTo(map);
    for (const name of chokepoints) {
      const c = findChokepoint(name);
      // Dover sits next to the North Sea ports, so its label goes on the left, clear of their pins.
      const side = c?.key === 'english_channel' ? 'left' : 'right';
      if (c) L.marker([c.lat, c.lon], { icon: chokeIcon('traversed', c.shortName, side), interactive: false, keyboard: false }).addTo(map);
    }
    const first = latlngs[0];
    const last = latlngs[latlngs.length - 1];
    L.marker(first, { icon: pinIcon('O', originName), interactive: false, keyboard: false }).addTo(map);
    L.marker(last, { icon: pinIcon('D', destinationName), interactive: false, keyboard: false }).addTo(map);

    return () => {
      window.clearTimeout(timer);
      done = true;
      map.remove();
    };
  }, [coordinates, originName, destinationName, chokepoints]);

  return <div ref={ref} className="viq-report-map h-[96mm] w-full" role="img" aria-label={`Route map: ${originName} to ${destinationName}`} />;
}
