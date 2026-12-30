import type { Coordinate, RefinementLevel, VesselType } from '../types/api';
import type { PlannerFormValues } from '../lib/validation';

export interface PortRef extends Coordinate {
  name: string;
  country: string;
}

/** Approximate harbour-approach coordinates used to fill the form quickly. */
export const PORTS: PortRef[] = [
  { name: 'Trelleborg', country: 'Sweden', lat: 55.375, lon: 13.157 },
  { name: 'Rostock', country: 'Germany', lat: 54.09, lon: 12.1 },
  { name: 'Helsinki', country: 'Finland', lat: 60.15, lon: 24.96 },
  { name: 'Tallinn', country: 'Estonia', lat: 59.45, lon: 24.77 },
  { name: 'Stockholm approach', country: 'Sweden', lat: 59.3, lon: 18.95 },
  { name: 'Gdańsk', country: 'Poland', lat: 54.41, lon: 18.68 },
  { name: 'Klaipėda', country: 'Lithuania', lat: 55.72, lon: 21.1 },
  { name: 'Rotterdam', country: 'Netherlands', lat: 51.95, lon: 4.3 },
  { name: 'Hamburg (Elbe mouth)', country: 'Germany', lat: 53.9, lon: 8.7 },
  { name: 'Singapore', country: 'Singapore', lat: 1.25, lon: 103.85 },
  { name: 'Mumbai (JNPT)', country: 'India', lat: 18.95, lon: 72.85 },
  { name: 'Alexandria', country: 'Egypt', lat: 31.2, lon: 29.9 },
  { name: 'Dubai (Jebel Ali)', country: 'UAE', lat: 25.0, lon: 55.05 },
  { name: 'Shanghai (Yangshan)', country: 'China', lat: 30.6, lon: 121.9 },
  { name: 'Tokyo / Yokohama', country: 'Japan', lat: 35.4, lon: 139.68 },
  { name: 'Piraeus', country: 'Greece', lat: 37.94, lon: 23.63 },
  { name: 'New York / New Jersey', country: 'USA', lat: 40.65, lon: -74.05 },
  { name: 'Cape Town', country: 'South Africa', lat: -33.9, lon: 18.44 },
];

export interface RoutePreset {
  id: string;
  name: string;
  description: string;
  origin: Coordinate;
  destination: Coordinate;
  vesselType: VesselType;
  refinementLevel: RefinementLevel;
}

export const ROUTE_PRESETS: RoutePreset[] = [
  {
    id: 'trelleborg-rostock',
    name: 'Trelleborg → Rostock',
    description: 'Baltic Ro-Ro ferry crossing, inside the ETA model training region',
    origin: { lat: 55.375, lon: 13.157 },
    destination: { lat: 54.09, lon: 12.1 },
    vesselType: 'ro_ro',
    refinementLevel: 1,
  },
  {
    id: 'helsinki-tallinn',
    name: 'Helsinki → Tallinn',
    description: 'Short Gulf of Finland passenger crossing',
    origin: { lat: 60.15, lon: 24.96 },
    destination: { lat: 59.45, lon: 24.77 },
    vesselType: 'passenger',
    refinementLevel: 1,
  },
  {
    id: 'singapore-rotterdam',
    name: 'Singapore → Rotterdam',
    description: 'Asia–Europe trunk via Malacca, Suez, Gibraltar and Dover',
    origin: { lat: 1.25, lon: 103.85 },
    destination: { lat: 51.95, lon: 4.3 },
    vesselType: 'container',
    refinementLevel: 2,
  },
  {
    id: 'mumbai-alexandria',
    name: 'Mumbai → Alexandria',
    description: 'Arabian Sea to the Mediterranean via Bab-el-Mandeb and Suez',
    origin: { lat: 18.95, lon: 72.85 },
    destination: { lat: 31.2, lon: 29.9 },
    vesselType: 'oil_tanker',
    refinementLevel: 2,
  },
];

/** Returns form values with a preset's coordinates, vessel type and refinement level applied. */
export function applyPreset(values: PlannerFormValues, p: RoutePreset): PlannerFormValues {
  return {
    ...values,
    originLat: String(p.origin.lat),
    originLon: String(p.origin.lon),
    destLat: String(p.destination.lat),
    destLon: String(p.destination.lon),
    vesselType: p.vesselType,
    refinementLevel: p.refinementLevel,
  };
}
