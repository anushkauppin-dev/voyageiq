/**
 * VoyageIQ brand palette for code that cannot use Tailwind classes
 * (Leaflet layer styles, inline tooltip HTML). The same values are defined as
 * Tailwind tokens in index.css (@theme); keep the two in sync.
 *
 * Brand identity: white base; ship navy and sunset orange (from the logo) are the
 * defining accents; slate blue is secondary; light cream is used sparingly.
 * Derived shades exist only for states and contrast:
 *   - sunsetInk / mist / brick / kelp / amberInk are text colours that reach
 *     at least 4.5:1 on white (sunset orange itself is ~2.0:1 on white, so it is
 *     used for fills, lines and highlights, never for text).
 */
export const BRAND = {
  white: '#FFFFFF',
  cream: '#F8E6C9',
  wash: '#F5F7F9',
  line: '#E3E8EC',
  navy: '#19364B',
  slateblue: '#30485B',
  sunset: '#FF9F50',
  sunset600: '#F28C3A',
  sunsetInk: '#A3501B',
  mist: '#55687A',
  brick: '#A33A2B',
  kelp: '#335C45',
  amberInk: '#85570A',
} as const;

/** Map colour system (same values as the --color-origin/destination/choke/route/ship tokens in index.css). */
export const MAP_COLORS = {
  origin: '#22A06B',
  destination: '#E05252',
  choke: '#F4C542',
  route: '#FF9F50',
  ship: '#19364B',
} as const;
