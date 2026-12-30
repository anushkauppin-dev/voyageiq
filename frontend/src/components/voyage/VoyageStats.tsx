import { Clock, Gauge, Route as RouteIcon, Ship } from 'lucide-react';
import type { RouteETAResponse } from '../../types/api';
import { Stat } from '../ui/primitives';
import { fmtDuration, fmtNumber, kmToNm } from '../../lib/format';
import { vesselLabel, SPEED_SOURCE_LABELS, labelOr } from '../../lib/eta';
import { EtaKindBadge } from './EtaAnalytics';

export function VoyageStats({ r }: { r: RouteETAResponse }) {
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      <Stat
        label="Route distance"
        icon={RouteIcon}
        value={fmtNumber(r.total_distance_km, 1)}
        unit="km"
        hint={`${fmtNumber(kmToNm(r.total_distance_km), 1)} nautical miles`}
      />
      <Stat
        label="Estimated duration"
        icon={Clock}
        tone="accent"
        value={fmtDuration(r.eta_hours)}
        hint={<EtaKindBadge r={r} />}
      />
      <Stat
        label="Speed"
        icon={Gauge}
        value={fmtNumber(r.speed_knots, 1)}
        unit="kn"
        hint={labelOr(SPEED_SOURCE_LABELS, r.speed_source)}
      />
      <Stat label="Vessel" icon={Ship} value={<span className="font-sans text-lg">{vesselLabel(r.vessel_type)}</span>} hint={`${r.total_segments} route segments`} />
    </div>
  );
}
