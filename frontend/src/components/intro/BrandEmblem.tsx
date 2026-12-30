import type { CSSProperties, ReactNode } from 'react';

/*
 * The VOYAGEIQ emblem pieces added to the intro: letters on an arc over the
 * sun, a thin compass ring behind the sun and a small compass rose at the top
 * centre of the letter arc. All of them are drawn inside a "sun frame" (see IntroAnimation): a
 * square box with the sun's own size and centre, so they always line up with
 * the sun at any screen size. Geometry below is in units of the frame width.
 *
 * Clearances (ship width W, frame width 1.02 W): the ship's masts reach at most
 * ~0.48 W from the sun's centre, the sun's radius is 0.51 W, so letters centred
 * on a 0.64 W arc sit fully outside the sun and never cover the ship.
 */

const WORD = 'VOYAGEIQ';
/**
 * Degrees between neighbouring letters; the arc is symmetric about the top.
 * 10.5° puts letter centres about 1.1 em apart on the arc, so VOYAGEIQ reads
 * as one word (the whole arc spans 73.5°).
 */
const STEP_DEG = 10.5;
/** Arc radius (to the letters' centres) as a fraction of the frame width: 0.64 W / 1.02 W. */
const ARC_R = 0.64 / 1.02;
/**
 * Letters start falling once the ship has settled (2.2 s), one every 0.1 s.
 * Each fall lasts 1.15 s (see .viq-letter), so the last letter lands at 4.05 s,
 * before the overlay starts fading at 4.54 s.
 */
const FIRST_DELAY_S = 2.2;
const STAGGER_S = 0.1;

/** Eight letters, V → Q, each falling into its own place on the arc. */
export function ArcLetters({ fontSize }: { fontSize: string }) {
  const first = -((WORD.length - 1) * STEP_DEG) / 2;
  return (
    <div className="absolute inset-0" aria-hidden>
      {[...WORD].map((ch, i) => {
        const deg = first + i * STEP_DEG;
        const rad = (deg * Math.PI) / 180;
        // Position in the frame (percent of its width/height; the frame is square).
        const left = 50 + Math.sin(rad) * ARC_R * 100;
        const top = 50 - Math.cos(rad) * ARC_R * 100;
        return (
          <span key={i} className="absolute" style={{ left: `${left}%`, top: `${top}%`, transform: 'translate(-50%, -50%)' }}>
            {/* Falls straight down the screen... */}
            <span className="viq-letter block" style={{ animationDelay: `${FIRST_DELAY_S + i * STAGGER_S}s` } as CSSProperties}>
              {/* ...and rests tangent to the arc, like the curved lettering in the logo. */}
              <span
                className="block font-serif font-bold leading-none text-navy"
                style={{ fontSize, transform: `rotate(${deg}deg)`, letterSpacing: 0 }}
              >
                {ch}
              </span>
            </span>
          </span>
        );
      })}
    </div>
  );
}

/** Thin compass outline just outside the sun, with cardinal and 30° ticks. */
export function CompassRing() {
  const ticks = Array.from({ length: 12 }, (_, i) => i * 30);
  return (
    <svg
      className="viq-compass-ring absolute left-1/2 top-1/2 h-[122%] w-[122%] -translate-x-1/2 -translate-y-1/2 overflow-visible text-navy"
      viewBox="-61 -61 122 122"
      aria-hidden
    >
      <g fill="none" stroke="currentColor" vectorEffect="non-scaling-stroke">
        <circle r="56" strokeWidth="1.2" vectorEffect="non-scaling-stroke" />
        <circle r="53.5" strokeWidth="0.6" strokeDasharray="0.6 2.2" vectorEffect="non-scaling-stroke" />
        {ticks.map((a) => (
          <line
            key={a}
            x1="0"
            y1={a % 90 === 0 ? -60 : -58.5}
            x2="0"
            y2="-56"
            strokeWidth={a % 90 === 0 ? 1.4 : 0.8}
            transform={`rotate(${a})`}
            vectorEffect="non-scaling-stroke"
          />
        ))}
      </g>
    </svg>
  );
}

/** Radius of the rose's centre (fraction of the ship width): just outside the letters' tops. */
const ROSE_R = 0.722;

/**
 * Minimal compass rose at the top centre of the letter arc: four slim points
 * drawn with thin deep-navy strokes (north a little longer), one half of each
 * point shaded, no outer ring. It fades in and turns gently to north after
 * the letters have landed.
 */
export function CompassRose({ size }: { size: string }) {
  const points = [
    { a: 0, len: 10 },
    { a: 90, len: 7.2 },
    { a: 180, len: 7.2 },
    { a: 270, len: 7.2 },
  ];
  return (
    <div
      className="absolute left-1/2 -translate-x-1/2 -translate-y-1/2"
      style={{ top: `${50 - (ROSE_R / 1.02) * 100}%`, width: size, height: size }}
      aria-hidden
    >
      <svg className="viq-compass-rose h-full w-full overflow-visible" viewBox="-10.5 -10.5 21 21">
        <g stroke="var(--color-navy)" strokeWidth="0.45" strokeLinejoin="round">
          {points.map(({ a, len }) => (
            <g key={a} transform={`rotate(${a})`}>
              {/* Shaded half and open half of each point. */}
              <path d={`M0 ${-len} L1.35 -1.35 L0 0 Z`} fill="var(--color-navy)" />
              <path d={`M0 ${-len} L-1.35 -1.35 L0 0 Z`} fill="none" />
            </g>
          ))}
        </g>
        <circle r="0.7" fill="var(--color-navy)" />
      </svg>
    </div>
  );
}

/** Square frame sharing the sun's size and centre; emblem pieces are drawn inside it. */
export function SunFrame({ shipWidth, waterline, children, className }: { shipWidth: string; waterline: string; children: ReactNode; className?: string }) {
  return (
    <div
      className={`absolute aspect-square ${className ?? ''}`}
      style={{
        width: `calc(${shipWidth} * 1.02)`,
        left: `calc(50% + ${shipWidth} * 0.03)`,
        bottom: `calc(${waterline} + ${shipWidth} * 0.12)`,
        transform: 'translate(-50%, 50%)',
      }}
    >
      {children}
    </div>
  );
}
