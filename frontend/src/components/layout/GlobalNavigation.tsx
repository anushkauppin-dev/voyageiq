import { Link } from 'react-router-dom';
import type { ReactNode } from 'react';
import { cx } from '../../lib/cx';
import logoUrl from '../../assets/voyageiq-logo.jpg';

/** The official logo on its cream tile (the file has a cream background). Links to the landing page. */
export function LogoLink({ size = 48, caption = true }: { size?: number; caption?: boolean }) {
  return (
    <Link to="/" className="flex items-center gap-2" aria-label="VoyageIQ home">
      <LogoMark size={size} />
      {caption && <LogoCaption />}
    </Link>
  );
}

function LogoMark({ size }: { size: number }) {
  return (
    <span className="grid shrink-0 place-items-center rounded-lg bg-logo-cream ring-1 ring-navy/10" style={{ width: size + 4, height: size + 4 }}>
      <img src={logoUrl} alt="VoyageIQ — Navigate Smarter" width={size} height={size} style={{ width: size, height: size }} />
    </span>
  );
}

function LogoCaption() {
  return (
    <span className="hidden text-[10px] font-medium uppercase tracking-[0.16em] text-mist sm:block">
      Maritime Route
      <br />
      Planning
    </span>
  );
}

/** Brand name beside the logo in the landing header. */
function BrandName() {
  return (
    <span className="leading-tight">
      <span className="block font-serif text-[19px] font-semibold text-navy">VoyageIQ</span>
      <span className="hidden whitespace-nowrap text-[9px] font-medium uppercase tracking-[0.18em] text-mist sm:block">
        Maritime route planning
      </span>
    </span>
  );
}

/**
 * Header of the public landing page: logo and brand name on the left, one
 * call to action (`action`) on the right. The application sections are
 * reached through "Plan your voyage" and navigated with the application
 * sidebar (see AppSidebar), never from this page. Slightly translucent so the
 * chart behind it shows through.
 */
export function LandingHeader({ className, onLogoClick, action }: { className?: string; onLogoClick?: () => void; action?: ReactNode }) {
  return (
    <header className={cx('z-30 shrink-0 border-b border-white/60 bg-white/55 backdrop-blur-md', className)}>
      <div className="flex h-16 items-center justify-between gap-4 px-4 sm:px-6 lg:px-10">
        {onLogoClick ? (
          // On the landing page the logo replays the intro instead of linking to the page already shown.
          <button
            type="button"
            onClick={onLogoClick}
            className="flex items-center gap-2.5 rounded-lg text-left outline-offset-4"
            aria-label="Replay the VoyageIQ intro"
            title="Replay intro"
          >
            <LogoMark size={40} />
            <BrandName />
          </button>
        ) : (
          <Link to="/" className="flex items-center gap-2.5" aria-label="VoyageIQ home">
            <LogoMark size={40} />
            <BrandName />
          </Link>
        )}
        {action}
      </div>
    </header>
  );
}
