import { Component, lazy, Suspense, useState } from 'react';
import type { ErrorInfo, ReactNode } from 'react';
import { AlertTriangle } from 'lucide-react';
import { VoyageMap } from '../map/VoyageMap';
import type { VoyageMapProps } from '../map/VoyageMap';
import { cx } from '../../lib/cx';
import { hasWebGL, loadMapView, saveMapView } from './mapView';
import type { MapViewMode } from './mapView';

/** MapLibre and the terrain style are fetched only when 3D is first opened. */
const Maritime3DMap = lazy(() => import('./Maritime3DMap'));

/** Catches a 3D failure (chunk could not load, WebGL error) and hands control back to 2D. */
class Map3DBoundary extends Component<{ onError: (msg: string) => void; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  componentDidCatch(error: Error, _info: ErrorInfo) {
    this.props.onError(`The 3D map could not be shown (${error.message || 'unknown error'}).`);
  }
  render() {
    return this.state.failed ? null : this.props.children;
  }
}

/**
 * The application route map with a 2D/3D switch. 2D is the existing Leaflet map,
 * unchanged; 3D is the lazily loaded MapLibre globe. Both draw the same backend
 * route coordinates. Picking a point on the map (planner) always uses 2D.
 */
export function RouteMap(props: VoyageMapProps) {
  const { className, pickTarget, compact } = props;
  const [mode, setMode] = useState<MapViewMode>(loadMapView);
  const [failure, setFailure] = useState<string | null>(null);
  const webgl = hasWebGL();
  const picking = !!pickTarget;
  const show3d = mode === '3d' && webgl && !failure && !picking;

  const choose = (m: MapViewMode) => {
    setMode(m);
    saveMapView(m);
    if (m === '3d') setFailure(null);
  };

  const seg = (active: boolean) =>
    cx(
      'h-7 rounded-md px-2.5 text-[11.5px] font-semibold transition-colors',
      active ? 'bg-navy text-white' : 'text-slateblue hover:bg-navy/5',
    );

  return (
    <div className={cx('relative isolate overflow-hidden', className)}>
      {show3d ? (
        <div className="absolute inset-0">
          <Map3DBoundary onError={setFailure}>
            <Suspense fallback={<div className="absolute inset-0 grid place-items-center bg-black text-xs text-white/85">Loading the 3D map…</div>}>
              <Maritime3DMap
                className="h-full w-full"
                origin={props.origin}
                destination={props.destination}
                originName={props.originName}
                destinationName={props.destinationName}
                route={props.route}
                routeLabel={props.routeLabel}
                routeColor={props.routeColor}
                otherRoutes={props.otherRoutes}
                onSelectOtherRoute={props.onSelectOtherRoute}
                traversedChokepoints={props.traversedChokepoints}
                showWaypoints={props.showWaypoints}
                compact={compact}
                onFatal={setFailure}
              />
            </Suspense>
          </Map3DBoundary>
        </div>
      ) : (
        <div className="absolute inset-0">
          <VoyageMap {...props} className="h-full w-full" />
        </div>
      )}

      {/* 2D / 3D switch */}
      <div className="absolute left-3 top-3 z-[540] flex flex-col items-start gap-1.5">
        <div className="flex gap-0.5 rounded-lg border border-line-strong bg-white p-0.5 shadow-md" role="group" aria-label="Map view">
          <button type="button" className={seg(!show3d)} aria-pressed={!show3d} onClick={() => choose('2d')}>
            2D
          </button>
          <button
            type="button"
            className={seg(show3d)}
            aria-pressed={show3d}
            onClick={() => choose('3d')}
            disabled={!webgl || picking}
            title={!webgl ? 'This browser has no WebGL, which the 3D map needs' : picking ? 'Picking a point uses the 2D map' : '3D globe with sea-floor relief'}
          >
            3D
          </button>
        </div>
        {mode === '3d' && (failure || !webgl) && (
          <p className="flex max-w-[260px] items-start gap-1.5 rounded-md border border-amber-300 bg-amber-50 px-2 py-1 text-[11px] text-amberInk shadow" role="status">
            <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0" aria-hidden />
            {failure ?? 'This browser has no WebGL, so the 3D map is unavailable.'} Showing the 2D map.
          </p>
        )}
        {mode === '3d' && picking && webgl && !failure && (
          <p className="rounded-md border border-line bg-white/95 px-2 py-1 text-[11px] text-slateblue shadow">Picking a point uses the 2D map.</p>
        )}
      </div>
    </div>
  );
}
