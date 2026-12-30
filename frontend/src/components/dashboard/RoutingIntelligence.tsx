import { Anchor, GitBranch, Layers3, MountainSnow, Waypoints } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import { useBackendStatus } from '../../state/BackendStatusContext';
import type { HealthResponse } from '../../types/api';
import { cx } from '../../lib/cx';
import { STATUS_STYLE } from './status';
import type { StatusLevel } from './status';

interface Capability {
  name: string;
  icon: LucideIcon;
  role: string;
  /** Matches the backend's own description in GET / supported_functionality. */
  reported: RegExp;
  /** Data the capability needs at runtime, from GET /health. */
  ready: (h: HealthResponse) => boolean;
  readyDetail: (h: HealthResponse) => string;
  notReadyDetail: string;
}

/*
 * Roles describe the routing engine as implemented (app/routing): A* with a
 * geodesic heuristic over the global water graph, Dijkstra as its fallback,
 * land checks against OSM water polygons, chokepoint registry, and regional
 * corridor refinement of the coarse global path.
 */
const CAPABILITIES: Capability[] = [
  {
    name: 'A* Pathfinding',
    icon: Waypoints,
    role: 'Primary shortest-path search over the global water graph, guided by geodesic distance.',
    reported: /A\*/,
    ready: (h) => h.graph_loaded,
    readyDetail: (h) => `${h.graph_nodes.toLocaleString()} nodes in graph`,
    notReadyDetail: 'Global graph not loaded',
  },
  {
    name: "Dijkstra's Algorithm",
    icon: GitBranch,
    role: 'Exhaustive fallback search used if A* cannot return a path.',
    reported: /dijkstra/i,
    ready: (h) => h.graph_loaded,
    readyDetail: (h) => `${h.graph_edges.toLocaleString()} edges searchable`,
    notReadyDetail: 'Global graph not loaded',
  },
  {
    name: 'Land Avoidance',
    icon: MountainSnow,
    role: 'Every refined segment is checked against OpenStreetMap water polygons.',
    reported: /water polygons|validation/i,
    ready: (h) => h.data_loaded,
    readyDetail: (h) => `${h.features_count.toLocaleString()} water polygons`,
    notReadyDetail: 'Water polygons not loaded',
  },
  {
    name: 'Chokepoint Detection',
    icon: Anchor,
    role: 'Recognises passages such as Suez, Malacca, Hormuz and Gibraltar on a route.',
    reported: /chokepoint|strait|canal/i,
    ready: (h) => h.supported_chokepoints.length > 0,
    readyDetail: (h) =>
      `${h.supported_chokepoints.length} supported` + (h.unsupported_chokepoints.length ? ` · ${h.unsupported_chokepoints.length} not navigable` : ''),
    notReadyDetail: 'No chokepoints reported',
  },
  {
    name: 'Multi-level Refinement',
    icon: Layers3,
    role: 'A coarse global path is refined in a regional corridor, then smoothed by line of sight.',
    reported: /refinement/i,
    ready: (h) => h.graph_loaded && h.data_loaded,
    readyDetail: () => 'Global + regional levels',
    notReadyDetail: 'Graph or polygons not loaded',
  },
];

export function RoutingIntelligence() {
  const { state, health, root } = useBackendStatus();
  const offline = state === 'offline';

  return (
    <ul className="grid grid-cols-1 border-l border-t border-navy/10 sm:grid-cols-2 xl:grid-cols-5">
      {CAPABILITIES.map((c) => {
        let level: StatusLevel;
        let label: string;
        let detail: string;
        if (offline) {
          [level, label, detail] = ['fail', 'Unavailable', 'Backend unreachable'];
        } else if (!health) {
          [level, label, detail] = ['idle', 'Checking', 'Waiting for the backend'];
        } else if (root && !root.supported_functionality.some((f) => c.reported.test(f))) {
          [level, label, detail] = ['warn', 'Not reported', 'Not listed by the backend'];
        } else if (!c.ready(health)) {
          [level, label, detail] = ['warn', 'Not ready', c.notReadyDetail];
        } else {
          [level, label, detail] = ['ok', 'Operational', c.readyDetail(health)];
        }
        const st = STATUS_STYLE[level];
        return (
          <li key={c.name} className="group flex flex-col border-b border-r border-navy/10 bg-white p-5 transition-colors duration-300 hover:bg-ivory-deep/40">
            <div className="flex items-center justify-between">
              <c.icon className="h-5 w-5 text-navy" strokeWidth={1.5} aria-hidden />
              <span className={cx('inline-flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.14em]', st.text)}>
                <span className={cx('h-1.5 w-1.5 rounded-full', st.dot)} aria-hidden />
                {label}
              </span>
            </div>
            <h3 className="mt-4 font-serif text-[17px] font-semibold leading-snug text-navy">{c.name}</h3>
            <p className="mt-1.5 flex-1 text-xs leading-relaxed text-mist">{c.role}</p>
            <p className="mt-4 border-t border-navy/10 pt-2.5 font-mono text-[11px] text-slateblue">{detail}</p>
          </li>
        );
      })}
    </ul>
  );
}
