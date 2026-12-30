import { Bookmark, BookmarkCheck } from 'lucide-react';
import { useVoyage } from '../../state/VoyageContext';
import type { SaveRouteResult } from '../../state/VoyageContext';
import { useToast } from '../../state/ToastContext';
import { SAVED_LIMIT } from '../../state/voyageStorage';
import { Button } from '../ui/primitives';
import { cx } from '../../lib/cx';

const FAILURE: Partial<Record<SaveRouteResult, [string, string]>> = {
  not_found: ['Route not saved', 'This voyage is no longer in the recent history, so it cannot be bookmarked.'],
  limit: ['Saved routes are full', `Up to ${SAVED_LIMIT} routes can be saved. Remove one on the Saved Routes page first.`],
  storage_full: ['Browser storage is full', 'The route was not saved. Remove saved routes or clear the voyage history in Settings.'],
  storage_unavailable: ['Browser storage unavailable', 'The route was not saved: this browser is not allowing VoyageIQ to store data.'],
};

/**
 * Bookmark toggle for a voyage. Saving copies the voyage into Saved Routes,
 * where it stays when newer voyages push it out of the 12-entry history.
 */
export function SaveRouteButton({ id, compact = false, className }: { id: string; compact?: boolean; className?: string }) {
  const { isSaved, saveRoute, removeSaved } = useVoyage();
  const { notify } = useToast();
  const saved = isSaved(id);

  const toggle = () => {
    if (saved) {
      if (removeSaved(id)) notify('info', 'Removed from Saved Routes');
      else notify('error', 'Could not update Saved Routes', 'Browser storage refused the change.');
      return;
    }
    const res = saveRoute(id);
    if (res === 'saved' || res === 'already_saved') notify('success', 'Route saved', 'It stays in Saved Routes even when it leaves the recent history.');
    else {
      const [title, message] = FAILURE[res] ?? ['Route not saved', undefined];
      notify('error', title, message);
    }
  };

  const label = saved ? 'Saved' : 'Save route';
  if (compact) {
    return (
      <button
        type="button"
        onClick={toggle}
        aria-pressed={saved}
        aria-label={saved ? 'Remove from Saved Routes' : 'Save route'}
        title={saved ? 'Remove from Saved Routes' : 'Save route'}
        className={cx(
          'grid h-8 w-8 place-items-center rounded-md transition-colors hover:bg-navy/5',
          saved ? 'text-sunset-ink' : 'text-mist hover:text-navy',
          className,
        )}
      >
        {saved ? <BookmarkCheck className="h-4 w-4" aria-hidden /> : <Bookmark className="h-4 w-4" aria-hidden />}
      </button>
    );
  }
  return (
    <Button size="sm" icon={saved ? BookmarkCheck : Bookmark} onClick={toggle} aria-pressed={saved} className={className} title={saved ? 'Remove from Saved Routes' : undefined}>
      {label}
    </Button>
  );
}
