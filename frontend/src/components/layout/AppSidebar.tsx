import { NavLink, useNavigate } from 'react-router-dom';
import { ChevronRight, ExternalLink, House } from 'lucide-react';
import { homeFromAppState } from '../../lib/intro';
import { ConnectionPill } from './ConnectionStatus';
import { APP_NAV } from './appNavigation';
import type { AppNavItem } from './appNavigation';
import { BACKEND_DOCS_URL } from '../../config';
import { useVoyage } from '../../state/VoyageContext';
import { cx } from '../../lib/cx';
import logoUrl from '../../assets/voyageiq-logo.jpg';

export const SIDEBAR_ID = 'viq-app-sidebar';

/** Shared 300 ms ease-in-out used by the sidebar and the content beside it. */
const EASE = 'duration-300 ease-in-out motion-reduce:transition-none';

function LogoTile() {
  return (
    <span className="grid h-9 w-9 shrink-0 place-items-center rounded-md bg-logo-cream ring-1 ring-navy/10">
      <img src={logoUrl} alt="" width={32} height={32} className="h-8 w-8" />
    </span>
  );
}

function Wordmark({ tone, className }: { tone: 'light' | 'dark'; className?: string }) {
  return (
    <span className={cx('leading-tight', className)}>
      <span className={cx('block font-serif text-[17px] font-semibold', tone === 'dark' ? 'text-sail' : 'text-navy')}>VoyageIQ</span>
      <span className={cx('block whitespace-nowrap text-[9px] font-medium uppercase', tone === 'dark' ? 'tracking-[0.1em] text-sail/60' : 'tracking-[0.18em] text-mist')}>
        Maritime route planning
      </span>
    </span>
  );
}

function VoyageDot({ item, className }: { item: AppNavItem; className?: string }) {
  const { current } = useVoyage();
  if (item.to !== '/voyage' || !current) return null;
  return <span className={cx('h-1.5 w-1.5 shrink-0 rounded-full bg-sunset', className)} aria-label="voyage available" />;
}

interface ToggleProps {
  open: boolean;
  onToggle: () => void;
}

/**
 * Left column of the application layout. It takes part in the flex layout
 * (no overlay): its width animates between 0 and its full width, and the
 * content column beside it shrinks or grows to fill what is left.
 *   - lg and up: 256 px panel with labels.
 *   - below lg: a compact 76 px icon-only rail (each icon has a tooltip and
 *     an accessible label), so the content keeps most of a phone screen.
 * The section list scrolls when the screen is too short for all nine items;
 * "Back to Home" stays pinned at the bottom. The backend status lives in the
 * header row (AppTopBar), not in the sidebar.
 * The inner panel has a fixed width, so it slides rather than squashing.
 */
export function AppSidebar({ open, onToggle, onClose }: ToggleProps & { onClose: () => void }) {
  const navigate = useNavigate();
  // A normal history entry (back/forward work); the state tells the landing page not to play the intro.
  const goHome = () => {
    onClose();
    navigate('/', { state: homeFromAppState() });
  };

  return (
    <aside
      id={SIDEBAR_ID}
      aria-label="Application navigation"
      inert={!open}
      className={cx('h-full shrink-0 overflow-hidden bg-navy transition-[width]', EASE, open ? 'w-[76px] lg:w-64' : 'w-0')}
    >
      <div
        className={cx('flex h-full w-[76px] flex-col text-sail transition-transform lg:w-64', EASE, open ? 'translate-x-0' : '-translate-x-full')}
      >
        {/* Branding: clicking it again closes the sidebar. */}
        <button
          type="button"
          onClick={onToggle}
          aria-expanded={open}
          aria-controls={SIDEBAR_ID}
          title="Close navigation"
          className="group flex h-14 shrink-0 items-center justify-center gap-2.5 border-b border-sail/10 px-3 text-left outline-offset-[-3px] lg:justify-start lg:px-5"
        >
          <LogoTile />
          <Wordmark tone="dark" className="hidden lg:block" />
          <span className="sr-only">Close navigation</span>
        </button>

        <nav className="flex min-h-0 flex-1 flex-col gap-1 overflow-y-auto overflow-x-hidden px-2 pb-3 pt-4 lg:px-3" aria-label="Main">
          <p className="hidden px-3 pb-2 text-[9px] font-semibold uppercase tracking-[0.22em] text-sail/45 lg:block">Navigate</p>
          {APP_NAV.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              title={item.label}
              className={({ isActive }) =>
                cx(
                  'group relative flex shrink-0 items-center justify-center rounded-md py-2.5 text-sm font-medium transition-colors duration-150',
                  'lg:justify-start lg:gap-3 lg:pl-4 lg:pr-3',
                  'before:absolute before:inset-y-2 before:left-0 before:w-[3px] before:rounded-full',
                  isActive ? 'bg-sail/10 text-sail before:bg-sunset' : 'text-sail/75 before:bg-transparent hover:bg-sail/[0.06] hover:text-sail',
                )
              }
            >
              {({ isActive }) => (
                <>
                  <item.icon
                    className={cx('h-[18px] w-[18px] shrink-0 transition-colors', isActive ? 'text-sunset' : 'text-sail/60 group-hover:text-sail')}
                    strokeWidth={1.75}
                    aria-hidden
                  />
                  <span className="sr-only whitespace-nowrap lg:not-sr-only lg:flex-1">{item.label}</span>
                  <VoyageDot item={item} className="absolute right-2 top-2 lg:static" />
                </>
              )}
            </NavLink>
          ))}
        </nav>

        {/* Back to the public landing page, set apart from the application sections. */}
        <div className="shrink-0 px-2 lg:px-3">
          <div className="mx-2 border-t border-sail/15 lg:mx-3" aria-hidden />
          <button
            type="button"
            onClick={goHome}
            title="Back to Home"
            className={cx(
              'group mt-1 flex w-full items-center justify-center rounded-md py-2.5 text-sm font-medium text-sail/75 transition-colors duration-150',
              'hover:bg-sail/[0.06] hover:text-sail lg:justify-start lg:gap-3 lg:pl-4 lg:pr-3',
            )}
          >
            <House className="h-[18px] w-[18px] shrink-0 text-sail/60 transition-colors group-hover:text-sunset" strokeWidth={1.75} aria-hidden />
            <span className="sr-only whitespace-nowrap lg:not-sr-only">Back to Home</span>
          </button>
        </div>

        <div className="mt-2 hidden shrink-0 border-t border-sail/10 px-5 py-3 lg:block">
          <a
            href={BACKEND_DOCS_URL}
            target="_blank"
            rel="noreferrer"
            className="flex w-fit items-center gap-1.5 text-xs text-sail/65 transition-colors hover:text-sail"
          >
            API docs <ExternalLink className="h-3 w-3" aria-hidden />
          </a>
        </div>
      </div>
    </aside>
  );
}

/**
 * Header row at the top of the content column, the same height and padding
 * whether the sidebar is open or closed. The backend status always sits on the
 * right. The VoyageIQ branding that opens the sidebar is shown on the left only
 * while the sidebar is closed (when open, the branding is in the sidebar).
 * It has no divider on scrolling pages, so it reads as the top of the page
 * rather than a separate band; full-height pages (the planner) keep a hairline.
 */
export function AppTopBar({ open, onToggle, divider = false }: ToggleProps & { divider?: boolean }) {
  const { isPlanning } = useVoyage();
  return (
    <header className={cx('flex h-12 shrink-0 items-center gap-3 bg-white px-3 lg:px-5', divider ? 'border-b border-line' : '')}>
      <div
        inert={open}
        aria-hidden={open}
        className={cx('overflow-hidden transition-[max-width,opacity]', EASE, open ? 'max-w-0 opacity-0' : 'max-w-[320px] opacity-100')}
      >
        <button
          type="button"
          onClick={onToggle}
          aria-expanded={open}
          aria-controls={SIDEBAR_ID}
          tabIndex={open ? -1 : 0}
          title="Open navigation"
          className="group flex items-center gap-2.5 rounded-md py-1 pr-2 text-left outline-offset-2"
        >
          <LogoTile />
          <Wordmark tone="light" className="hidden sm:block" />
          <ChevronRight className="h-4 w-4 text-mist transition-colors group-hover:text-navy" aria-hidden />
          <span className="sr-only">Open navigation</span>
        </button>
      </div>

      <div className="ml-auto flex items-center gap-3">
        {isPlanning && <span className="hidden text-xs text-sunset-ink sm:inline">Computing route…</span>}
        <ConnectionPill />
      </div>
    </header>
  );
}
