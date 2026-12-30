import type { Map as MlMap } from 'maplibre-gl';

/**
 * Turns the camera slowly around the current centre (adapted from MalleHaadi's
 * OrbitCameraController). Zoom and pitch are left as the viewer set them. Any hand
 * on the map (drag, wheel, touch) pauses it. With reduced motion it steps a quarter
 * turn every few seconds instead of moving continuously.
 */
export class OrbitCamera {
  private raf = 0;
  private timer = 0;
  private last = 0;
  private running = false;
  private readonly stopOnInput = (e: { originalEvent?: unknown }) => {
    if (e.originalEvent && this.running) {
      this.pause();
      this.onPause();
    }
  };

  private map: MlMap;
  private degPerSec: number;
  private reduced: boolean;
  private onPause: () => void;

  constructor(map: MlMap, degPerSec: number, reduced: boolean, onPause: () => void) {
    this.map = map;
    this.degPerSec = degPerSec;
    this.reduced = reduced;
    this.onPause = onPause;
    for (const ev of ['mousedown', 'touchstart', 'wheel'] as const) map.on(ev, this.stopOnInput);
  }

  get isRunning() {
    return this.running;
  }

  start() {
    if (this.running) return;
    this.running = true;
    if (this.reduced) {
      this.timer = window.setInterval(() => this.map.easeTo({ bearing: this.map.getBearing() + 90, duration: 0 }), 2800);
      return;
    }
    this.last = performance.now();
    this.raf = requestAnimationFrame(this.tick);
  }

  pause() {
    this.running = false;
    cancelAnimationFrame(this.raf);
    window.clearInterval(this.timer);
  }

  dispose() {
    this.pause();
    for (const ev of ['mousedown', 'touchstart', 'wheel'] as const) this.map.off(ev, this.stopOnInput);
  }

  private tick = (now: number) => {
    if (!this.running) return;
    const dt = Math.min(0.25, (now - this.last) / 1000);
    this.last = now;
    // Do not fight a camera animation that is already running (e.g. fly to route).
    if (!this.map.isMoving()) this.map.jumpTo({ bearing: this.map.getBearing() + this.degPerSec * dt });
    this.raf = requestAnimationFrame(this.tick);
  };
}
