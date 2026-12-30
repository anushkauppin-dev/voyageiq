import { useSyncExternalStore } from 'react';

/*
 * The intro plays when a visitor first enters the site in a browser session
 * (a new tab or window), not only once per browser forever, and it can be
 * replayed at any time (logo on the landing page, "Replay intro" link).
 * sessionStorage keeps a reload or a return from the app from replaying it.
 */
const INTRO_SEEN_KEY = 'voyageiq.introSeen.session';

export function hasSeenIntro(): boolean {
  try {
    return sessionStorage.getItem(INTRO_SEEN_KEY) === '1';
  } catch {
    return false; // storage blocked: playing it is harmless and skippable
  }
}

export function markIntroSeen(): void {
  try {
    sessionStorage.setItem(INTRO_SEEN_KEY, '1');
  } catch {
    /* storage unavailable */
  }
}

/** Router state used by "Replay intro" links: navigate('/', { state: replayIntroState() }). */
export interface IntroRouteState {
  replayIntro?: number;
  /** Set by "Back to Home" in the application: show the landing page without the intro. */
  fromApp?: boolean;
}
export const replayIntroState = (): IntroRouteState => ({ replayIntro: Date.now() });
export const homeFromAppState = (): IntroRouteState => ({ fromApp: true });

const REDUCED_MOTION_QUERY = '(prefers-reduced-motion: reduce)';

function subscribeReducedMotion(onChange: () => void) {
  const mq = window.matchMedia(REDUCED_MOTION_QUERY);
  mq.addEventListener('change', onChange);
  return () => mq.removeEventListener('change', onChange);
}

/** True when the operating system asks for reduced motion. Updates live. */
export function usePrefersReducedMotion(): boolean {
  return useSyncExternalStore(
    subscribeReducedMotion,
    () => window.matchMedia(REDUCED_MOTION_QUERY).matches,
    () => false,
  );
}
