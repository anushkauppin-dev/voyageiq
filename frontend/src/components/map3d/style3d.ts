import type { RasterDEMSourceSpecification, StyleSpecification } from 'maplibre-gl';

/**
 * MapLibre style for the VoyageIQ 3D maritime map.
 *
 * Elevation and bathymetry come from one tiled digital elevation model (DEM):
 * AWS Open Data "Terrain Tiles" (Tilezen / Mapzen), Terrarium encoding. The
 * ocean values in it are NOAA ETOPO1 (1 arc-minute, about 1.8 km grid); land is
 * SRTM / GMTED and regional models. The same tiles drive
 *   - the 3D surface (terrain), so the sea floor really is lower than the land,
 *   - the depth colours (color-relief: colour chosen from the elevation value),
 *   - the hillshade.
 * Nothing is downloaded up front: tiles are fetched only for the area in view,
 * only while the 3D view is open.
 *
 * The raster picture layers (Esri ocean, EMODnet, satellite) are hidden until
 * chosen, and hidden raster sources request no tiles.
 */

export const DEM_SOURCE = 'dem';
export const DEM_TERRAIN_SOURCE = 'dem-terrain';

/** Picture layers the viewer can choose; the 3D relief always comes from the DEM. */
export type Base3DId = 'relief' | 'ocean' | 'emodnet' | 'satellite';

export const BASES_3D: Record<Base3DId, { label: string; note: string; layers: string[] }> = {
  relief: {
    label: 'Depth relief (DEM)',
    note: 'Colours computed from the elevation tiles: ETOPO1 depth at sea (about 1.8 km grid), SRTM/GMTED height on land.',
    layers: ['dem-color', 'dem-hillshade'],
  },
  ocean: {
    label: 'Esri ocean chart',
    note: 'Esri World Ocean Base picture (GEBCO, NOAA). The 3D relief underneath is still the ETOPO1 DEM.',
    layers: ['esri-ocean'],
  },
  emodnet: {
    label: 'EMODnet bathymetry',
    note: 'EMODnet World Base Layer picture: about 115 m depth grid in European seas, GEBCO (about 500 m) elsewhere. The 3D relief is still ETOPO1.',
    layers: ['emodnet'],
  },
  satellite: {
    label: 'Satellite',
    note: 'Esri World Imagery. The 3D relief underneath is the ETOPO1 / SRTM DEM.',
    layers: ['satellite'],
  },
};

const TERRARIUM = 'https://elevation-tiles-prod.s3.amazonaws.com/terrarium/{z}/{x}/{y}.png';

/**
 * Elevation tiles stop at z11: ETOPO1 depth has no more detail beyond about z7, and
 * z11 already resolves SRTM land relief. Deeper zooms over-zoom the z11 tile instead
 * of fetching ever more tiles.
 */
const DEM_MAXZOOM = 11;

const DEM_ATTRIBUTION =
  '<a href="https://github.com/tilezen/joerd/blob/master/docs/attribution.md" target="_blank" rel="noreferrer">Terrain Tiles</a>: NOAA ETOPO1, SRTM, GMTED2010 and others';

/**
 * Depth / height colours. Sequential blues for the sea (darker = deeper), a single
 * warm neutral ramp for land; the break at 0 m draws the coastline from the DEM.
 */
export const DEPTH_STOPS: [number, string][] = [
  [-8000, '#0A1C2E'],
  [-6000, '#0E2A44'],
  [-4000, '#153C5C'],
  [-3000, '#1B4B70'],
  [-2000, '#235D86'],
  [-1000, '#2F74A0'],
  [-200, '#5797BF'],
  [-50, '#86BAD7'],
  [-1, '#B7DAEA'],
];
const LAND_STOPS: [number, string][] = [
  [0, '#E7E1CF'],
  [300, '#D8D0B6'],
  [1000, '#C4B796'],
  [2500, '#A8987A'],
  [4500, '#EEECE6'],
];

export const SKY = {
  'sky-color': '#9CC7E4',
  'horizon-color': '#EAF3F8',
  'fog-color': '#F2F6F8',
  'sky-horizon-blend': 0.6,
  'horizon-fog-blend': 0.5,
  'fog-ground-blend': 0.85,
  'atmosphere-blend': ['interpolate', ['linear'], ['zoom'], 0, 1, 5, 1, 7, 0],
} as const;

/**
 * Vertical exaggeration for the current zoom. Ocean depth is a few km on a 40,000 km
 * planet, so seen from far away it must be stretched a lot to be visible; close up
 * it is stretched much less. Always reported to the viewer.
 */
export function exaggerationFor(zoom: number): number {
  if (zoom < 3) return 40;
  if (zoom < 4.5) return 20;
  if (zoom < 6) return 10;
  if (zoom < 8) return 5;
  return 2.5;
}

const flat = (stops: [number, string][]) => stops.flatMap(([v, c]) => [v, c]);

export function buildMaritimeStyle(): StyleSpecification {
  const dem = (): RasterDEMSourceSpecification => ({
    type: 'raster-dem',
    tiles: [TERRARIUM],
    tileSize: 256,
    encoding: 'terrarium',
    maxzoom: DEM_MAXZOOM,
    attribution: DEM_ATTRIBUTION,
  });
  return {
    version: 8,
    name: 'VoyageIQ maritime 3D',
    projection: { type: 'globe' },
    sky: SKY as unknown as StyleSpecification['sky'],
    sources: {
      // Two sources over the same tiles: MapLibre recommends a separate source for terrain.
      [DEM_SOURCE]: dem(),
      [DEM_TERRAIN_SOURCE]: dem(),
      'esri-ocean': {
        type: 'raster',
        tiles: ['https://services.arcgisonline.com/arcgis/rest/services/Ocean/World_Ocean_Base/MapServer/tile/{z}/{y}/{x}'],
        tileSize: 256,
        maxzoom: 13,
        attribution: 'Esri — GEBCO, NOAA, National Geographic',
      },
      emodnet: {
        type: 'raster',
        tiles: ['https://tiles.emodnet-bathymetry.eu/2020/baselayer/web_mercator/{z}/{x}/{y}.png'],
        tileSize: 256,
        maxzoom: 12,
        attribution: '<a href="https://emodnet.ec.europa.eu/en/bathymetry" target="_blank" rel="noreferrer">EMODnet Bathymetry</a>',
      },
      satellite: {
        type: 'raster',
        tiles: ['https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}'],
        tileSize: 256,
        maxzoom: 17,
        attribution: 'Esri — Earthstar Geographics',
      },
      'esri-labels': {
        type: 'raster',
        tiles: ['https://services.arcgisonline.com/arcgis/rest/services/Ocean/World_Ocean_Reference/MapServer/tile/{z}/{y}/{x}'],
        tileSize: 256,
        maxzoom: 13,
        attribution: 'Esri',
      },
    },
    layers: [
      { id: 'background', type: 'background', paint: { 'background-color': '#153C5C' } },
      {
        id: 'dem-color',
        type: 'color-relief',
        source: DEM_SOURCE,
        paint: {
          'color-relief-color': ['interpolate', ['linear'], ['elevation'], ...flat(DEPTH_STOPS), ...flat(LAND_STOPS)],
          'color-relief-opacity': 1,
        },
      },
      { id: 'esri-ocean', type: 'raster', source: 'esri-ocean', layout: { visibility: 'none' } },
      { id: 'emodnet', type: 'raster', source: 'emodnet', layout: { visibility: 'none' } },
      { id: 'satellite', type: 'raster', source: 'satellite', layout: { visibility: 'none' } },
      {
        id: 'dem-hillshade',
        type: 'hillshade',
        source: DEM_SOURCE,
        paint: {
          'hillshade-shadow-color': '#0A1C2E',
          'hillshade-highlight-color': '#FFFFFF',
          'hillshade-accent-color': '#30485B',
          'hillshade-exaggeration': ['interpolate', ['linear'], ['zoom'], 1, 0.55, 6, 0.4, 10, 0.3],
          'hillshade-illumination-anchor': 'map',
        },
      },
      { id: 'esri-labels', type: 'raster', source: 'esri-labels', paint: { 'raster-opacity': 0.9 } },
    ],
  };
}
