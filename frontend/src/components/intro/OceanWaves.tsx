import { useState } from 'react';
import type { CSSProperties, ReactNode } from 'react';
import { cx } from '../../lib/cx';
import { BRAND } from '../../theme';

/**
 * Layered, looping ocean waves drawn with SVG and animated with CSS transforms
 * only (GPU-composited, no JavaScript per frame).
 *
 * Each layer is a seamless wave tile twice the container width that slides
 * by half its width, so the loop never shows a seam. Animation phases are
 * derived from the wall clock, so two OceanWaves mounted at the same moment
 * (the intro overlay and the landing hero beneath it) move in lockstep and
 * the intro can hand over to the hero without a visible jump.
 *
 * `between` renders content between layers: `between[2]` sits in front of
 * layer 2 and behind layer 3, so it appears to rise out of the water.
 */

/** Height of the landing hero's waves; the intro's tide settles exactly here. */
export const HERO_WAVE_HEIGHT = 'clamp(150px, 30vh, 320px)';

const VIEW_W = 2880; // two 1440-wide periods
const VIEW_H = 320;

interface Layer {
  baseline: number; // y of the still-water line within the 320-high viewBox
  amp: number;
  periods: number; // wave crests per 1440 px (integer keeps the tile seamless)
  fill: string;
  opacity: number;
  durationMs: number;
  reverse?: boolean;
  crest?: boolean;
}

const LAYERS: Layer[] = [
  { baseline: 118, amp: 12, periods: 2, fill: BRAND.slateblue, opacity: 0.16, durationMs: 40_000 },
  { baseline: 158, amp: 16, periods: 3, fill: BRAND.slateblue, opacity: 0.36, durationMs: 31_000, reverse: true },
  { baseline: 204, amp: 15, periods: 2, fill: BRAND.slateblue, opacity: 0.82, durationMs: 24_000 },
  { baseline: 246, amp: 13, periods: 3, fill: BRAND.navy, opacity: 1, durationMs: 17_000, crest: true },
];

function wavePath(baseline: number, amp: number, periods: number, closed: boolean): string {
  const wl = 1440 / periods;
  let d = `M0 ${baseline} Q${wl / 4} ${baseline - amp} ${wl / 2} ${baseline}`;
  for (let x = wl; x <= VIEW_W + 0.1; x += wl / 2) d += ` T${x} ${baseline}`;
  return closed ? `${d} L${VIEW_W} ${VIEW_H} L0 ${VIEW_H} Z` : d;
}

interface Props {
  className?: string;
  style?: CSSProperties;
  between?: Partial<Record<1 | 2 | 3, ReactNode>>;
}

export function OceanWaves({ className, style, between }: Props) {
  // Wall-clock phase (see above). Captured once per mount.
  const [startedAt] = useState(() => Date.now());

  return (
    <div className={cx('pointer-events-none absolute inset-x-0 bottom-0 overflow-hidden', className)} style={style} aria-hidden>
      {LAYERS.map((layer, i) => (
        <div key={i} className="absolute inset-0" style={{ zIndex: (i + 1) * 10 }}>
          <svg
            className={cx('viq-wave absolute bottom-0 left-0 h-full', layer.reverse && 'viq-wave--reverse')}
            style={{ width: '200%', animationDuration: `${layer.durationMs}ms`, animationDelay: `-${startedAt % layer.durationMs}ms` }}
            viewBox={`0 0 ${VIEW_W} ${VIEW_H}`}
            preserveAspectRatio="none"
          >
            <path d={wavePath(layer.baseline, layer.amp, layer.periods, true)} fill={layer.fill} fillOpacity={layer.opacity} />
            {layer.crest && (
              <path
                d={wavePath(layer.baseline, layer.amp, layer.periods, false)}
                fill="none"
                stroke="#ffffff"
                strokeOpacity={0.55}
                strokeWidth={2}
                vectorEffect="non-scaling-stroke"
              />
            )}
          </svg>
          {between?.[(i + 1) as 1 | 2 | 3] && (
            <div className="absolute inset-0" style={{ zIndex: 1 }}>
              {between[(i + 1) as 1 | 2 | 3]}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}
