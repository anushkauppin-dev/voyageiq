import { useCallback, useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import { Crosshair, Globe2, Layers, Maximize2, Minus, Plus } from 'lucide-react';
import type { Coordinate, LonLat } from '../../types/api';
import { alignLon, routeToLatLngs } from '../../lib/geo';
import { fmtCoord, fmtNumber } from '../../lib/format';
import { CHOKEPOINT_REFS, findChokepoint } from '../../data/chokepoints';
import { cx } from '../../lib/cx';
import { BRAND, MAP_COLORS } from '../../theme';
import { BASE_LAYERS } from './basemaps';
import type { BaseLayerId } from './basemaps';
import { chokeIcon, escapeHtml, pinIcon, SHIP_ICON } from './mapIcons';
import { loadSettings } from '../../lib/settings';

export type PickTarget = 'origin' | 'destination';

export interface VoyageMapProps {
  /** Requested origin / destination (as entered by the user). */
  origin?: Coordinate | null;
  destination?: Coordinate | null;
  /** Names of the selected ports ("Rotterdam, Netherlands"), shown beside the pins. */
  originName?: string;
  destinationName?: string;
  /** Backend route coordinates, (lon, lat) ordered. Drawn exactly as returned. */
  route?: LonLat[] | null;
  routeLabel?: string;
  /** Optional second line (e.g. coarse global route on the diagnostics page). */
  secondaryRoute?: LonLat[] | null;
  secondaryLabel?: string;
  /** Colour of the main route line (default: the route orange). */
  routeColor?: string;
  /** Other route options, drawn thinner under the main route; clicking one calls onSelectOtherRoute. */
  otherRoutes?: { key: string; coords: LonLat[]; color: string; label: string }[];
  onSelectOtherRoute?: (key: string) => void;
  /** Chokepoint names reported by the backend as traversed. */
  traversedChokepoints?: string[];
  /** Show reference markers for every chokepoint known to the routing engine. */
  showReferenceChokepoints?: boolean;
  unsupportedChokepointKeys?: string[];
  /** Show the route's waypoints as small dots. */
  showWaypoints?: boolean;
  pickTarget?: PickTarget | null;
  onPick?: (target: PickTarget, c: Coordinate) => void;
  className?: string;
  /** Compact controls for small embedded maps. */
  compact?: boolean;
}

const WORLD_VIEW: { center: [number, number]; zoom: number } = { center: [25, 20], zoom: 2 };

export function VoyageMap({
  origin,
  destination,
  originName,
  destinationName,
  route,
  routeLabel = 'Backend route',
  secondaryRoute,
  routeColor = MAP_COLORS.route,
  otherRoutes,
  onSelectOtherRoute,
  secondaryLabel = 'Secondary route',
  traversedChokepoints = [],
  showReferenceChokepoints = false,
  unsupportedChokepointKeys = [],
  showWaypoints = false,
  pickTarget = null,
  onPick,
  className,
  compact = false,
}: VoyageMapProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<L.Map | null>(null);
  const baseRef = useRef<L.Layer | null>(null);
  const routeLayerRef = useRef<L.LayerGroup | null>(null);
  const markerLayerRef = useRef<L.LayerGroup | null>(null);
  const chokeLayerRef = useRef<L.LayerGroup | null>(null);
  const routeBoundsRef = useRef<L.LatLngBounds | null>(null);
  const [baseId, setBaseId] = useState<BaseLayerId>(() => loadSettings().defaultBasemap);
  const [layerMenuOpen, setLayerMenuOpen] = useState(false);

  // ---- Map lifecycle -------------------------------------------------
  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    const map = L.map(containerRef.current, {
      center: WORLD_VIEW.center,
      zoom: WORLD_VIEW.zoom,
      minZoom: 2,
      maxZoom: 14,
      zoomControl: false,
      worldCopyJump: false,
      attributionControl: true,
    });
    map.attributionControl.setPrefix(false);
    routeLayerRef.current = L.layerGroup().addTo(map);
    chokeLayerRef.current = L.layerGroup().addTo(map);
    markerLayerRef.current = L.layerGroup().addTo(map);
    mapRef.current = map;

    // Keep Leaflet in sync with flex/grid layout changes.
    const ro = new ResizeObserver(() => {
      map.invalidateSize();
      // Re-frame the route when the container is resized (layout settling, rotation).
      if (routeBoundsRef.current?.isValid()) map.fitBounds(routeBoundsRef.current, { padding: [48, 48], maxZoom: 9, animate: false });
    });
    ro.observe(containerRef.current);

    return () => {
      ro.disconnect();
      map.remove();
      mapRef.current = null;
      baseRef.current = null;
    };
  }, []);

  // ---- Base layer ----------------------------------------------------
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (baseRef.current) map.removeLayer(baseRef.current);
    const layer = BASE_LAYERS[baseId].make();
    layer.addTo(map);
    baseRef.current = layer;
  }, [baseId]);

  // ---- Fit helpers ---------------------------------------------------
  const fitRoute = useCallback(() => {
    const map = mapRef.current;
    if (!map) return;
    if (routeBoundsRef.current?.isValid()) {
      map.fitBounds(routeBoundsRef.current, { padding: [48, 48], maxZoom: 9 });
      return;
    }
    const pts = [origin, destination].filter(Boolean) as Coordinate[];
    if (pts.length === 2) map.fitBounds(L.latLngBounds(pts.map((p) => [p.lat, p.lon])), { padding: [60, 60], maxZoom: 8 });
    else if (pts.length === 1) map.setView([pts[0].lat, pts[0].lon], 6);
  }, [origin, destination]);

  const resetView = useCallback(() => mapRef.current?.setView(WORLD_VIEW.center, WORLD_VIEW.zoom), []);

  // Other routes arrive as a new array on every render; redraw only when they really change.
  const otherRoutesRef = useRef(otherRoutes);
  const onSelectOtherRef = useRef(onSelectOtherRoute);
  // Runs before the route effect below (effects run in order).
  useEffect(() => {
    otherRoutesRef.current = otherRoutes;
    onSelectOtherRef.current = onSelectOtherRoute;
  });
  const otherRoutesKey = (otherRoutes ?? []).map((o) => `${o.key}:${o.color}:${o.coords.length}:${o.label}`).join('|');

  // ---- Route lines ---------------------------------------------------
  useEffect(() => {
    const others = otherRoutesRef.current ?? [];
    const group = routeLayerRef.current;
    const map = mapRef.current;
    if (!group || !map) return;
    group.clearLayers();
    routeBoundsRef.current = null;

    if (secondaryRoute && secondaryRoute.length >= 2) {
      L.polyline(routeToLatLngs(secondaryRoute), { color: BRAND.slateblue, weight: 2.5, opacity: 0.85, dashArray: '6 7', smoothFactor: 0, noClip: true })
        .bindTooltip(escapeHtml(secondaryLabel), { className: 'viq-tooltip', sticky: true })
        .addTo(group);
    }

    for (const o of others) {
      if (o.coords.length < 2) continue;
      const ll = routeToLatLngs(o.coords);
      L.polyline(ll, { color: BRAND.white, weight: 7, opacity: 0.8, interactive: false, smoothFactor: 0, noClip: true, lineJoin: 'round', lineCap: 'round' }).addTo(group);
      const line = L.polyline(ll, { color: o.color, weight: 4, opacity: 0.9, dashArray: '10 7', smoothFactor: 0, noClip: true, lineJoin: 'round', lineCap: 'round' })
        .bindTooltip(`${escapeHtml(o.label)}<br/><span style="color:${BRAND.mist}">Click to show this route</span>`, { className: 'viq-tooltip', sticky: true })
        .addTo(group);
      line.on('click', () => onSelectOtherRef.current?.(o.key));
    }

    if (route && route.length >= 2) {
      const latlngs = routeToLatLngs(route);
      // A soft navy casing keeps the sunset-orange line crisp over both sea and land.
      L.polyline(latlngs, { color: BRAND.navy, weight: 10, opacity: 0.45, interactive: false, smoothFactor: 0, noClip: true, lineJoin: 'round', lineCap: 'round' }).addTo(group);
      L.polyline(latlngs, { color: routeColor, weight: 5.5, opacity: 1, smoothFactor: 0, noClip: true, lineJoin: 'round', lineCap: 'round' })
        .bindTooltip(escapeHtml(routeLabel), { className: 'viq-tooltip', sticky: true })
        .addTo(group);

      // Route start / end as returned by the backend (snapped to navigable water).
      // The vessel marker sits at the start; the end gets a small ring.
      const coordText = (ll: [number, number]) =>
        `<span style="color:${BRAND.mist}">${fmtCoord({ lat: ll[0], lon: ((ll[1] + 540) % 360) - 180 }, 4)}</span>`;
      const start = latlngs[0];
      const end = latlngs[latlngs.length - 1];
      L.marker(start, { icon: SHIP_ICON, keyboard: false, zIndexOffset: 500 })
        .bindTooltip(`<strong>Vessel at departure</strong><br/>Route start (backend, snapped to water)<br/>${coordText(start)}`, { className: 'viq-tooltip' })
        .addTo(group);
      L.circleMarker(end, { radius: 4, color: routeColor, weight: 2, fillColor: BRAND.white, fillOpacity: 1 })
        .bindTooltip(`Route end (backend, snapped to water)<br/>${coordText(end)}`, { className: 'viq-tooltip' })
        .addTo(group);

      if (showWaypoints) {
        latlngs.slice(1, -1).forEach((ll, i) => {
          L.circleMarker(ll, { radius: 2.5, color: routeColor, weight: 1, fillColor: BRAND.white, fillOpacity: 1 })
            .bindTooltip(`Waypoint ${i + 2}`, { className: 'viq-tooltip' })
            .addTo(group);
        });
      }

      const all = [...latlngs];
      if (secondaryRoute && secondaryRoute.length >= 2) all.push(...routeToLatLngs(secondaryRoute));
      for (const o of others) if (o.coords.length >= 2) all.push(...routeToLatLngs(o.coords));
      routeBoundsRef.current = L.latLngBounds(all);
      map.fitBounds(routeBoundsRef.current, { padding: [48, 48], maxZoom: 9, animate: true });
    }
  }, [route, secondaryRoute, routeLabel, secondaryLabel, showWaypoints, routeColor, otherRoutesKey]);

  // ---- Origin / destination pins --------------------------------------
  useEffect(() => {
    const group = markerLayerRef.current;
    if (!group) return;
    group.clearLayers();
    const latlngs = route && route.length >= 2 ? routeToLatLngs(route) : null;

    const place = (c: Coordinate, kind: 'O' | 'D', name: string | undefined) => {
      // Align with the (possibly unwrapped) route so pins sit next to the line.
      const ref = latlngs ? (kind === 'O' ? latlngs[0][1] : latlngs[latlngs.length - 1][1]) : c.lon;
      const lon = alignLon(c.lon, ref);
      const role = kind === 'O' ? 'Origin' : 'Destination';
      // Port name only ("Rotterdam" from "Rotterdam, Netherlands"); full name in the tooltip.
      const label = name ? name.split(',')[0].trim() : fmtCoord(c, 2);
      L.marker([c.lat, lon], { icon: pinIcon(kind, label), keyboard: false, zIndexOffset: 1000 })
        .bindTooltip(
          `<strong>${role}${name ? ` · ${escapeHtml(name)}` : ''}</strong><br/><span style="color:${BRAND.mist}">${fmtCoord(c, 4)}</span>`,
          { className: 'viq-tooltip' },
        )
        .addTo(group);
    };
    if (origin) place(origin, 'O', originName);
    if (destination) place(destination, 'D', destinationName);

    // Without a route, frame the requested endpoints.
    if (!latlngs && mapRef.current && origin && destination) {
      mapRef.current.fitBounds(
        L.latLngBounds([
          [origin.lat, origin.lon],
          [destination.lat, destination.lon],
        ]),
        { padding: [80, 80], maxZoom: 7 },
      );
    }
  }, [origin, destination, originName, destinationName, route]);

  // ---- Chokepoints ---------------------------------------------------
  useEffect(() => {
    const group = chokeLayerRef.current;
    if (!group) return;
    group.clearLayers();
    const traversed = new Set(traversedChokepoints.map((n) => findChokepoint(n)?.key).filter(Boolean) as string[]);
    const unsupported = new Set(unsupportedChokepointKeys);

    for (const cp of CHOKEPOINT_REFS) {
      const isTraversed = traversed.has(cp.key);
      if (!isTraversed && !showReferenceChokepoints) continue;
      const state = isTraversed ? 'traversed' : unsupported.has(cp.key) ? 'unsupported' : 'reference';
      const caption = isTraversed
        ? 'Traversed by this route'
        : state === 'unsupported'
          ? 'Not navigable in the routing dataset'
          : 'Supported chokepoint';
      // Chokepoints on the route are named on the map; reference ones on hover only.
      L.marker([cp.lat, cp.lon], { icon: chokeIcon(state, isTraversed ? cp.shortName : undefined), keyboard: false })
        .bindTooltip(`<strong>${escapeHtml(cp.name)}</strong><br/><span style="color:${BRAND.mist}">${caption}</span>`, {
          className: 'viq-tooltip',
        })
        .addTo(group);
    }
    // Any traversed name the frontend has no reference position for is still listed in the UI panels.
  }, [traversedChokepoints, showReferenceChokepoints, unsupportedChokepointKeys]);

  // ---- Click-to-pick -------------------------------------------------
  useEffect(() => {
    const map = mapRef.current;
    const el = containerRef.current;
    if (!map || !el) return;
    el.style.cursor = pickTarget ? 'crosshair' : '';
    if (!pickTarget || !onPick) return;
    const handler = (e: L.LeafletMouseEvent) => {
      const wrapped = e.latlng.wrap();
      onPick(pickTarget, { lat: Number(wrapped.lat.toFixed(4)), lon: Number(wrapped.lng.toFixed(4)) });
    };
    map.on('click', handler);
    return () => {
      map.off('click', handler);
      el.style.cursor = '';
    };
  }, [pickTarget, onPick]);

  const btn =
    'grid h-9 w-9 place-items-center rounded-lg border border-line-strong bg-white text-slateblue transition-colors hover:border-sunset/80 hover:text-sunset-ink';

  return (
    <div className={cx('relative isolate overflow-hidden', className)}>
      <div ref={containerRef} className="absolute inset-0" role="application" aria-label="Interactive maritime route map" />

      {pickTarget && (
        <div className="pointer-events-none absolute left-1/2 top-3 z-[500] -translate-x-1/2 rounded-full border border-sunset/70 bg-white px-3 py-1.5 text-xs text-sunset-ink shadow-lg">
          <Crosshair className="mr-1.5 inline h-3.5 w-3.5" aria-hidden />
          Click the map to set the {pickTarget}
        </div>
      )}

      {/* Controls */}
      <div className="absolute right-3 top-3 z-[500] flex flex-col gap-1.5">
        <button type="button" className={btn} onClick={() => mapRef.current?.zoomIn()} aria-label="Zoom in" title="Zoom in">
          <Plus className="h-4 w-4" />
        </button>
        <button type="button" className={btn} onClick={() => mapRef.current?.zoomOut()} aria-label="Zoom out" title="Zoom out">
          <Minus className="h-4 w-4" />
        </button>
        <button type="button" className={btn} onClick={fitRoute} aria-label="Fit route" title="Fit route">
          <Maximize2 className="h-4 w-4" />
        </button>
        <button type="button" className={btn} onClick={resetView} aria-label="Reset to world view" title="Reset view">
          <Globe2 className="h-4 w-4" />
        </button>
        <div className="relative">
          <button
            type="button"
            className={btn}
            onClick={() => setLayerMenuOpen((o) => !o)}
            aria-label="Change base map"
            aria-expanded={layerMenuOpen}
            title="Base map"
          >
            <Layers className="h-4 w-4" />
          </button>
          {layerMenuOpen && (
            <div className="absolute right-11 top-0 w-44 rounded-lg border border-line-strong bg-white p-1 shadow-xl">
              {(Object.keys(BASE_LAYERS) as BaseLayerId[]).map((id) => (
                <button
                  key={id}
                  type="button"
                  onClick={() => {
                    setBaseId(id);
                    setLayerMenuOpen(false);
                  }}
                  className={cx(
                    'block w-full rounded-md px-2.5 py-1.5 text-left text-xs',
                    id === baseId ? 'bg-sunset/20 text-sunset-ink' : 'text-slateblue hover:bg-navy/5',
                  )}
                >
                  {BASE_LAYERS[id].label}
                </button>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Legend: the colour system, always shown in full so it reads the same on every map. */}
      {!compact && (
        <div className="pointer-events-none absolute bottom-6 left-3 z-[500] hidden rounded-md border border-line bg-white/95 px-3 py-2.5 text-[11px] text-slateblue shadow-md backdrop-blur-sm sm:block">
          <p className="mb-1.5 text-[9px] font-semibold uppercase tracking-[0.18em] text-mist">Legend</p>
          <ul className="flex flex-col gap-1.5">
            <li className="flex items-center gap-2">
              <span className="h-2.5 w-2.5 rounded-full bg-origin ring-2 ring-white" aria-hidden /> Origin
            </li>
            <li className="flex items-center gap-2">
              <span className="h-2.5 w-2.5 rounded-full bg-destination ring-2 ring-white" aria-hidden /> Destination
            </li>
            <li className="flex items-center gap-2">
              <span className="ml-px h-2 w-2 rotate-45 rounded-[2px] bg-choke" aria-hidden /> Chokepoints
            </li>
            <li className="flex items-center gap-2">
              <span className="h-1 w-4 rounded" style={{ background: routeColor }} aria-hidden /> {otherRoutes?.length ? 'Selected route' : 'Calculated route'}
              {route && route.length >= 2 && <span className="text-mist">· {fmtNumber(route.length, 0)} pts</span>}
            </li>
            {route && route.length >= 2 && (
              <li className="flex items-center gap-2">
                <span className="grid h-3 w-3 place-items-center rounded-full bg-ship" aria-hidden /> Vessel at departure
              </li>
            )}
            {(otherRoutes ?? []).map((o) => (
              <li key={o.key} className="flex items-center gap-2">
                <span className="w-4 border-t-[3px] border-dashed" style={{ borderColor: o.color }} aria-hidden /> {o.label}
              </li>
            ))}
            {secondaryRoute && secondaryRoute.length >= 2 && (
              <li className="flex items-center gap-2">
                <span className="w-4 border-t-2 border-dashed border-slateblue/70" aria-hidden /> {secondaryLabel}
              </li>
            )}
          </ul>
        </div>
      )}
    </div>
  );
}
