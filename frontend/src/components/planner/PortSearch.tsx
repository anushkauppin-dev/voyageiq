import { useEffect, useId, useRef, useState } from 'react';
import type { KeyboardEvent } from 'react';
import { Anchor, Loader2, MapPin, Search, X } from 'lucide-react';
import { cx } from '../../lib/cx';
import { PORTS } from '../../data/presets';
import { PLACE_SEARCH_DEBOUNCE_MS, PLACE_SEARCH_URL } from '../../config';
import { loadPortIndex, mergeResults, searchPhoton, searchPortIndex } from '../../services/portSearch';
import type { PlaceResult } from '../../services/portSearch';

interface Props {
  kind: 'origin' | 'destination';
  onSelect: (place: PlaceResult) => void;
  disabled?: boolean;
}

/** The curated harbour-approach shortcuts, shown before the user types. */
const SUGGESTED: PlaceResult[] = PORTS.map((p) => ({
  id: `preset:${p.name}`,
  name: p.name,
  detail: p.country,
  country: p.country,
  lat: p.lat,
  lon: p.lon,
  source: 'port',
  kind: 'Suggested approach',
}));

const MIN_LOCAL = 2;
const MIN_REMOTE = 3;

type RemoteState = 'idle' | 'loading' | 'done' | 'error' | 'off';

/**
 * Type-ahead search over seaports and coastal maritime facilities. Results are
 * only applied when the user picks one; free text is never submitted.
 */
export function PortSearch({ kind, onSelect, disabled }: Props) {
  const listId = useId();
  const [query, setQuery] = useState('');
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  // Async results are stored with the query they answer; anything for an older
  // query is ignored during render, so no state has to be reset in effects.
  const [localRes, setLocalRes] = useState<{ q: string; items: PlaceResult[]; failed: boolean }>({ q: '', items: [], failed: false });
  const [osmRes, setOsmRes] = useState<{ q: string; items: PlaceResult[]; failed: boolean }>({ q: '', items: [], failed: false });
  const rootRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const trimmed = query.trim();
  const showSuggested = trimmed.length < MIN_LOCAL;
  const localCurrent = !showSuggested && localRes.q === trimmed;
  const local = localCurrent ? localRes.items : [];
  const indexState: 'idle' | 'loading' | 'ready' | 'error' = showSuggested ? 'idle' : !localCurrent ? 'loading' : localRes.failed ? 'error' : 'ready';

  const remoteActive = !!PLACE_SEARCH_URL && trimmed.length >= MIN_REMOTE;
  const osmCurrent = remoteActive && osmRes.q === trimmed;
  const osm = osmCurrent && !osmRes.failed ? osmRes.items : [];
  const remote: RemoteState = !PLACE_SEARCH_URL ? 'off' : !remoteActive ? 'idle' : !osmCurrent ? 'loading' : osmRes.failed ? 'error' : 'done';

  const results = showSuggested ? SUGGESTED : mergeResults(local, osm);
  const activeIdx = Math.min(active, Math.max(results.length - 1, 0));

  // Local port index search: immediate once the index is loaded.
  useEffect(() => {
    if (trimmed.length < MIN_LOCAL) return;
    let cancelled = false;
    loadPortIndex()
      .then((index) => {
        if (!cancelled) setLocalRes({ q: trimmed, items: searchPortIndex(index, trimmed), failed: false });
      })
      .catch(() => {
        if (!cancelled) setLocalRes({ q: trimmed, items: [], failed: true });
      });
    return () => {
      cancelled = true;
    };
  }, [trimmed]);

  // Live OSM search: debounced; the previous request is aborted on each keystroke.
  useEffect(() => {
    if (!PLACE_SEARCH_URL || trimmed.length < MIN_REMOTE) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      loadPortIndex()
        .then((index) => searchPhoton(index, trimmed, controller.signal))
        .then((items) => {
          if (!controller.signal.aborted) setOsmRes({ q: trimmed, items, failed: false });
        })
        .catch(() => {
          if (!controller.signal.aborted) setOsmRes({ q: trimmed, items: [], failed: true });
        });
    }, PLACE_SEARCH_DEBOUNCE_MS);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [trimmed]);

  // Close when clicking outside.
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', onDown);
    return () => document.removeEventListener('mousedown', onDown);
  }, [open]);

  const choose = (p: PlaceResult) => {
    onSelect(p);
    setQuery('');
    setOpen(false);
    inputRef.current?.blur();
  };

  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setOpen(true);
      setActive(Math.min(activeIdx + 1, Math.max(results.length - 1, 0)));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActive(Math.max(activeIdx - 1, 0));
    } else if (e.key === 'Enter') {
      // Never submit the planner form from here: only a picked result counts.
      e.preventDefault();
      if (open && results[activeIdx]) choose(results[activeIdx]);
    } else if (e.key === 'Escape') {
      setOpen(false);
    }
  };

  const searching = !showSuggested && (indexState === 'loading' || remote === 'loading');
  const settled = !showSuggested && indexState !== 'loading' && remote !== 'loading';
  const label = kind === 'origin' ? 'origin' : 'destination';

  return (
    <div ref={rootRef} className="relative">
      <div className="relative">
        <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-mist" aria-hidden />
        <input
          ref={inputRef}
          type="text"
          role="combobox"
          aria-expanded={open}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={open && results[activeIdx] ? `${listId}-${activeIdx}` : undefined}
          aria-label={`Search a seaport or harbour for the ${label}`}
          placeholder="Search seaport or harbour…"
          autoComplete="off"
          spellCheck={false}
          disabled={disabled}
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setActive(0);
            setOpen(true);
          }}
          onFocus={() => setOpen(true)}
          onKeyDown={onKeyDown}
          className="h-9 w-full rounded-lg border border-line-input bg-white pl-8 pr-8 text-sm text-navy placeholder:text-mist transition-colors focus:border-navy focus:outline-none focus:ring-2 focus:ring-sunset/50 disabled:opacity-60"
        />
        {searching ? (
          <Loader2 className="absolute right-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 animate-spin text-sunset-ink" aria-label="Searching" />
        ) : query ? (
          <button
            type="button"
            onClick={() => {
              setQuery('');
              inputRef.current?.focus();
            }}
            className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-0.5 text-mist hover:text-navy"
            aria-label="Clear search"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        ) : null}
      </div>

      {open && !disabled && (
        <div className="absolute left-0 right-0 top-full z-[1200] mt-1 overflow-hidden rounded-lg border border-line-strong bg-white shadow-xl shadow-navy/10">
          {showSuggested && (
            <p className="border-b border-line px-3 py-1.5 text-[10px] uppercase tracking-wider text-mist">
              Suggested · type 2+ letters to search worldwide
            </p>
          )}
          <ul id={listId} role="listbox" aria-label={`${label} search results`} className="max-h-72 overflow-y-auto py-1">
            {results.map((p, i) => (
              <li
                key={p.id}
                id={`${listId}-${i}`}
                role="option"
                aria-selected={i === activeIdx}
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => choose(p)}
                onMouseEnter={() => setActive(i)}
                className={cx('flex cursor-pointer items-start gap-2.5 px-3 py-1.5', i === activeIdx ? 'bg-sunset/20' : 'hover:bg-navy/5')}
              >
                {p.source === 'osm' ? (
                  <MapPin className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-ink" aria-hidden />
                ) : (
                  <Anchor className="mt-0.5 h-3.5 w-3.5 shrink-0 text-sunset-ink" aria-hidden />
                )}
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm text-navy">{p.name}</span>
                  <span className="block truncate text-[11px] text-mist">
                    {p.detail}
                    {p.locode && <span className="ml-1.5 font-mono text-mist">{p.locode}</span>}
                  </span>
                </span>
                <span className="shrink-0 text-right">
                  <span className="block text-[10px] text-mist">{p.kind}</span>
                  <span className="block font-mono text-[10px] tabular-nums text-mist">
                    {p.lat.toFixed(3)}, {p.lon.toFixed(3)}
                  </span>
                </span>
              </li>
            ))}
          </ul>

          {!showSuggested && (
            <div className="space-y-0.5 border-t border-line px-3 py-1.5 text-[11px]">
              {searching && results.length === 0 && <p className="text-mist">Searching ports…</p>}
              {settled && results.length === 0 && indexState !== 'error' && (
                <p className="text-mist">No seaports or harbours match “{trimmed}”. Try the port's city name, or pick the point on the map.</p>
              )}
              {indexState === 'error' && <p className="text-brick">Could not load the port index. Reload the page or enter coordinates manually.</p>}
              {remote === 'error' && (
                <p className="text-amber-ink">Live OpenStreetMap search is unavailable; showing World Port Index ports only.</p>
              )}
              {remote === 'idle' && trimmed.length < MIN_REMOTE && PLACE_SEARCH_URL && (
                <p className="text-mist">Type 3+ letters to include terminals and harbours from OpenStreetMap.</p>
              )}
              <p className="text-[10px] text-mist">
                Ports: World Port Index (NGA)
                {PLACE_SEARCH_URL && (
                  <>
                    {' '}
                    · Terminals: ©{' '}
                    <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer" className="underline hover:text-slateblue">
                      OpenStreetMap
                    </a>{' '}
                    contributors via{' '}
                    <a href="https://photon.komoot.io" target="_blank" rel="noreferrer" className="underline hover:text-slateblue">
                      Photon
                    </a>
                  </>
                )}
              </p>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
