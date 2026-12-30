import { X } from 'lucide-react';
import type { VoyageRecord } from '../../state/voyageStorage';
import { VoyageMap } from '../map/VoyageMap';
import { voyageMetrics } from '../../lib/voyageMetrics';
import { fmtDateTime, fmtInt } from '../../lib/format';

/**
 * The stored route of one voyage on the standard VoyageIQ map, drawn exactly
 * from the saved coordinates (nothing is recalculated).
 */
export function VoyageRoutePreview({
  rec,
  originName,
  destinationName,
  onClose,
}: {
  rec: VoyageRecord;
  originName: string;
  destinationName: string;
  onClose: () => void;
}) {
  const m = voyageMetrics(rec);
  return (
    <section className="overflow-hidden rounded-lg border border-line bg-white" aria-label={`Route map: ${originName} to ${destinationName}`}>
      <header className="flex items-center justify-between gap-3 border-b border-line px-4 py-2.5">
        <div className="min-w-0">
          <h2 className="truncate text-sm font-semibold text-navy">
            {originName} → {destinationName}
          </h2>
          <p className="text-[11px] text-mist">
            {m.navigableKm !== null ? `${fmtInt(m.navigableKm)} km` : 'Distance unavailable'} · calculated {fmtDateTime(rec.createdAt)} · stored route, not recalculated
          </p>
        </div>
        <button type="button" onClick={onClose} className="rounded p-1.5 text-mist hover:bg-navy/5 hover:text-navy" aria-label="Close route map">
          <X className="h-4 w-4" aria-hidden />
        </button>
      </header>
      {m.hasGeometry ? (
        <VoyageMap
          className="h-[320px] sm:h-[380px]"
          compact
          origin={rec.request.origin}
          destination={rec.request.destination}
          originName={originName}
          destinationName={destinationName}
          route={rec.response.coordinates}
          routeLabel={`Stored route · ${fmtInt(m.navigableKm)} km`}
          traversedChokepoints={rec.response.traversed_chokepoints}
        />
      ) : (
        <p className="p-6 text-sm text-mist">This stored voyage has no route coordinates, so it cannot be drawn on the map.</p>
      )}
    </section>
  );
}
