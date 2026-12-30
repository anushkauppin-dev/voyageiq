import { HashRouter, Route, Routes } from 'react-router-dom';
import { ApplicationLayout } from './components/layout/ApplicationLayout';
import { BackendStatusProvider } from './state/BackendStatusContext';
import { ToastProvider } from './state/ToastContext';
import { VoyageProvider } from './state/VoyageContext';
import { DashboardPage } from './pages/DashboardPage';
import { PlannerPage } from './pages/PlannerPage';
import { VoyagePage } from './pages/VoyagePage';
import { HistoryPage } from './pages/HistoryPage';
import { SavedRoutesPage } from './pages/SavedRoutesPage';
import { EnvironmentPage } from './pages/EnvironmentPage';
import { SettingsPage } from './pages/SettingsPage';
import { HelpPage } from './pages/HelpPage';
import { NotFoundPage } from './pages/NotFoundPage';
import { LandingPage } from './pages/LandingPage';
import { VoyageReportPage } from './pages/VoyageReportPage';

/**
 * HashRouter keeps client-side routes working both on the Vite dev server and
 * when FastAPI serves the built app at /ui (it has no SPA fallback route):
 * /ui#/ is the landing page, /ui#/dashboard the dashboard, and so on.
 *
 * The landing page sits outside the application shell (its own header,
 * full-bleed hero and intro); every other page uses ApplicationLayout (sidebar + main content).
 */
export default function App() {
  return (
    <ToastProvider>
      <BackendStatusProvider>
        <VoyageProvider>
          <HashRouter>
            <Routes>
              <Route index element={<LandingPage />} />
              {/* Print layout for the Captain's Voyage Report: outside the app layout (no sidebar or header). */}
              <Route path="report/:id" element={<VoyageReportPage />} />
              <Route element={<ApplicationLayout />}>
                <Route path="dashboard" element={<DashboardPage />} />
                <Route path="plan" element={<PlannerPage />} />
                <Route path="voyage" element={<VoyagePage />} />
                <Route path="history" element={<HistoryPage />} />
                <Route path="saved" element={<SavedRoutesPage />} />
                <Route path="environment" element={<EnvironmentPage />} />
                <Route path="settings" element={<SettingsPage />} />
                <Route path="help" element={<HelpPage />} />
                <Route path="*" element={<NotFoundPage />} />
              </Route>
            </Routes>
          </HashRouter>
        </VoyageProvider>
      </BackendStatusProvider>
    </ToastProvider>
  );
}
