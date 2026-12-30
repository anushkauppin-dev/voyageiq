import { RefreshCw } from 'lucide-react';
import { useBackendStatus } from '../../state/BackendStatusContext';
import type { ConnectionState } from '../../state/BackendStatusContext';
import { API_BASE_URL } from '../../config';
import { cx } from '../../lib/cx';

const META: Record<ConnectionState, { label: string; dot: string; text: string }> = {
  checking: { label: 'Connecting…', dot: 'bg-choke animate-pulse', text: 'text-amber-ink' },
  online: { label: 'Backend online', dot: 'bg-kelp', text: 'text-kelp' },
  degraded: { label: 'Backend degraded', dot: 'bg-choke', text: 'text-amber-ink' },
  offline: { label: 'Backend offline', dot: 'bg-brick', text: 'text-brick' },
};

export function ConnectionPill({ compact = false }: { compact?: boolean }) {
  const { state, error, lastChecked, refresh } = useBackendStatus();
  const m = META[state];
  const title = [
    `API: ${API_BASE_URL}`,
    lastChecked ? `Last checked ${lastChecked.toLocaleTimeString()}` : null,
    error,
  ]
    .filter(Boolean)
    .join('\n');
  return (
    <button
      type="button"
      onClick={refresh}
      title={`${title}\nClick to re-check`}
      className="group flex items-center gap-2 rounded-full border border-line bg-white px-3 py-1.5 text-xs transition-colors hover:border-line-strong"
    >
      <span className={cx('h-2 w-2 rounded-full', m.dot)} aria-hidden />
      <span className={cx('whitespace-nowrap font-medium', m.text, compact && 'sr-only')}>{m.label}</span>
      <RefreshCw className="h-3 w-3 text-mist group-hover:text-slateblue" aria-hidden />
    </button>
  );
}
