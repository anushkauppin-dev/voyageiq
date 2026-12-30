import 'maplibre-gl/dist/maplibre-gl.css';
import { useCallback, useEffect, useRef, useState } from 'react';
import { LngLatBounds, Map as MlMap, Marker, Popup, setWorkerUrl } from 'maplibre-gl';
// MapLibre v6 runs tile decoding in a module worker; let Vite bundle it and hand MapLibre its URL.
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url';
import type { GeoJSONSource, MapLayerMouseEvent } from 'maplibre-gl';
import { Compass, Globe2, Info, Layers, Maximize2, Minus, Mountain, Pause, Play, Plus, RotateCcw, RotateCw } from 'lucide-react';
import type { Coordinate, LonLat } from '../../types/api';
import { alignLon, routeToLatLngs } from '../../lib/geo';
import { fmtCoord, fmtNumber } from '../../lib/format';
import { cx } from '../../lib/cx';
import { CHOKEPOINT_REFS, findChokepoint } from '../../data/chokepoints';
import { BRAND, MAP_COLORS } from '../../theme';
import { chokeIcon, escapeHtml, pinIcon, SHIP_ICON } from '../map/mapIcons';
import { prefersReducedMotion } from './mapView';
import { OrbitCamera } from './OrbitCamera';
import { BASES_3D, buildMaritimeStyle, DEM_SOURCE, DEM_TERRAIN_SOURCE, DEPTH_STOPS, exaggerationFor } from './style3d';
import type { Base3DId } from './style3d';

setWorkerUrl(workerUrl);

export interface Maritime3DMapProps {
  origin?: Coordinate | null;
  destination?: Coordinate | null;
  originName?: string;
  destinationName?: string;
  /** Backend route coordinates, (lon, lat) ordered, drawn exactly as returned. */
  route?: LonLat[] | null;
  routeLabel?: string;
  routeColor?: string;
  otherRoutes?: { key: string; coords: LonLat[]; color: string; label: string }[];
  onSelectOtherRoute?: (key: string) => void;
  traversedChokepoints?: string[];
  showWaypoints?: boolean;
  compact?: boolean;
  className?: string;
  /** Called when 3D cannot work here (WebGL lost / failed); the wrapper then shows the 2D map. */
  onFatal?: (reason: string) => void;
}

const WORLD = { center: [55, 18] as [number, number], zoom: 1.4 };
const ROUTE_PITCH = 52;
const ROUTE_BEARING = -14;
const ORBIT_DEG_PER_SEC = 5;
/** Failed elevation tiles before the terrain is switched off and the viewer told. */
const DEM_FAIL_LIMIT = 6;

type TerrainState = 'loading' | 'on' | 'off' | 'unavailable';

const EMPTY_FC: GeoJSON.FeatureCollection = { type: 'FeatureCollection', features: [] };

/** Backend (lon, lat) → continuous [lon, lat] (longitudes unwrapped across 180°). */
const unwrapped = (coords: LonLat[]): [number, number][] => routeToLatLngs(coords).map(([lat, lon]) => [lon, lat]);

const iconHtml = (icon: { options: { html?: unknown } }) => (typeof icon.options.html === 'string' ? icon.options.html : '');

function htmlMarker(html: string, title: string) {
  const el = document.createElement('div');
  el.innerHTML = html;
  el.title = title;
  el.setAttribute('aria-label', title);
  return el;
}

export default function Maritime3DMap({
  origin,
  destination,
  originName,
  destinationName,
  route,
  routeLabel = 'Backend route',
  routeColor = MAP_COLORS.route,
  otherRoutes,
  onSelectOtherRoute,
  traversedChokepoints = [],
  showWaypoints = false,
  compact = false,
  className,
  onFatal,
}: Maritime3DMapProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MlMap | null>(null);
  const orbitRef = useRef<OrbitCamera | null>(null);
  const markersRef = useRef<Marker[]>([]);
  const exaggerationRef = useRef(exaggerationFor(WORLD.zoom));
  const terrainWantedRef = useRef(true);
  const [ready, setReady] = useState(false);
  const [base, setBase] = useState<Base3DId>('relief');
  const [terrain, setTerrain] = useState<TerrainState>('loading');
  const [exaggeration, setExaggeration] = useState(() => exaggerationFor(WORLD.zoom));
  const [orbiting, setOrbiting] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  // The note starts open only on tall maps (planner); on shorter cards it would cover the legend.
  const [noteOpen, setNoteOpen] = useState(false);
  const compactAtMount = useRef(compact);
  const [notices, setNotices] = useState<string[]>([]);
  const [tallMap, setTallMap] = useState(true);
  const [depth, setDepth] = useState<{ m: number; at: Coordinate } | null>(null);
  const onFatalRef = useRef(onFatal);
  const onSelectRef = useRef(onSelectOtherRoute);
  useEffect(() => {
    onFatalRef.current = onFatal;
    onSelectRef.current = onSelectOtherRoute;
  });

  const addNotice = useCallback((n: string) => setNotices((ns) => (ns.includes(n) ? ns : [...ns, n])), []);

  // ---- Map lifecycle ---------------------------------------------------
  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;
    const tall = container.clientHeight >= 600;
    setTallMap(tall);
    if (!compactAtMount.current && tall) setNoteOpen(true);
    // A new map has no route layers yet (matters when React re-runs this effect).
    setReady(false);
    let map: MlMap;
    try {
      map = new MlMap({
        container,
        style: buildMaritimeStyle(),
        center: WORLD.center,
        zoom: WORLD.zoom,
        minZoom: 0.8,
        maxZoom: 14,
        maxPitch: 78,
        attributionControl: { compact: true },
        // Keep tile requests bounded on long routes / big screens.
        maxTileCacheZoomLevels: 3,
        fadeDuration: 150,
      });
    } catch (e) {
      onFatalRef.current?.(`3D map could not start: ${e instanceof Error ? e.message : 'WebGL unavailable'}`);
      return;
    }
    mapRef.current = map;
    // Development aid only: lets the browser console inspect the 3D map.
    if (import.meta.env.DEV) (window as unknown as { __viqMap3d?: MlMap }).__viqMap3d = map;

    const demFail = { count: 0, loaded: 0 };
    const baseFail: Record<string, number> = {};

    map.on('error', (e) => {
      const sourceId = (e as unknown as { sourceId?: string }).sourceId;
      if (sourceId === DEM_SOURCE || sourceId === DEM_TERRAIN_SOURCE) {
        demFail.count += 1;
        if (demFail.count === DEM_FAIL_LIMIT && demFail.loaded === 0) {
          // No elevation at all: flat map, picture layer instead of DEM colours.
          terrainWantedRef.current = false;
          if (map.getTerrain()) map.setTerrain(null);
          setTerrain('unavailable');
          setBase((b) => (b === 'relief' ? 'ocean' : b));
          addNotice('Elevation tiles could not be loaded, so the map is flat and depth colours are off. Routes are unaffected.');
        } else if (demFail.count === DEM_FAIL_LIMIT) {
          addNotice('Some elevation tiles failed to load; those areas are drawn flat.');
        }
      } else if (sourceId) {
        baseFail[sourceId] = (baseFail[sourceId] ?? 0) + 1;
        if (baseFail[sourceId] === 4) addNotice(`Some ${sourceId === 'esri-labels' ? 'label' : 'map picture'} tiles failed to load (${sourceId}).`);
      }
    });
    map.on('sourcedata', (e) => {
      if (e.sourceId === DEM_TERRAIN_SOURCE && e.tile) demFail.loaded += 1;
    });

    map.on('load', () => {
      // Route layers: other options (dashed, clickable) under the selected route.
      map.addSource('routes-other', { type: 'geojson', data: EMPTY_FC, tolerance: 0.2 });
      map.addSource('route-main', { type: 'geojson', data: EMPTY_FC, tolerance: 0.2 });
      map.addSource('route-waypoints', { type: 'geojson', data: EMPTY_FC });
      const round = { 'line-join': 'round', 'line-cap': 'round' } as const;
      map.addLayer({ id: 'other-casing', type: 'line', source: 'routes-other', layout: round, paint: { 'line-color': BRAND.white, 'line-width': 6, 'line-opacity': 0.75 } });
      map.addLayer({
        id: 'other-line',
        type: 'line',
        source: 'routes-other',
        layout: { 'line-join': 'round' },
        paint: { 'line-color': ['get', 'color'], 'line-width': 3.5, 'line-dasharray': [2.2, 1.6], 'line-opacity': 0.95 },
      });
      // Wide invisible line so the dashed routes are easy to click or tap.
      map.addLayer({ id: 'other-hit', type: 'line', source: 'routes-other', paint: { 'line-color': '#000000', 'line-width': 18, 'line-opacity': 0 } });
      map.addLayer({ id: 'main-casing', type: 'line', source: 'route-main', layout: round, paint: { 'line-color': BRAND.navy, 'line-width': 10, 'line-opacity': 0.5 } });
      map.addLayer({ id: 'main-line', type: 'line', source: 'route-main', layout: round, paint: { 'line-color': MAP_COLORS.route, 'line-width': 5 } });
      map.addLayer({
        id: 'main-waypoints',
        type: 'circle',
        source: 'route-waypoints',
        minzoom: 3.5,
        paint: { 'circle-radius': 2.6, 'circle-color': BRAND.white, 'circle-stroke-width': 1.2, 'circle-stroke-color': ['get', 'color'] },
      });

      const tip = new Popup({ closeButton: false, closeOnClick: false, className: 'viq-gl-tip', offset: 10 });
      map.on('mousemove', 'other-hit', (e: MapLayerMouseEvent) => {
        map.getCanvas().style.cursor = 'pointer';
        const label = e.features?.[0]?.properties?.label;
        if (label) tip.setLngLat(e.lngLat).setHTML(`${escapeHtml(String(label))}<br/><span style="color:${BRAND.mist}">Click to show this route</span>`).addTo(map);
      });
      map.on('mouseleave', 'other-hit', () => {
        map.getCanvas().style.cursor = '';
        tip.remove();
      });
      map.on('click', 'other-hit', (e: MapLayerMouseEvent) => {
        const key = e.features?.[0]?.properties?.key;
        tip.remove();
        if (key != null) onSelectRef.current?.(String(key));
      });

      // Tiles can already have failed before load: then the map stays flat.
      if (terrainWantedRef.current) {
        map.setTerrain({ source: DEM_TERRAIN_SOURCE, exaggeration: exaggerationRef.current });
        setTerrain('on');
      }
      setReady(true);
    });

    // Zoom-dependent vertical exaggeration (see exaggerationFor).
    map.on('zoomend', () => {
      const ex = exaggerationFor(map.getZoom());
      if (ex === exaggerationRef.current) return;
      exaggerationRef.current = ex;
      setExaggeration(ex);
      if (terrainWantedRef.current && map.getTerrain()) map.setTerrain({ source: DEM_TERRAIN_SOURCE, exaggeration: ex });
    });

    // Depth / height readout under the pointer, from the loaded elevation tile.
    let raf = 0;
    map.on('mousemove', (e) => {
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => {
        if (!map.getTerrain()) return setDepth(null);
        const el = map.queryTerrainElevation(e.lngLat);
        if (el == null || !Number.isFinite(el)) return setDepth(null);
        setDepth({ m: el / exaggerationRef.current, at: { lat: e.lngLat.lat, lon: e.lngLat.wrap().lng } });
      });
    });
    map.on('mouseout', () => setDepth(null));

    // HTML markers are not hidden by the globe itself: a marker on the far side would be
    // drawn on top of the near side. A point is visible when its screen position maps back
    // to (about) the same place; a far-side point maps back to a different spot.
    let markerRaf = 0;
    const updateMarkerVisibility = () => {
      cancelAnimationFrame(markerRaf);
      markerRaf = requestAnimationFrame(() => {
        for (const mk of markersRef.current) {
          const ll = mk.getLngLat();
          const back = map.unproject(map.project(ll));
          const dLon = Math.abs(((back.lng - ll.lng + 540) % 360) - 180);
          const visible = Math.abs(back.lat - ll.lat) < 2 && dLon < 2;
          mk.getElement().style.visibility = visible ? '' : 'hidden';
        }
      });
    };
    map.on('move', updateMarkerVisibility);
    map.on('idle', updateMarkerVisibility);

    const canvas = map.getCanvas();
    const lost = () => onFatalRef.current?.('The browser lost the 3D (WebGL) context.');
    canvas.addEventListener('webglcontextlost', lost);

    orbitRef.current = new OrbitCamera(map, ORBIT_DEG_PER_SEC, prefersReducedMotion(), () => setOrbiting(false));

    const ro = new ResizeObserver(() => map.resize());
    ro.observe(container);

    return () => {
      ro.disconnect();
      cancelAnimationFrame(raf);
      cancelAnimationFrame(markerRaf);
      canvas.removeEventListener('webglcontextlost', lost);
      orbitRef.current?.dispose();
      orbitRef.current = null;
      markersRef.current.forEach((m) => m.remove());
      markersRef.current = [];
      map.remove();
      mapRef.current = null;
    };
  }, [addNotice]);

  // ---- Picture layer ---------------------------------------------------
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    for (const [id, b] of Object.entries(BASES_3D)) {
      for (const layer of b.layers) map.setLayoutProperty(layer, 'visibility', id === base ? 'visible' : 'none');
    }
    // DEM colours/hillshade are useless when the DEM is unavailable.
    if (terrain === 'unavailable') for (const layer of BASES_3D.relief.layers) map.setLayoutProperty(layer, 'visibility', 'none');
  }, [base, ready, terrain]);

  // ---- Camera helpers ----------------------------------------------------
  const routeBounds = useCallback((): LngLatBounds | null => {
    if (route && route.length >= 2) {
      const pts = unwrapped(route);
      return pts.reduce((b, p) => b.extend(p), new LngLatBounds(pts[0], pts[0]));
    }
    const pts = [origin, destination].filter(Boolean) as Coordinate[];
    if (pts.length === 2) return new LngLatBounds([pts[0].lon, pts[0].lat], [alignLon(pts[1].lon, pts[0].lon), pts[1].lat]);
    return null;
  }, [route, origin, destination]);

  const flyToRoute = useCallback(
    (animate = true) => {
      const map = mapRef.current;
      const b = routeBounds();
      if (!map || !b) return;
      const { clientWidth: w, clientHeight: h } = map.getContainer();
      const pad = Math.max(24, Math.min(90, Math.min(w, h) * 0.14));
      // Fit as if the camera were flat, then zoom out a little before tilting: a tilted
      // camera magnifies the near edge, so a plain tilted fit would crop the route ends
      // (MalleHaadi's camera.ts handles the same problem).
      const cam = map.cameraForBounds(b, {
        padding: { top: pad + (compact ? 0 : 30), bottom: pad, left: pad, right: pad + 44 },
        bearing: ROUTE_BEARING,
        pitch: 0,
      });
      if (!cam || cam.zoom == null) return;
      const opts = {
        center: cam.center,
        zoom: Math.min(8, cam.zoom - 0.3),
        // Ocean-crossing routes are seen from far away: a gentle tilt keeps the whole route on the globe.
        pitch: cam.zoom < 3 ? 28 : ROUTE_PITCH,
        bearing: ROUTE_BEARING,
      };
      if (!animate || prefersReducedMotion()) map.jumpTo(opts);
      else map.flyTo({ ...opts, duration: 2400, curve: 1.3, essential: false });
    },
    [routeBounds, compact],
  );

  const resetWorld = () => {
    orbitRef.current?.pause();
    setOrbiting(false);
    mapRef.current?.easeTo({ center: WORLD.center, zoom: WORLD.zoom, pitch: 0, bearing: 0, duration: prefersReducedMotion() ? 0 : 1600 });
  };

  // ---- Route data (and smooth transition to the selected route) ----------
  const otherKey = (otherRoutes ?? []).map((o) => `${o.key}:${o.color}:${o.coords.length}:${o.label}`).join('|');
  const othersRef = useRef(otherRoutes);
  useEffect(() => {
    othersRef.current = otherRoutes;
  });

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready || !map.getSource('route-main')) return;
    const main = route && route.length >= 2 ? unwrapped(route) : null;
    (map.getSource('route-main') as GeoJSONSource).setData(
      main ? { type: 'Feature', properties: { label: routeLabel }, geometry: { type: 'LineString', coordinates: main } } : EMPTY_FC,
    );
    map.setPaintProperty('main-line', 'line-color', routeColor);
    (map.getSource('route-waypoints') as GeoJSONSource).setData(
      main && showWaypoints
        ? {
            type: 'FeatureCollection',
            features: main.slice(1, -1).map((c) => ({ type: 'Feature', properties: { color: routeColor }, geometry: { type: 'Point', coordinates: c } })),
          }
        : EMPTY_FC,
    );
    const others = (othersRef.current ?? []).filter((o) => o.coords.length >= 2);
    (map.getSource('routes-other') as GeoJSONSource).setData({
      type: 'FeatureCollection',
      features: others.map((o) => ({
        type: 'Feature',
        properties: { key: o.key, color: o.color, label: o.label },
        geometry: { type: 'LineString', coordinates: unwrapped(o.coords) },
      })),
    });
    flyToRoute(true);
  }, [ready, route, routeColor, routeLabel, showWaypoints, otherKey, flyToRoute]);

  // ---- Markers (HTML, same look as the 2D map) ---------------------------
  const chokeKey = traversedChokepoints.join('|');
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    markersRef.current.forEach((m) => m.remove());
    const added: Marker[] = [];
    const add = (el: HTMLElement, at: [number, number], z = 0) => {
      el.style.zIndex = String(z);
      added.push(new Marker({ element: el, anchor: 'center' }).setLngLat(at).addTo(map));
    };
    const main = route && route.length >= 2 ? unwrapped(route) : null;

    for (const cp of CHOKEPOINT_REFS) {
      if (!traversedChokepoints.some((n) => findChokepoint(n)?.key === cp.key)) continue;
      add(htmlMarker(iconHtml(chokeIcon('traversed', cp.shortName)), `${cp.name} · traversed by this route`), [cp.lon, cp.lat], 1);
    }
    if (main) {
      const s = main[0];
      const e = main[main.length - 1];
      add(htmlMarker(iconHtml(SHIP_ICON), `Vessel at departure · route start (backend, snapped to water) · ${fmtCoord({ lat: s[1], lon: s[0] }, 4)}`), s, 2);
      const end = document.createElement('div');
      end.style.cssText = `width:10px;height:10px;border-radius:9999px;background:${BRAND.white};border:2px solid ${routeColor}`;
      end.title = `Route end (backend, snapped to water) · ${fmtCoord({ lat: e[1], lon: ((e[0] + 540) % 360) - 180 }, 4)}`;
      add(end, e, 2);
    }
    const place = (c: Coordinate, kind: 'O' | 'D', name?: string) => {
      const ref = main ? (kind === 'O' ? main[0][0] : main[main.length - 1][0]) : c.lon;
      const label = name ? name.split(',')[0].trim() : fmtCoord(c, 2);
      const role = kind === 'O' ? 'Origin' : 'Destination';
      add(htmlMarker(iconHtml(pinIcon(kind, label)), `${role}${name ? ` · ${name}` : ''} · ${fmtCoord(c, 4)}`), [alignLon(c.lon, ref), c.lat], 3);
    };
    if (origin) place(origin, 'O', originName);
    if (destination) place(destination, 'D', destinationName);
    markersRef.current = added;
    map.triggerRepaint(); // the 'idle' that follows re-checks far-side visibility
  }, [ready, route, routeColor, origin, destination, originName, destinationName, chokeKey]); // eslint-disable-line react-hooks/exhaustive-deps

  // ---- Controls -----------------------------------------------------------
  const toggleTerrain = () => {
    const map = mapRef.current;
    if (!map || terrain === 'unavailable') return;
    if (map.getTerrain()) {
      terrainWantedRef.current = false;
      map.setTerrain(null);
      setTerrain('off');
    } else {
      terrainWantedRef.current = true;
      map.setTerrain({ source: DEM_TERRAIN_SOURCE, exaggeration: exaggerationRef.current });
      setTerrain('on');
    }
  };
  const toggleOrbit = () => {
    const o = orbitRef.current;
    if (!o) return;
    if (o.isRunning) {
      o.pause();
      setOrbiting(false);
    } else {
      if ((mapRef.current?.getPitch() ?? 0) < 20) mapRef.current?.easeTo({ pitch: ROUTE_PITCH, duration: prefersReducedMotion() ? 0 : 700 });
      o.start();
      setOrbiting(true);
    }
  };
  const rotate = (d: number) => {
    const map = mapRef.current;
    if (!map) return;
    orbitRef.current?.pause();
    setOrbiting(false);
    map.easeTo({ bearing: map.getBearing() + d, duration: prefersReducedMotion() ? 0 : 500 });
  };
  const tilt = () => {
    const map = mapRef.current;
    if (!map) return;
    map.easeTo({ pitch: map.getPitch() > 20 ? 0 : ROUTE_PITCH, duration: prefersReducedMotion() ? 0 : 700 });
  };

  const btn =
    'grid h-9 w-9 place-items-center rounded-lg border border-line-strong bg-white text-slateblue transition-colors hover:border-sunset/80 hover:text-sunset-ink disabled:opacity-40';

  const terrainText =
    terrain === 'on'
      ? `3D relief on, depth and height stretched ×${exaggeration} at this zoom`
      : terrain === 'off'
        ? '3D relief switched off (flat)'
        : terrain === 'unavailable'
          ? 'No elevation data could be loaded: flat map'
          : 'Loading elevation…';

  return (
    <div className={cx('relative isolate overflow-hidden bg-black', className)}>
      <div ref={containerRef} className="absolute inset-0"
        // maplibre-gl.css gives .maplibregl-map position:relative, which would collapse this box to zero height.
        style={{ position: 'absolute', inset: 0 }} role="application" aria-label="Interactive 3D maritime route map" />

      {!ready && (
        <div className="pointer-events-none absolute inset-0 grid place-items-center text-xs text-white/85">Loading the 3D globe…</div>
      )}

      {/* Controls */}
      <div className="absolute right-3 top-3 z-[500] flex flex-col gap-1.5">
        <button type="button" className={btn} onClick={() => mapRef.current?.zoomIn()} aria-label="Zoom in" title="Zoom in">
          <Plus className="h-4 w-4" />
        </button>
        <button type="button" className={btn} onClick={() => mapRef.current?.zoomOut()} aria-label="Zoom out" title="Zoom out">
          <Minus className="h-4 w-4" />
        </button>
        <button type="button" className={btn} onClick={() => flyToRoute(true)} aria-label="Fly to route" title="Fly to route">
          <Maximize2 className="h-4 w-4" />
        </button>
        <button type="button" className={btn} onClick={resetWorld} aria-label="Reset to globe view" title="Globe view">
          <Globe2 className="h-4 w-4" />
        </button>
        <button type="button" className={cx(btn, orbiting && 'border-sunset text-sunset-ink')} onClick={toggleOrbit} aria-label={orbiting ? 'Stop orbit' : 'Orbit camera'} aria-pressed={orbiting} title={orbiting ? 'Stop orbit' : 'Orbit'}>
          {orbiting ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}
        </button>
        {!compact && (
          // Hidden on phones: two-finger gestures rotate there, and the column must fit short maps.
          <div className="hidden flex-col gap-1.5 sm:flex">
            <button type="button" className={btn} onClick={() => rotate(-30)} aria-label="Rotate left" title="Rotate left">
              <RotateCcw className="h-4 w-4" />
            </button>
            <button type="button" className={btn} onClick={() => rotate(30)} aria-label="Rotate right" title="Rotate right">
              <RotateCw className="h-4 w-4" />
            </button>
          </div>
        )}
        <button type="button" className={btn} onClick={tilt} aria-label="Tilt or flatten the camera" title="Tilt / flatten">
          <Compass className="h-4 w-4" />
        </button>
        <div className="relative">
          <button type="button" className={btn} onClick={() => setMenuOpen((o) => !o)} aria-label="Map layers" aria-expanded={menuOpen} title="Layers">
            <Layers className="h-4 w-4" />
          </button>
          {menuOpen && (
            <div className="absolute bottom-0 right-11 w-56 rounded-lg border border-line-strong bg-white p-1 text-xs shadow-xl">
              {(Object.keys(BASES_3D) as Base3DId[]).map((id) => (
                <button
                  key={id}
                  type="button"
                  disabled={id === 'relief' && terrain === 'unavailable'}
                  onClick={() => {
                    setBase(id);
                    setMenuOpen(false);
                  }}
                  className={cx(
                    'block w-full rounded-md px-2.5 py-1.5 text-left disabled:opacity-40',
                    id === base ? 'bg-sunset/20 text-sunset-ink' : 'text-slateblue hover:bg-navy/5',
                  )}
                >
                  {BASES_3D[id].label}
                </button>
              ))}
              <div className="my-1 border-t border-line" />
              <button
                type="button"
                onClick={toggleTerrain}
                disabled={terrain === 'unavailable' || terrain === 'loading'}
                className="flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-left text-slateblue hover:bg-navy/5 disabled:opacity-40"
              >
                <Mountain className="h-3.5 w-3.5" aria-hidden />
                {terrain === 'on' ? 'Switch 3D relief off' : 'Switch 3D relief on'}
              </button>
            </div>
          )}
        </div>
      </div>

      {/* Data note: what the picture is made of, said plainly. */}
      {!compact && (
        <div className="absolute left-3 top-14 z-[480] w-[min(320px,calc(100%-72px))]">
          {noteOpen ? (
            <div className="rounded-lg border border-line bg-white/95 p-3 text-[11.5px] leading-snug text-slateblue shadow-md backdrop-blur-sm">
              <p className="mb-1 flex items-center gap-1.5 font-semibold text-navy">
                <Info className="h-3.5 w-3.5" aria-hidden /> About this 3D view
              </p>
              <ul className="list-disc space-y-1 pl-4">
                <li>Route lines are the backend routing engine's coordinates, unchanged.</li>
                <li>
                  {terrainText}.
                  {terrain !== 'unavailable' && ' Sea-floor depth is NOAA ETOPO1 (1 arc-minute, about 1.8 km grid) from AWS Terrain Tiles.'}
                </li>
                <li>{terrain === 'unavailable' ? `Picture layer: ${BASES_3D[base].label}.` : BASES_3D[base].note}</li>
                <li>Not harbour-level: channels, berths and features under about 2 km are not resolved. Not for navigation.</li>
              </ul>
              {notices.map((n) => (
                <p key={n} className="mt-1.5 rounded border border-amber-300 bg-amber-50 px-2 py-1 text-[11px] text-amberInk" role="status">
                  {n}
                </p>
              ))}
              <button type="button" onClick={() => setNoteOpen(false)} className="mt-1.5 text-[11px] font-semibold text-sunset-ink underline">
                Hide
              </button>
            </div>
          ) : (
            <button
              type="button"
              onClick={() => setNoteOpen(true)}
              className="inline-flex h-8 items-center gap-1.5 rounded-full border border-line bg-white/95 px-3 text-[11.5px] font-semibold text-slateblue shadow-md"
              aria-expanded={false}
            >
              <Info className="h-3.5 w-3.5" aria-hidden /> About this 3D view{notices.length ? ` (${notices.length} notice${notices.length > 1 ? 's' : ''})` : ''}
            </button>
          )}
        </div>
      )}

      {/* Depth readout + legend */}
      {!compact && (tallMap || !noteOpen) && (
        <div className="pointer-events-none absolute bottom-8 left-3 z-[480] hidden rounded-md border border-line bg-white/95 px-3 py-2.5 text-[11px] text-slateblue shadow-md backdrop-blur-sm sm:block">
          <p className="mb-1.5 text-[9px] font-semibold uppercase tracking-[0.18em] text-mist">Legend</p>
          <ul className="flex flex-col gap-1.5">
            <li className="flex items-center gap-2">
              <span className="h-1 w-4 rounded" style={{ background: routeColor }} aria-hidden /> {otherRoutes?.length ? 'Selected route' : 'Calculated route'}
              {route && route.length >= 2 && <span className="text-mist">· {fmtNumber(route.length, 0)} pts</span>}
            </li>
            {(otherRoutes ?? []).map((o) => (
              <li key={o.key} className="flex items-center gap-2">
                <span className="w-4 border-t-[3px] border-dashed" style={{ borderColor: o.color }} aria-hidden /> {o.label}
              </li>
            ))}
          </ul>
          {base === 'relief' && terrain !== 'unavailable' && (
            <div className="mt-2">
              <p className="mb-1 text-[9px] font-semibold uppercase tracking-[0.18em] text-mist">Depth (m)</p>
              <div
                className="h-2 w-40 rounded-sm"
                style={{ background: `linear-gradient(to right, ${DEPTH_STOPS.map(([, c]) => c).join(', ')})` }}
                aria-hidden
              />
              <div className="mt-0.5 flex w-40 justify-between text-[10px] text-mist">
                <span>8,000</span>
                <span>2,000</span>
                <span>0</span>
              </div>
            </div>
          )}
          <p className="mt-2 min-h-[14px] font-mono text-[10.5px] text-navy">
            {depth
              ? `${depth.m < 0 ? 'Depth' : 'Height'} ≈ ${fmtNumber(Math.abs(Math.round(depth.m)), 0)} m · ${fmtCoord(depth.at, 2)}`
              : terrain === 'on'
                ? 'Point at the map for depth'
                : ''}
          </p>
        </div>
      )}
    </div>
  );
}
