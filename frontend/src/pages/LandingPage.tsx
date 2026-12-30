import { useCallback, useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { ArrowRight } from 'lucide-react';
import type { CSSProperties } from 'react';
import { LandingHeader } from '../components/layout/GlobalNavigation';
import { LandingMap } from '../components/landing/LandingMap';
import { CapabilityStrip, HeroCards } from '../components/landing/HeroPanels';
import { IntroAnimation } from '../components/intro/IntroAnimation';
import { hasSeenIntro, markIntroSeen, usePrefersReducedMotion } from '../lib/intro';
import type { IntroRouteState } from '../lib/intro';
import { cx } from '../lib/cx';

const CTA_BASE =
  'inline-flex h-12 items-center justify-center gap-2 whitespace-nowrap rounded-lg px-6 text-[13px] font-semibold uppercase tracking-[0.12em] transition-colors';

/** Cream wash behind the hero copy: left to right on wide screens, top to bottom on narrow ones. */
const GRADIENT_WIDE =
  'linear-gradient(90deg, rgb(255 241 217 / 0.95) 0%, rgb(255 241 217 / 0.88) 26%, rgb(255 241 217 / 0.5) 40%, rgb(255 241 217 / 0) 56%)';
const GRADIENT_NARROW =
  'linear-gradient(180deg, rgb(255 241 217 / 0.95) 0%, rgb(255 241 217 / 0.88) 28%, rgb(255 241 217 / 0) 33%, rgb(255 241 217 / 0) 50%, rgb(255 241 217 / 0.85) 58%, rgb(255 241 217 / 0.95) 100%)';

export function LandingPage() {
  const location = useLocation();
  const navigate = useNavigate();
  const reducedMotion = usePrefersReducedMotion();
  const headingRef = useRef<HTMLHeadingElement>(null);
  const routeFrameRef = useRef<HTMLDivElement>(null);

  // Which intro run (if any) should play. Each run has its own id, so a replay
  // mounts a fresh IntroAnimation (new key) and only one instance ever exists:
  //   - "Replay intro" link elsewhere: router state { replayIntro }
  //   - VoyageIQ logo on this page: local replay counter
  //   - first entry in this browser session
  // Returning from the application ("Back to Home") never plays the intro on its own.
  const [seenAtMount] = useState(() => hasSeenIntro() || (location.state as IntroRouteState | null)?.fromApp === true);
  const [logoReplays, setLogoReplays] = useState(0);
  const replayId = (location.state as IntroRouteState | null)?.replayIntro;
  const introId: string | null =
    replayId !== undefined ? `link-${replayId}` : logoReplays > 0 ? `logo-${logoReplays}` : seenAtMount ? null : 'first-visit';
  const [dismissed, setDismissed] = useState<ReadonlySet<string>>(() => new Set());
  const showIntro = introId !== null && !dismissed.has(introId);
  // The hero (chart, copy, cards) animates in once the intro has handed over.
  const heroActive = !showIntro;
  const rise = heroActive ? 'viq-rise' : undefined;
  const delay = (s: number): CSSProperties | undefined => (heroActive ? { animationDelay: `${s}s` } : undefined);

  const onIntroFinish = useCallback(() => {
    markIntroSeen();
    if (introId !== null) setDismissed((prev) => new Set(prev).add(introId));
    // Drop the replay request from history so a reload does not replay it.
    if (replayId !== undefined) navigate('.', { replace: true, state: null });
    headingRef.current?.focus({ preventScroll: true });
  }, [introId, replayId, navigate]);

  const replayIntro = useCallback(() => {
    if (showIntro) return; // already playing: never stack a second overlay
    setLogoReplays((n) => n + 1);
  }, [showIntro]);

  return (
    <div className={cx('h-full bg-white', showIntro ? 'overflow-hidden' : 'overflow-y-auto')}>
      {showIntro && <IntroAnimation key={introId} onFinish={onIntroFinish} reducedMotion={reducedMotion} />}

      {/* ---------------- Hero: full-screen chart, copy on the left, cards on the right ---------------- */}
      <section
        className="relative isolate flex min-h-[100dvh] flex-col overflow-hidden bg-[#e9eff2] lg:h-[100dvh] lg:min-h-[680px]"
        aria-labelledby="hero-title"
      >
        <LandingMap active={heroActive} reducedMotion={reducedMotion} frameRef={routeFrameRef} className="absolute inset-0 z-0" />

        {/* Warm cream wash behind the copy so it stays readable over the chart. */}
        <div className="pointer-events-none absolute inset-0 z-[1] hidden lg:block" style={{ background: GRADIENT_WIDE }} aria-hidden />
        <div className="pointer-events-none absolute inset-0 z-[1] lg:hidden" style={{ background: GRADIENT_NARROW }} aria-hidden />

        <LandingHeader className="relative z-20" onLogoClick={replayIntro} />

        <div className="relative z-10 flex flex-1 flex-col px-6 sm:px-10 lg:flex-row lg:items-center lg:gap-6 lg:px-16">
          {/* Copy */}
          <div className={cx('pt-10 sm:pt-14 lg:w-[clamp(380px,36vw,560px)] lg:shrink-0 lg:pt-0', !heroActive && 'opacity-0')}>
            <p className={cx('flex items-center gap-3 text-[11px] font-semibold uppercase tracking-[0.24em] text-sunset-ink', rise)} style={delay(0.05)}>
              <span className="h-px w-8 bg-sunset" aria-hidden />
              VoyageIQ · Maritime route planning
            </p>
            <h1
              id="hero-title"
              ref={headingRef}
              tabIndex={-1}
              className={cx('mt-5 text-[clamp(2.75rem,5.6vw,5.25rem)] font-medium leading-[1.0] tracking-tight text-navy outline-none', rise)}
              style={delay(0.12)}
            >
              Navigate beyond <em className="font-medium italic text-sunset-ink">boundaries.</em>
            </h1>
            <p className={cx('mt-5 font-serif text-[clamp(1.15rem,1.9vw,1.5rem)] italic text-slateblue', rise)} style={delay(0.22)}>
              Every voyage deserves a smarter course.
            </p>
            <p className={cx('mt-3 max-w-md text-[15px] leading-relaxed text-mist', rise)} style={delay(0.3)}>
              Plan maritime voyages with backend-powered route generation, ETA estimates (ML where it applies, a speed formula otherwise), engineering-based fuel estimation and environmental route analysis.
            </p>
            <div className={cx('mt-8', rise)} style={delay(0.38)}>
              <Link to="/plan" className={cx(CTA_BASE, 'bg-sunset text-navy shadow-sm hover:bg-sunset-600')}>
                Plan your voyage <ArrowRight className="h-4 w-4" aria-hidden />
              </Link>
            </div>
            <p className={cx('mt-6 font-mono text-[11px] tracking-wide text-slateblue/80', rise)} style={delay(0.46)}>
              01°15′N 103°51′E <span className="text-sunset-ink">→</span> 51°57′N 004°18′E
              <span className="ml-2 font-sans text-mist">· sample route</span>
            </p>
          </div>

          {/* Empty frame: the chart fits the sample route inside this box (see LandingMap). */}
          <div ref={routeFrameRef} className="h-[42vh] min-h-[260px] lg:my-12 lg:h-auto lg:min-h-0 lg:flex-1 lg:self-stretch" aria-hidden />

          {/* Floating information cards */}
          <HeroCards visible={heroActive} className="pb-8 sm:grid-cols-2 lg:w-[290px] lg:shrink-0 lg:grid-cols-1 lg:pb-0 xl:w-[310px]" />
        </div>

        <CapabilityStrip visible={heroActive} />
      </section>
    </div>
  );
}
