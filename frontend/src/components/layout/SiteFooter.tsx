import { Link, useNavigate } from 'react-router-dom';
import { ExternalLink, RotateCcw } from 'lucide-react';
import { BACKEND_DOCS_URL } from '../../config';
import { replayIntroState } from '../../lib/intro';
import { LogoLink } from './GlobalNavigation';

const LINKS = [
  { to: '/', label: 'Home' },
  { to: '/dashboard', label: 'Dashboard' },
  { to: '/plan', label: 'Route Planner' },
  { to: '/voyage', label: 'Voyage Analysis' },
];

/** Navy site footer used on the landing page and the scrolling application pages. */
export function SiteFooter() {
  const navigate = useNavigate();

  return (
    <footer className="bg-navy text-white">
      <div className="mx-auto flex max-w-[1400px] flex-col gap-8 px-6 py-10 lg:flex-row lg:items-start lg:justify-between lg:px-10">
        <div className="max-w-sm space-y-3">
          <LogoLink size={44} caption={false} />
          <p className="font-serif text-lg font-semibold">Navigate smarter.</p>
          <p className="text-sm leading-relaxed text-white/75">
            Maritime route planning with navigable sea routes and transparent voyage-time estimates.
          </p>
        </div>

        <nav aria-label="Footer" className="grid grid-cols-2 gap-x-10 gap-y-2 text-sm sm:grid-cols-3">
          {LINKS.map((l) => (
            <Link key={l.to} to={l.to} className="text-white/85 transition-colors hover:text-sunset">
              {l.label}
            </Link>
          ))}
          <button
            type="button"
            onClick={() => navigate('/', { state: replayIntroState() })}
            className="inline-flex items-center gap-1.5 text-left text-white/85 transition-colors hover:text-sunset"
          >
            <RotateCcw className="h-3.5 w-3.5" aria-hidden /> Replay intro
          </button>
          <a href={BACKEND_DOCS_URL} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 text-white/85 hover:text-sunset">
            API docs <ExternalLink className="h-3 w-3" aria-hidden />
          </a>
        </nav>
      </div>
      <div className="border-t border-white/15">
        <p className="mx-auto max-w-[1400px] px-6 py-4 text-xs leading-relaxed text-white/70 lg:px-10">
          A planning aid, not a navigation system. Routes use OpenStreetMap water polygons; ports come from the World Port Index (NGA)
          and OpenStreetMap; map tiles © Esri.
        </p>
      </div>
    </footer>
  );
}
