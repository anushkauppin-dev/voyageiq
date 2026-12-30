import L from 'leaflet';
import { BRAND, MAP_COLORS } from '../../theme';

/**
 * Marker icons shared by every VoyageIQ map (application map and the landing
 * page's chart), so the colour system is the same everywhere:
 * green origin, red destination, yellow chokepoints, navy vessel.
 */

export const escapeHtml = (s: string) =>
  s.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]!);

/**
 * Origin (green) / destination (red) pin with the selected port's name beside
 * it: origin label on the left, destination on the right, so the two rarely
 * collide. Points without a port name (typed or picked on the map) show their
 * coordinates instead.
 */
export function pinIcon(kind: 'O' | 'D', label: string): L.DivIcon {
  const color = kind === 'O' ? MAP_COLORS.origin : MAP_COLORS.destination;
  const side = kind === 'O' ? 'left' : 'right';
  return L.divIcon({
    className: '',
    html: `<div class="viq-pin"><div class="viq-pin__halo" style="background:${color}"></div><div class="viq-pin__dot" style="background:${color}"></div><span class="viq-pin__label viq-pin__label--${side}" style="border-color:${color}">${escapeHtml(label)}</span></div>`,
    iconSize: [26, 26],
    iconAnchor: [13, 13],
  });
}

/**
 * Yellow chokepoint diamond. Reference markers are lighter; unsupported ones get a red outline.
 * The name sits on the right unless `labelSide` is 'left' (used where it would hit a port label).
 */
export function chokeIcon(
  state: 'traversed' | 'reference' | 'unsupported',
  name?: string,
  labelSide: 'left' | 'right' = 'right',
): L.DivIcon {
  const opacity = state === 'reference' ? 0.7 : 1;
  const border = state === 'unsupported' ? BRAND.brick : BRAND.white;
  const label = name
    ? `<span class="viq-choke__label${labelSide === 'left' ? ' viq-choke__label--left' : ''}">${escapeHtml(name)}</span>`
    : '';
  return L.divIcon({
    className: '',
    html: `<div class="viq-choke-wrap"><div class="viq-choke" style="background:${MAP_COLORS.choke};border-color:${border};opacity:${opacity}"></div>${label}</div>`,
    iconSize: [16, 16],
    iconAnchor: [8, 8],
  });
}

/** Deep-navy vessel marker (lucide "ship" glyph). */
export const SHIP_ICON = L.divIcon({
  className: '',
  html: `<div class="viq-ship" style="background:${MAP_COLORS.ship}"><svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="#FFF1D9" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 10.189V14"/><path d="M12 2v3"/><path d="M19 13V7a2 2 0 0 0-2-2H7a2 2 0 0 0-2 2v6"/><path d="M19.38 20A11.6 11.6 0 0 0 21 14l-8.188-3.639a2 2 0 0 0-1.624 0L3 14a11.6 11.6 0 0 0 2.81 7.76"/><path d="M2 21c.6.5 1.2 1 2.5 1 2.5 0 2.5-2 5-2 1.3 0 1.9.5 2.5 1s1.2 1 2.5 1c2.5 0 2.5-2 5-2 1.3 0 1.9.5 2.5 1"/></svg></div>`,
  iconSize: [26, 26],
  iconAnchor: [13, 13],
});
