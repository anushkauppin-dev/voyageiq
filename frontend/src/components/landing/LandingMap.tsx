import { useEffect, useRef } from 'react';
import type { RefObject } from 'react';
import L from 'leaflet';
import { oceanLayers } from '../map/basemaps';
import { chokeIcon, pinIcon, SHIP_ICON } from '../map/mapIcons';
import { findChokepoint } from '../../data/chokepoints';
import type { ChokepointRef } from '../../data/chokepoints';
import { SAMPLE_ROUTE, SAMPLE_VOYAGE } from '../../data/sampleVoyage';
import { routeToLatLngs } from '../../lib/geo';
import { cx } from '../../lib/cx';
import { BRAND, MAP_COLORS } from '../../theme';

/**
 * Full-bleed chart behind the landing hero.
 *
 * A real Leaflet map on the same Esri ocean basemap as the application,
 * restyled light (see .viq-land-map in index.css) and non-interactive, so the
 * page scrolls normally over it. It shows SAMPLE_ROUTE, a captured VoyageIQ
 * engine result, never a recalculated or invented route.
 *
 * The route is framed inside `frameRef` (an empty element in the hero layout
 * between the copy and the cards), so it is never hidden behind either.
 *
 * When `active` turns true the sequence runs: route draws, markers appear as
 * the line reaches them, then the vessel sails the route on a slow loop.
 */

const LATLNGS = routeToLatLngs(SAMPLE_ROUTE);
const ROUTE_BOUNDS = L.latLngBounds(LATLNGS);
const CHOKEPOINTS = SAMPLE_VOYAGE.traversedChokepoints
  .map((n) => findChokepoint(n))
  .filter((c): c is ChokepointRef => c !== undefined);
/** Labels that go on the left so they clear a nearby port label. */
const LEFT_LABELS = new Set(['english_channel']);

const DRAW_DELAY_MS = 500;
const DRAW_MS = 2800;
const SHIP_LOOP_MS = 56000;
/** Where the vessel rests when motion is reduced (Arabian Sea, between Malacca and Bab-el-Mandeb). */
const SHIP_REST = 0.3;
const GRID_STEP = 15;
/** Room kept around the route for port labels and marker halos. */
const LABEL_ROOM = 28;
/** Extra on the right: the Malacca label sits right of Singapore at the route's east end. */
const LABEL_ROOM_RIGHT = 64;

const easeInOut = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2);

const latLabel = (lat: number) => (lat === 0 ? '0°' : `${Math.abs(lat)}°${lat > 0 ? 'N' : 'S'}`);
const lonLabel = (lon: number) => {
  const l = ((((lon + 180) % 360) + 360) % 360) - 180;
  return l === 0 || l === -180 ? `${Math.abs(l)}°` : `${Math.abs(l)}°${l > 0 ? 'E' : 'W'}`;
};

/** Cumulative share of the route's on-screen length at each vertex (0 … 1). */
function routeFractions(map: L.Map): number[] {
  const pts = LATLNGS.map((ll) => map.latLngToLayerPoint(ll));
  const cum = [0];
  for (let i = 1; i < pts.length; i++) cum.push(cum[i - 1] + pts[i].distanceTo(pts[i - 1]));
  const total = cum[cum.length - 1] || 1;
  return cum.map((d) => d / total);
}

/** Position along the route for a share of its length. */
function pointAt(fr: number[], f: number): L.LatLngExpression {
  if (f <= 0) return LATLNGS[0];
  if (f >= 1) return LATLNGS[LATLNGS.length - 1];
  let i = 1;
  while (i < fr.length - 1 && fr[i] < f) i++;
  const t = (f - fr[i - 1]) / (fr[i] - fr[i - 1] || 1);
  const [a, b] = [LATLNGS[i - 1], LATLNGS[i]];
  return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
}

/** Share of the route's length at the vertex nearest to a point. */
function fractionNear(fr: number[], lat: number, lon: number): number {
  let best = 0;
  let bestD = Infinity;
  LATLNGS.forEach(([la, lo], i) => {
    const d = (la - lat) ** 2 + (lo - lon) ** 2;
    if (d < bestD) {
      bestD = d;
      best = i;
    }
  });
  return fr[best];
}

interface LandingMapProps {
  active: boolean;
  reducedMotion: boolean;
  frameRef: RefObject<HTMLElement | null>;
  className?: string;
}

export function LandingMap({ active, reducedMotion, frameRef, className }: LandingMapProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<L.Map | null>(null);
  const gridRef = useRef<L.LayerGroup | null>(null);
  const overlayRef = useRef<L.LayerGroup | null>(null);

  // ---- Map lifecycle and framing --------------------------------------
  useEffect(() => {
    const el = containerRef.current;
    if (!el || mapRef.current) return;
    const map = L.map(el, {
      center: [25, 50],
      zoom: 3,
      zoomSnap: 0,
      zoomControl: false,
      attributionControl: false, // the Esri credit is shown in the hero's bottom strip
      dragging: false,
      touchZoom: false,
      scrollWheelZoom: false,
      doubleClickZoom: false,
      boxZoom: false,
      keyboard: false,
      zoomAnimation: false,
    });
    oceanLayers().addTo(map);
    gridRef.current = L.layerGroup().addTo(map);
    overlayRef.current = L.layerGroup().addTo(map);
    mapRef.current = map;

    const fit = () => {
      const c = el.getBoundingClientRect();
      const f = frameRef.current?.getBoundingClientRect();
      const useFrame = f !== undefined && f.width > 80 && f.height > 80;
      const box = useFrame
        ? { left: f.left - c.left, top: f.top - c.top, right: f.right - c.left, bottom: f.bottom - c.top }
        : { left: 0, top: 0, right: c.width, bottom: c.height };
      map.fitBounds(ROUTE_BOUNDS, {
        paddingTopLeft: [Math.max(0, box.left) + LABEL_ROOM, Math.max(0, box.top) + LABEL_ROOM],
        paddingBottomRight: [Math.max(0, c.width - box.right) + LABEL_ROOM_RIGHT, Math.max(0, c.height - box.bottom) + LABEL_ROOM],
        animate: false,
      });
      drawGraticule(map, gridRef.current!, box);
    };

    fit();
    const ro = new ResizeObserver(() => {
      map.invalidateSize({ animate: false });
      fit();
    });
    ro.observe(el);
    if (frameRef.current) ro.observe(frameRef.current);

    return () => {
      ro.disconnect();
      map.remove();
      mapRef.current = null;
      gridRef.current = null;
      overlayRef.current = null;
    };
  }, [frameRef]);

  // ---- Route, markers and vessel ----------------------------------------
  useEffect(() => {
    const map = mapRef.current;
    const group = overlayRef.current;
    if (!active || !map || !group) return;

    let raf = 0;
    const lineStyle = { interactive: false, smoothFactor: 0, lineJoin: 'round', lineCap: 'round' } as const;
    const casing = L.polyline(LATLNGS, { ...lineStyle, color: BRAND.navy, weight: 7, opacity: 0.3 }).addTo(group);
    const line = L.polyline(LATLNGS, { ...lineStyle, color: MAP_COLORS.route, weight: 4, opacity: 1 }).addTo(group);
    const fr = routeFractions(map);

    const show = (m: L.Marker, animate: boolean) => {
      m.addTo(group);
      if (animate) m.getElement()?.firstElementChild?.classList.add('viq-land-pop');
    };
    // Each marker appears when the drawn line reaches it.
    const pending: { at: number; marker: L.Marker }[] = [
      {
        at: 0,
        marker: L.marker(LATLNGS[0], { icon: pinIcon('O', SAMPLE_VOYAGE.originName), interactive: false, keyboard: false, zIndexOffset: 1000 }),
      },
      ...CHOKEPOINTS.map((cp) => ({
        at: fractionNear(fr, cp.lat, cp.lon),
        marker: L.marker([cp.lat, cp.lon], {
          icon: chokeIcon('traversed', cp.shortName, LEFT_LABELS.has(cp.key) ? 'left' : 'right'),
          interactive: false,
          keyboard: false,
        }),
      })),
      {
        at: 1,
        marker: L.marker(LATLNGS[LATLNGS.length - 1], {
          icon: pinIcon('D', SAMPLE_VOYAGE.destinationName),
          interactive: false,
          keyboard: false,
          zIndexOffset: 1000,
        }),
      },
    ].sort((a, b) => a.at - b.at);
    const ship = L.marker(LATLNGS[0], { icon: SHIP_ICON, interactive: false, keyboard: false, zIndexOffset: 900 });

    if (reducedMotion) {
      pending.forEach((p) => show(p.marker, false));
      ship.setLatLng(pointAt(fr, SHIP_REST));
      show(ship, false);
      return () => {
        group.clearLayers();
      };
    }

    const paths = [casing.getElement(), line.getElement()].filter(Boolean) as SVGPathElement[];
    const setDraw = (p: number) => {
      for (const path of paths) {
        // Measured every frame so a resize mid-draw stays correct.
        const len = path.getTotalLength();
        path.style.strokeDasharray = `${len} ${len}`;
        path.style.strokeDashoffset = `${len * (1 - p)}`;
      }
    };
    setDraw(0);

    const sail = (startedAt: number) => {
      show(ship, true);
      const step = (now: number) => {
        const f = ((now - startedAt) % SHIP_LOOP_MS) / SHIP_LOOP_MS;
        ship.setLatLng(pointAt(fr, f));
        // Fade out on arrival and back in at departure instead of jumping.
        ship.setOpacity(Math.min(1, f / 0.02, (1 - f) / 0.02));
        raf = requestAnimationFrame(step);
      };
      raf = requestAnimationFrame(step);
    };

    const drawStart = performance.now() + DRAW_DELAY_MS;
    const draw = (now: number) => {
      const t = Math.min(1, Math.max(0, (now - drawStart) / DRAW_MS));
      const p = easeInOut(t);
      setDraw(p);
      while (pending.length && pending[0].at <= p + 1e-6 && now >= drawStart) show(pending.shift()!.marker, true);
      if (t < 1) {
        raf = requestAnimationFrame(draw);
      } else {
        for (const path of paths) {
          path.style.strokeDasharray = '';
          path.style.strokeDashoffset = '';
        }
        pending.splice(0).forEach((p) => show(p.marker, true));
        sail(now);
      }
    };
    raf = requestAnimationFrame(draw);

    return () => {
      cancelAnimationFrame(raf);
      group.clearLayers();
    };
  }, [active, reducedMotion]);

  // Leaflet adds its own classes to the map element, so React never re-renders
  // that element's className: the fade is applied to a wrapper instead.
  return (
    <div aria-hidden className={cx('pointer-events-none', active ? 'viq-land-fade' : 'opacity-0', className)}>
      <div ref={containerRef} className="viq-land-map h-full w-full" />
    </div>
  );
}

/**
 * Light 15° graticule with coordinate labels: latitudes along the right edge
 * of the route frame, longitudes along its bottom edge.
 */
function drawGraticule(map: L.Map, group: L.LayerGroup, box: { left: number; top: number; right: number; bottom: number }) {
  group.clearLayers();
  const style = { color: BRAND.navy, weight: 1, opacity: 0.16, dashArray: '2 6', interactive: false } as const;
  const view = map.getBounds();
  const west = Math.floor(view.getWest() / GRID_STEP) * GRID_STEP;
  const east = Math.ceil(view.getEast() / GRID_STEP) * GRID_STEP;

  for (let lat = -75; lat <= 75; lat += GRID_STEP) L.polyline([[lat, west], [lat, east]], style).addTo(group);
  for (let lon = west; lon <= east; lon += GRID_STEP) L.polyline([[-80, lon], [84, lon]], style).addTo(group);

  const label = (at: L.LatLngExpression, text: string, kind: 'lat' | 'lon') =>
    L.marker(at, {
      icon: L.divIcon({ className: '', html: `<span class="viq-grat viq-grat--${kind}">${text}</span>`, iconSize: [0, 0] }),
      interactive: false,
      keyboard: false,
    }).addTo(group);

  const labelLon = map.containerPointToLatLng([box.right + 8, 0]).lng;
  const top = map.containerPointToLatLng([0, box.top]).lat;
  const bottom = map.containerPointToLatLng([0, box.bottom]).lat;
  for (let lat = -75; lat <= 75; lat += GRID_STEP) if (lat < top && lat > bottom) label([lat, labelLon], latLabel(lat), 'lat');

  const labelLat = map.containerPointToLatLng([0, box.bottom + 6]).lat;
  const left = map.containerPointToLatLng([box.left, 0]).lng;
  const right = map.containerPointToLatLng([box.right, 0]).lng;
  for (let lon = west; lon <= east; lon += GRID_STEP) if (lon > left && lon < right) label([labelLat, lon], lonLabel(lon), 'lon');
}
