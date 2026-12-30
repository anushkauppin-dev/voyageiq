import { useState } from 'react';
import { AlertTriangle, Anchor, ChevronDown, Download, ListOrdered, MapPinned } from 'lucide-react';
import type { RouteETARequest, RouteETAResponse } from '../../types/api';
import { Badge, Button, Card, KV, KVList } from '../ui/primitives';
import { cx } from '../../lib/cx';
import { fmtCoord, fmtNumber, fmtInt } from '../../lib/format';
import { haversineKm } from '../../lib/geo';

function downloadGeoJSON(req: RouteETARequest, r: RouteETAResponse) {
  const geojson = {
    type: 'FeatureCollection',
    features: [
      {
        type: 'Feature',
        properties: {
          voyage_id: r.voyage_id,
          vessel_type: r.vessel_type,
          total_distance_km: r.total_distance_km,
          eta_hours: r.eta_hours,
          prediction_source: r.prediction_source,
          traversed_chokepoints: r.traversed_chokepoints,
          requested_origin: [req.origin.lon, req.origin.lat],
          requested_destination: [req.destination.lon, req.destination.lat],
        },
        geometry: { type: 'LineString', coordinates: r.coordinates },
      },
    ],
  };
  const blob = new Blob([JSON.stringify(geojson, null, 2)], { type: 'application/geo+json' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `${r.voyage_id}.geojson`;
  a.click();
  URL.revokeObjectURL(url);
}

export function RouteDetails({ req, r }: { req: RouteETARequest; r: RouteETAResponse }) {
  const [showWaypoints, setShowWaypoints] = useState(false);
  const first = r.coordinates[0];
  const last = r.coordinates[r.coordinates.length - 1];
  const startSnap = first ? haversineKm(req.origin, { lon: first[0], lat: first[1] }) : null;
  const endSnap = last ? haversineKm(req.destination, { lon: last[0], lat: last[1] }) : null;
  const isDirect = r.coordinates.length === 2;

  return (
    <Card
      title="Route details"
      subtitle="Geometry and routing summary from the backend A* routing engine (not ML)"
      icon={MapPinned}
      actions={
        <Button size="sm" icon={Download} onClick={() => downloadGeoJSON(req, r)}>
          GeoJSON
        </Button>
      }
    >
      <div className="space-y-4">
        <KVList>
          <KV label="Route found">
            <Badge tone={r.route_found ? 'success' : 'danger'}>{r.route_found ? 'Yes' : 'No'}</Badge>
          </KV>
          <KV label="Voyage ID" mono>
            {r.voyage_id}
          </KV>
          <KV label="Requested origin" mono>
            {fmtCoord(req.origin)}
          </KV>
          <KV label="Requested destination" mono>
            {fmtCoord(req.destination)}
          </KV>
          {startSnap !== null && (
            <KV label="Route start offset" mono>
              {fmtNumber(startSnap, 2)} km
            </KV>
          )}
          {endSnap !== null && (
            <KV label="Route end offset" mono>
              {fmtNumber(endSnap, 2)} km
            </KV>
          )}
          <KV label="Route points" mono>
            {fmtInt(r.coordinates.length)}
          </KV>
          <KV label="ETA segments (≤ 50 km)" mono>
            {fmtInt(r.total_segments)}
          </KV>
          <KV label="Refinement level reached" mono>
            {r.refinement_level_reached} / {req.refinement_level}
          </KV>
        </KVList>

        {isDirect && (
          <p className="text-[11px] leading-relaxed text-mist">
            The backend returned a direct two-point route: origin and destination have a clear line of sight over water, so the
            routing graphs were not needed.
          </p>
        )}
        <p className="text-[11px] leading-relaxed text-mist">
          Offsets show how far the backend moved each endpoint to reach navigable water before routing.
        </p>

        <div>
          <p className="mb-1.5 flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wider text-mist">
            <Anchor className="h-3.5 w-3.5" aria-hidden /> Chokepoints traversed
          </p>
          {r.traversed_chokepoints.length === 0 ? (
            <p className="text-xs text-mist">None on this route.</p>
          ) : (
            <div className="flex flex-wrap gap-1.5">
              {r.traversed_chokepoints.map((c) => (
                <Badge key={c} tone="warning" className="whitespace-normal">
                  {c}
                </Badge>
              ))}
            </div>
          )}
        </div>

        {r.warnings.length > 0 && (
          <div>
            <p className="mb-1.5 text-[11px] font-medium uppercase tracking-wider text-mist">Routing warnings</p>
            <ul className="space-y-1">
              {r.warnings.map((w, i) => (
                <li key={i} className="flex gap-2 text-xs text-amber-ink">
                  <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
                  {w}
                </li>
              ))}
            </ul>
          </div>
        )}

        <div className="rounded-lg border border-line">
          <button
            type="button"
            onClick={() => setShowWaypoints((s) => !s)}
            aria-expanded={showWaypoints}
            className="flex w-full items-center justify-between px-3 py-2.5 text-xs text-slateblue hover:text-navy"
          >
            <span className="flex items-center gap-2">
              <ListOrdered className="h-3.5 w-3.5" aria-hidden /> Route coordinates ({r.coordinates.length})
            </span>
            <ChevronDown className={cx('h-4 w-4 transition-transform', showWaypoints && 'rotate-180')} aria-hidden />
          </button>
          {showWaypoints && (
            <div className="max-h-72 overflow-auto border-t border-line">
              <table className="w-full text-left font-mono text-[11px] tabular-nums">
                <thead className="sticky top-0 bg-white text-mist">
                  <tr>
                    <th className="px-3 py-1.5 font-medium">#</th>
                    <th className="px-3 py-1.5 font-medium">Latitude</th>
                    <th className="px-3 py-1.5 font-medium">Longitude</th>
                  </tr>
                </thead>
                <tbody className="text-slateblue">
                  {r.coordinates.map(([lon, lat], i) => (
                    <tr key={i} className="border-t border-line">
                      <td className="px-3 py-1 text-mist">{i + 1}</td>
                      <td className="px-3 py-1">{lat.toFixed(5)}</td>
                      <td className="px-3 py-1">{lon.toFixed(5)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </Card>
  );
}
