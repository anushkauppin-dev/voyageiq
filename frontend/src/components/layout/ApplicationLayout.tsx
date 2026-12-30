import { useCallback, useEffect, useRef, useState } from 'react';
import { Outlet, useLocation } from 'react-router-dom';
import { AppSidebar, AppTopBar } from './AppSidebar';
import { SiteFooter } from './SiteFooter';

/** Pages that fill the viewport themselves (no page scroll, so no footer). */
const FULL_HEIGHT_ROUTES = new Set(['/plan']);
/** Application views kept free of the site footer (it belongs to the public pages). */
const NO_FOOTER_ROUTES = new Set(['/dashboard', '/voyage', '/history', '/saved', '/environment', '/settings', '/help']);

/** Remember the sidebar state for the browser session (survives a reload). */
const SIDEBAR_KEY = 'voyageiq.sidebarOpen';
function loadSidebarOpen(): boolean {
  try {
    return sessionStorage.getItem(SIDEBAR_KEY) === '1';
  } catch {
    return false;
  }
}

/**
 * Shared layout for the application sections: a flex row of
 * [sidebar column | content column]. The sidebar is part of the layout, not an
 * overlay: opening it narrows the content column, closing it gives the full
 * width back, both animated together over 300 ms. The open/closed state lives
 * here, and this layout stays mounted while moving between sections, so
 * navigation never closes it; only the VoyageIQ branding toggles it.
 */
export function ApplicationLayout() {
  const { pathname } = useLocation();
  const mainRef = useRef<HTMLElement>(null);
  const [sidebarOpen, setSidebarOpen] = useState(loadSidebarOpen);

  const toggleSidebar = useCallback(() => {
    setSidebarOpen((open) => {
      try {
        sessionStorage.setItem(SIDEBAR_KEY, open ? '0' : '1');
      } catch {
        /* storage unavailable */
      }
      return !open;
    });
  }, []);

  const closeSidebar = useCallback(() => {
    setSidebarOpen(false);
    try {
      sessionStorage.setItem(SIDEBAR_KEY, '0');
    } catch {
      /* storage unavailable */
    }
  }, []);

  // Start each page at the top; <main> is the scroll container.
  useEffect(() => {
    mainRef.current?.scrollTo({ top: 0 });
  }, [pathname]);

  const plain = FULL_HEIGHT_ROUTES.has(pathname) || NO_FOOTER_ROUTES.has(pathname);

  return (
    <div className="flex h-full overflow-hidden">
      <AppSidebar open={sidebarOpen} onToggle={toggleSidebar} onClose={closeSidebar} />
      <div className="flex min-w-0 flex-1 flex-col">
        <AppTopBar open={sidebarOpen} onToggle={toggleSidebar} divider={FULL_HEIGHT_ROUTES.has(pathname)} />
        <main ref={mainRef} className="min-h-0 flex-1 overflow-y-auto overflow-x-hidden">
          {plain ? (
            <Outlet />
          ) : (
            <div className="flex min-h-full flex-col">
              <div className="flex-1">
                <Outlet />
              </div>
              <SiteFooter />
            </div>
          )}
        </main>
      </div>
    </div>
  );
}
