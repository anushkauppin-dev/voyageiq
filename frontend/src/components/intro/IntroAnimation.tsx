import { useCallback, useEffect, useRef, useState } from 'react';
import { cx } from '../../lib/cx';
import { HERO_WAVE_HEIGHT, OceanWaves } from './OceanWaves';
import { ShipIllustration } from './ShipIllustration';
import { emergingWords } from './EmergingWords';
import { ArcLetters, CompassRing, CompassRose, SunFrame } from './BrandEmblem';

/** Full sequence length; keep in sync with the "Intro animation" keyframes in index.css. */
export const INTRO_DURATION_MS = 5400;
/** Reduced motion: the still scene, then a fade. */
const REDUCED_DURATION_MS = 2000;
/** Fade used when the user skips. */
const SKIP_FADE_MS = 450;

/** Ship width; the sun is sized from it, matching their proportions in the logo. */
const SHIP_WIDTH = 'clamp(170px, 34vw, 480px)';
/** Height within the tide where the ship's waterline (and the sun's centre) sits. */
const WATERLINE = '27%';

interface Props {
  /** Called once the intro has fully faded out (played through or skipped). */
  onFinish: () => void;
  reducedMotion: boolean;
}

/**
 * Cinematic maritime intro, a self-contained overlay. Mount it to play it;
 * give it a new `key` to replay it (the parent owns when it runs).
 *
 *   1. The ocean: warm cream, waves rise slowly.          0.0 – 1.0 s
 *   2. The sun emerges from behind the horizon.           0.5 – 1.7 s
 *   3. The ship fades in and rises onto the water.        1.3 – 2.4 s
 *   4. Maritime terms rise from behind the waves, fade.   2.2 – 5.3 s
 *      VOYAGEIQ letters fall one by one onto an arc
 *      around the sun (V first, Q last).                  2.2 – 3.9 s
 *      A thin compass ring appears behind the sun and a
 *      small needle swings to north; the ring fades.      3.7 – 5.4 s
 *   5. The tide settles to the landing hero's wave height
 *      and the overlay fades to reveal the landing page.  4.3 – 5.4 s
 */
export function IntroAnimation({ onFinish, reducedMotion }: Props) {
  const [leaving, setLeaving] = useState(false);
  const finishedRef = useRef(false);
  const skipRef = useRef<HTMLButtonElement>(null);

  const finish = useCallback(() => {
    if (finishedRef.current) return;
    finishedRef.current = true;
    onFinish();
  }, [onFinish]);

  const skip = useCallback(() => {
    if (finishedRef.current) return;
    setLeaving(true);
    window.setTimeout(finish, SKIP_FADE_MS);
  }, [finish]);

  // Natural end of the sequence.
  useEffect(() => {
    const t = window.setTimeout(finish, reducedMotion ? REDUCED_DURATION_MS : INTRO_DURATION_MS);
    return () => window.clearTimeout(t);
  }, [finish, reducedMotion]);

  // Escape skips; the Skip button takes focus so keyboard users can act at once.
  useEffect(() => {
    skipRef.current?.focus({ preventScroll: true });
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') skip();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [skip]);

  // As in the logo: a sun about as wide as the ship, its centre a little above the waterline.
  // The compass ring sits behind it in the same frame.
  const sun = (
    <SunFrame shipWidth={SHIP_WIDTH} waterline={WATERLINE}>
      <CompassRing />
      <div className="viq-intro__sun relative h-full w-full rounded-full bg-sunset" />
    </SunFrame>
  );

  // VOYAGEIQ letters on an arc around the top of the sun, plus the compass needle above them.
  // In front of every wave layer except the navy front wave, so they stay readable.
  const emblem = (
    <SunFrame shipWidth={SHIP_WIDTH} waterline={WATERLINE}>
      <ArcLetters fontSize={`calc(${SHIP_WIDTH} * 0.105)`} />
      <CompassRose size={`calc(${SHIP_WIDTH} * 0.085)`} />
    </SunFrame>
  );

  const ship = (
    <div className="absolute left-1/2 -translate-x-1/2" style={{ width: SHIP_WIDTH, bottom: WATERLINE }}>
      <div className="viq-intro__ship">
        <div className="viq-intro__bob">
          <ShipIllustration />
        </div>
      </div>
    </div>
  );

  return (
    <div
      className={cx('viq-intro fixed inset-0 z-[2000] overflow-hidden bg-logo-cream', reducedMotion && 'viq-intro--reduced', leaving && 'viq-intro--leaving')}
      role="dialog"
      aria-modal="true"
      aria-label="VoyageIQ introduction"
    >
      <button
        ref={skipRef}
        type="button"
        onClick={skip}
        className="absolute right-4 top-4 z-[60] rounded-md border border-navy/70 bg-white/70 px-3.5 py-2 text-xs font-semibold uppercase tracking-[0.14em] text-navy backdrop-blur-sm transition-colors hover:bg-navy hover:text-white sm:right-6 sm:top-6"
      >
        Skip intro
      </button>

      {/* Sun behind wave layer 2, ship behind layer 3, words between the layers. */}
      <OceanWaves
        className="viq-intro__tide"
        style={{ height: reducedMotion ? HERO_WAVE_HEIGHT : undefined, ['--hero-wave-h' as string]: HERO_WAVE_HEIGHT, overflow: 'visible' }}
        between={
          reducedMotion
            ? { 1: sun, 2: ship, 3: emblem }
            : {
                1: (
                  <>
                    {sun}
                    {emergingWords(1)}
                  </>
                ),
                2: (
                  <>
                    {ship}
                    {emergingWords(2)}
                  </>
                ),
                3: (
                  <>
                    {emblem}
                    {emergingWords(3)}
                  </>
                ),
              }
        }
      />
    </div>
  );
}
