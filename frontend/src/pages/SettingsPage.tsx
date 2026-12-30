import { useState } from 'react';
import type { ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
import { Database, Map as MapIcon, PlayCircle, Trash2 } from 'lucide-react';
import { useVoyage } from '../state/VoyageContext';
import { useToast } from '../state/ToastContext';
import { HISTORY_LIMIT, SAVED_LIMIT, storedBytes } from '../state/voyageStorage';
import { loadSettings, saveSettings } from '../lib/settings';
import type { AppSettings } from '../lib/settings';
import { BASE_LAYERS } from '../components/map/basemaps';
import type { BaseLayerId } from '../components/map/basemaps';
import { replayIntroState } from '../lib/intro';
import { fmtNumber } from '../lib/format';
import { cx } from '../lib/cx';
import { PageHeader } from '../components/layout/PageHeader';
import { Button } from '../components/ui/primitives';

const kb = (b: number | null) => (b === null ? 'unknown size' : `about ${fmtNumber(b / 1024, b < 10240 ? 1 : 0)} KB`);

/** Preferences the frontend actually applies, and the local data it keeps. */
export function SettingsPage() {
  const { history, saved, routesAnalyzed, clearHistory, clearSaved } = useVoyage();
  const { notify } = useToast();
  const navigate = useNavigate();
  const [settings, setSettings] = useState<AppSettings>(loadSettings);

  const update = (next: AppSettings) => {
    if (saveSettings(next)) {
      setSettings(next);
      notify('success', 'Setting saved');
    } else {
      notify('error', 'Setting not saved', 'Browser storage is not available.');
    }
  };

  return (
    <div className="mx-auto max-w-[920px] space-y-8 px-5 pb-8 pt-3 lg:px-10">
      <PageHeader eyebrow="System" title="Settings">
        Preferences and data kept in this browser. VoyageIQ has no accounts; nothing here changes the backend.
      </PageHeader>

      <Group icon={MapIcon} title="Maps">
        <fieldset>
          <legend className="text-sm font-medium text-navy">Default basemap</legend>
          <p className="mt-0.5 text-xs text-mist">The layer every map opens with. Each map&rsquo;s layer menu can still switch it.</p>
          <div className="mt-3 grid gap-2 sm:grid-cols-3">
            {(Object.keys(BASE_LAYERS) as BaseLayerId[]).map((id) => (
              <label
                key={id}
                className={cx(
                  'flex cursor-pointer items-center gap-2.5 rounded-lg border px-3 py-2.5 text-sm transition-colors',
                  settings.defaultBasemap === id ? 'border-navy bg-navy/[0.04] text-navy' : 'border-line text-slateblue hover:border-line-strong',
                )}
              >
                <input
                  type="radio"
                  name="basemap"
                  value={id}
                  checked={settings.defaultBasemap === id}
                  onChange={() => update({ ...settings, defaultBasemap: id })}
                  className="accent-[#19364b]"
                />
                {BASE_LAYERS[id].label}
              </label>
            ))}
          </div>
        </fieldset>
      </Group>

      <Group icon={PlayCircle} title="Intro animation">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm text-slateblue">Play the VoyageIQ intro again on the landing page.</p>
          <Button size="sm" icon={PlayCircle} onClick={() => navigate('/', { state: replayIntroState() })}>
            Replay intro
          </Button>
        </div>
      </Group>

      <Group icon={Database} title="Data in this browser">
        <ul className="divide-y divide-line text-sm">
          <DataRow
            title="Voyage history"
            detail={`${history.length} of ${HISTORY_LIMIT} voyages · ${kb(storedBytes('history'))}`}
            action={
              <ConfirmClear
                disabled={history.length === 0}
                label="Clear history"
                question={`Delete all ${history.length} voyages from the history? Saved routes are kept.`}
                onConfirm={() => {
                  clearHistory();
                  notify('info', 'Voyage history cleared');
                }}
              />
            }
          />
          <DataRow
            title="Saved routes"
            detail={`${saved.length} of ${SAVED_LIMIT} routes · ${kb(storedBytes('saved'))}`}
            action={
              <ConfirmClear
                disabled={saved.length === 0}
                label="Clear saved routes"
                question={`Delete all ${saved.length} saved routes? This cannot be undone.`}
                onConfirm={() => {
                  if (clearSaved()) notify('info', 'Saved routes cleared');
                  else notify('error', 'Saved routes not cleared', 'Browser storage refused the change.');
                }}
              />
            }
          />
          <DataRow title="Voyages calculated (all time)" detail={`${routesAnalyzed} · the counter behind Total voyages; clearing the history does not reset it`} />
        </ul>
      </Group>
    </div>
  );
}

function Group({ icon: Icon, title, children }: { icon: typeof MapIcon; title: string; children: ReactNode }) {
  return (
    <section className="rounded-lg border border-line bg-white" aria-label={title}>
      <h2 className="flex items-center gap-2 border-b border-line px-5 py-3 text-[15px] font-semibold text-navy">
        <Icon className="h-4 w-4 text-sunset-ink" aria-hidden /> {title}
      </h2>
      <div className="px-5 py-4">{children}</div>
    </section>
  );
}

function DataRow({ title, detail, action }: { title: string; detail: string; action?: ReactNode }) {
  return (
    <li className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0 last:pb-0">
      <div className="min-w-0">
        <p className="font-medium text-navy">{title}</p>
        <p className="text-xs text-mist">{detail}</p>
      </div>
      {action}
    </li>
  );
}

/** Two-step clear: the first click asks, the second confirms. */
function ConfirmClear({ label, question, onConfirm, disabled }: { label: string; question: string; onConfirm: () => void; disabled?: boolean }) {
  const [asking, setAsking] = useState(false);
  if (!asking) {
    return (
      <Button size="sm" variant="danger" icon={Trash2} disabled={disabled} onClick={() => setAsking(true)}>
        {label}
      </Button>
    );
  }
  return (
    <div className="flex w-full flex-wrap items-center justify-end gap-2 rounded-lg border border-brick/30 bg-brick/5 p-2.5 sm:w-auto" role="alertdialog" aria-label={label}>
      <p className="text-xs text-brick">{question}</p>
      <Button size="sm" variant="ghost" onClick={() => setAsking(false)} autoFocus>
        Cancel
      </Button>
      <Button
        size="sm"
        variant="danger"
        onClick={() => {
          setAsking(false);
          onConfirm();
        }}
      >
        Confirm
      </Button>
    </div>
  );
}
