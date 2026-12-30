import L from 'leaflet';

/** Tile basemaps offered on VoyageIQ maps (all free Esri services, no API key). */
export type BaseLayerId = 'dark' | 'ocean' | 'satellite';

/** Esri ocean basemap: GEBCO/NOAA bathymetry shading plus ocean and place names. */
export function oceanLayers(): L.LayerGroup {
  return L.layerGroup([
    L.tileLayer('https://services.arcgisonline.com/arcgis/rest/services/Ocean/World_Ocean_Base/MapServer/tile/{z}/{y}/{x}', {
      attribution: 'Tiles &copy; Esri — GEBCO, NOAA, National Geographic',
      maxZoom: 13,
    }),
    L.tileLayer('https://services.arcgisonline.com/arcgis/rest/services/Ocean/World_Ocean_Reference/MapServer/tile/{z}/{y}/{x}', {
      maxZoom: 13,
    }),
  ]);
}

export const BASE_LAYERS: Record<BaseLayerId, { label: string; make: () => L.Layer }> = {
  ocean: {
    label: 'Ocean bathymetry',
    make: oceanLayers,
  },
  dark: {
    label: 'Dark canvas',
    make: () =>
      L.layerGroup([
        L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}', {
          attribution: 'Tiles &copy; Esri',
          maxZoom: 16,
        }),
        L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}', {
          maxZoom: 16,
        }),
      ]),
  },
  satellite: {
    label: 'Satellite',
    make: () =>
      L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {
        attribution: 'Tiles &copy; Esri — Earthstar Geographics',
        maxZoom: 18,
      }),
  },
};
