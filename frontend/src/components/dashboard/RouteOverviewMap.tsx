import { useCallback, useEffect, useRef } from 'react';
import L from 'leaflet';
import { Maximize2 } from 'lucide-react';
import type { VoyageRecord } from '../../state/voyageStorage';
import { BASE_LAYERS } from '../map/basemaps';
import { escapeHtml, pinIcon } from '../map/mapIcons';
import { alignLon, routeToLatLngs } from '../../lib/geo';
import { isNum } from '../../lib/format';
import { loadSettings } from '../../lib/settings';
import { BRAND, MAP_COLORS } from '../../theme';
import { cx } from '../../lib/cx';

export interface OverviewRoute {
  rec: VoyageRecord;
  originName: string;
  destinationName: string;
}

/** Stored route coordinates as Leaflet points; null when the record has no drawable geometry. */
function latLngsOf(rec: VoyageRecord): [number, number][] | null {
  const coords = (rec.response.coordinates ?? []).filter((p) => Array.isArray(p) && isNum(p[0]) && isNum(p[1]));
  return coords.length >= 2 ? routeToLatLngs(coords) : null;
}

/**
 * Interactive map of stored routes, drawn exactly from the coordinates saved
 * with each voyage (no route is recalculated). Every route is clickable;
 * the selected one is highlighted and gets named origin/destination pins.
 * Scroll-wheel zoom is off so the dashboard scrolls normally; use the zoom
 * buttons or double-click to zoom.
 */
export function RouteOverviewMap({
  routes,
  selectedId,
  onSelect,
  className,
}: {
  routes: OverviewRoute[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  className?: string;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<L.Map | null>(null);
  const layerRef = useRef<L.LayerGroup | null>(null);
  const boundsRef = useRef<L.LatLngBounds | null>(null);
  const onSelectRef = useRef(onSelect);
  // Latest routes, for effects that should run only when the route set or the selection changes.
  const routesRef = useRef(routes);
  useEffect(() => {
    onSelectRef.current = onSelect;
    routesRef.current = routes;
  }, [onSelect, routes]);

  useEffect(() => {
    const el = containerRef.current;
    if (!el || mapRef.current) return;
    const map = L.map(el, { center: [20, 40], zoom: 2, minZoom: 1, maxZoom: 10, scrollWheelZoom: false, worldCopyJump: false });
    map.zoomControl.setPosition('bottomright');
    map.attributionControl.setPrefix(false);
    BASE_LAYERS[loadSettings().defaultBasemap].make().addTo(map);
    layerRef.current = L.layerGroup().addTo(map);
    mapRef.current = map;
    const ro = new ResizeObserver(() => map.invalidateSize());
    ro.observe(el);
    return () => {
      ro.disconnect();
      map.remove();
      mapRef.current = null;
      layerRef.current = null;
    };
  }, []);

  const fitAll = useCallback(() => {
    if (mapRef.current && boundsRef.current?.isValid()) mapRef.current.fitBounds(boundsRef.current, { padding: [36, 36], maxZoom: 6 });
  }, []);

  // Frame every route whenever the set of routes changes.
  const routeKey = routes.map((r) => r.rec.id).join('|');
  useEffect(() => {
    const all = routesRef.current.flatMap((r) => latLngsOf(r.rec) ?? []);
    boundsRef.current = all.length ? L.latLngBounds(all) : null;
    fitAll();
    // routeKey captures the identity of the route set.
  }, [routeKey, fitAll]);

  useEffect(() => {
    const group = layerRef.current;
    if (!group) return;
    group.clearLayers();
    let selectedLayers: L.Layer[] = [];

    for (const r of routes) {
      const ll = latLngsOf(r.rec);
      if (!ll) continue;
      const sel = r.rec.id === selectedId;
      const tip = `<strong>${escapeHtml(r.originName)} → ${escapeHtml(r.destinationName)}</strong><br/><span style="color:${BRAND.mist}">Select to view its summary</span>`;
      const layers: L.Layer[] = [];
      if (sel) layers.push(L.polyline(ll, { color: BRAND.navy, weight: 9, opacity: 0.4, interactive: false, smoothFactor: 0, lineJoin: 'round', lineCap: 'round' }));
      const line = L.polyline(ll, {
        color: MAP_COLORS.route,
        weight: sel ? 5 : 3,
        opacity: sel ? 1 : selectedId ? 0.45 : 0.8,
        smoothFactor: 0,
        lineJoin: 'round',
        lineCap: 'round',
      })
        .bindTooltip(tip, { className: 'viq-tooltip', sticky: true })
        .on('click', () => onSelectRef.current(r.rec.id));
      layers.push(line);

      // Endpoints at the requested positions, aligned with the (possibly unwrapped) route.
      const { origin, destination } = r.rec.request;
      const o: [number, number] = [origin.lat, alignLon(origin.lon, ll[0][1])];
      const d: [number, number] = [destination.lat, alignLon(destination.lon, ll[ll.length - 1][1])];
      if (sel) {
        layers.push(L.marker(o, { icon: pinIcon('O', r.originName), keyboard: false, zIndexOffset: 1000 }));
        layers.push(L.marker(d, { icon: pinIcon('D', r.destinationName), keyboard: false, zIndexOffset: 1000 }));
      } else {
        const dot = (p: [number, number], color: string, name: string) =>
          L.circleMarker(p, { radius: 4.5, color: BRAND.white, weight: 2, fillColor: color, fillOpacity: 1 })
            .bindTooltip(escapeHtml(name), { className: 'viq-tooltip' })
            .on('click', () => onSelectRef.current(r.rec.id));
        layers.push(dot(o, MAP_COLORS.origin, r.originName), dot(d, MAP_COLORS.destination, r.destinationName));
      }
      if (sel) selectedLayers = layers;
      else layers.forEach((l) => l.addTo(group));
    }
    // The selected route is drawn last so it sits on top.
    selectedLayers.forEach((l) => l.addTo(group));
  }, [routes, selectedId]);

  // Bring the selected route into view.
  useEffect(() => {
    const map = mapRef.current;
    const r = routesRef.current.find((x) => x.rec.id === selectedId);
    const ll = r ? latLngsOf(r.rec) : null;
    if (map && ll) map.fitBounds(L.latLngBounds(ll), { padding: [48, 48], maxZoom: 7 });
    // Only when the selection changes.
  }, [selectedId]);

  return (
    <div className={cx('relative isolate overflow-hidden', className)}>
      <div ref={containerRef} className="h-full w-full" aria-label="Map of stored routes" role="region" />
      <button
        type="button"
        onClick={fitAll}
        className="absolute right-3 top-3 z-[500] inline-flex items-center gap-1.5 rounded-md border border-line bg-white/95 px-2.5 py-1.5 text-[11px] font-medium text-slateblue shadow-sm hover:text-navy"
      >
        <Maximize2 className="h-3.5 w-3.5" aria-hidden /> Show all routes
      </button>
    </div>
  );
}
