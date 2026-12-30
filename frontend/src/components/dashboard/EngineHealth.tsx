import { RefreshCw } from 'lucide-react';
import { useBackendStatus } from '../../state/BackendStatusContext';
import { useVoyage } from '../../state/VoyageContext';
import { fmtInt } from '../../lib/format';
import { cx } from '../../lib/cx';
import { STATUS_STYLE } from './status';
import type { StatusLevel } from './status';
import { routeValidation } from '../../lib/routeOptions';

interface Row {
  label: string;
  level: StatusLevel;
  value: string;
}

/**
 * Short technical summary from GET /health and GET /, plus the land-check
 * outcome of the latest stored route. Whether the backend is up is shown once,
 * by the Engine status card above; this section only adds detail.
 */
export function EngineHealth() {
  const { state, health, root, lastChecked, refresh } = useBackendStatus();
  const { history } = useVoyage();
  const latest = history[0] ?? null;

  let rows: Row[] = [];
  if (health) {
    rows = [
      {
        label: 'Global graph',
        level: health.graph_loaded ? 'ok' : 'fail',
        value: health.graph_loaded ? `${fmtInt(health.graph_nodes)} nodes · ${fmtInt(health.graph_edges)} edges` : 'Not loaded',
      },
      {
        label: 'Water polygons',
        level: health.data_loaded ? 'ok' : 'fail',
        value: health.data_loaded ? `${fmtInt(health.features_count)} loaded` : 'Not loaded',
      },
      {
        label: 'Chokepoints',
        level: health.supported_chokepoints.length ? 'ok' : 'warn',
        value: `${health.supported_chokepoints.length} supported${health.unsupported_chokepoints.length ? ` · ${health.unsupported_chokepoints.length} not navigable` : ''}`,
      },
    ];
  }
  rows.push(
    !latest
      ? { label: 'Latest route check', level: 'idle', value: 'No route yet' }
      : routeValidation(latest.response) === 'flagged'
        ? { label: 'Latest route check', level: 'warn', value: 'Segments flagged' }
        : routeValidation(latest.response) === 'passed'
          ? { label: 'Latest route check', level: 'ok', value: 'Land check passed' }
          : { label: 'Latest route check', level: 'idle', value: 'Land check not verified' },
  );

  return (
    <div>
      {state === 'offline' && <p className="mt-3 text-xs text-mist">Engine details are unavailable while the backend is unreachable.</p>}
      <ul className="mt-1">
        {rows.map((r) => (
          <li key={r.label} className="flex items-center gap-3 border-b border-navy/[0.08] py-2.5 text-sm">
            <span className={cx('h-2 w-2 shrink-0 rounded-full', STATUS_STYLE[r.level].dot)} aria-hidden />
            <span className="text-slateblue">{r.label}</span>
            <span className="ml-auto text-right font-mono text-[12px] tabular-nums text-navy">{r.value}</span>
          </li>
        ))}
      </ul>
      <div className="mt-2.5 flex items-center justify-between text-[11px] text-mist">
        <span>
          {root ? `API v${root.version} · ` : ''}
          {lastChecked ? `checked ${lastChecked.toLocaleTimeString()}` : 'not checked yet'}
        </span>
        <button type="button" onClick={refresh} className="inline-flex items-center gap-1 font-medium text-slateblue transition-colors hover:text-sunset-ink">
          <RefreshCw className="h-3 w-3" aria-hidden /> Re-check
        </button>
      </div>
    </div>
  );
}
