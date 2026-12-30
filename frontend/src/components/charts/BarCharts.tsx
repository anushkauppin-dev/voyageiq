import { useState } from 'react';
import { cx } from '../../lib/cx';

/**
 * Small single-series charts built from plain HTML (no chart library).
 * One colour per chart, so no legend: the card title says what is plotted.
 * Bars are at most 14–22 px thick, square at the baseline with a 4 px rounded
 * data end. Every bar is a focusable hit target with a tooltip; the same
 * values are always available in a table elsewhere on the page.
 */

export interface BarDatum {
  id: string;
  label: string;
  value: number;
  /** Text at the bar's tip (one number). */
  valueLabel: string;
  /** Extra lines for the tooltip. */
  tooltip?: string[];
}

const BAR = 'bg-slateblue';
const BAR_HOVER = 'bg-navy';

/** Horizontal bars, one per item, longest scale = largest value. */
export function HBarChart({ data, ariaLabel, onSelect }: { data: BarDatum[]; ariaLabel: string; onSelect?: (id: string) => void }) {
  const [hover, setHover] = useState<string | null>(null);
  const max = Math.max(...data.map((d) => d.value), 0);
  if (data.length === 0 || max <= 0) return null;

  return (
    <ul className="space-y-1.5" aria-label={ariaLabel}>
      {data.map((d) => {
        const pct = Math.max(1.5, (d.value / max) * 100);
        const on = hover === d.id;
        const tip = [d.label, d.valueLabel, ...(d.tooltip ?? [])].join(' · ');
        return (
          <li key={d.id} className="grid grid-cols-[minmax(0,9.5rem)_minmax(0,1fr)] items-center gap-3 sm:grid-cols-[minmax(0,12rem)_minmax(0,1fr)]">
            <span className="truncate text-xs text-slateblue" title={d.label}>
              {d.label}
            </span>
            <button
              type="button"
              onClick={onSelect ? () => onSelect(d.id) : undefined}
              onPointerEnter={() => setHover(d.id)}
              onPointerLeave={() => setHover((h) => (h === d.id ? null : h))}
              onFocus={() => setHover(d.id)}
              onBlur={() => setHover((h) => (h === d.id ? null : h))}
              aria-label={tip}
              className={cx('relative flex h-6 min-w-0 items-center gap-2 text-left', onSelect ? 'cursor-pointer' : 'cursor-default')}
            >
              <span className={cx('h-3.5 shrink-0 rounded-r-[4px] transition-colors', on ? BAR_HOVER : BAR)} style={{ width: `calc((100% - 5.5rem) * ${pct / 100})` }} />
              <span className="whitespace-nowrap font-mono text-[11px] tabular-nums text-navy">{d.valueLabel}</span>
              {on && <Tooltip lines={[d.label, d.valueLabel, ...(d.tooltip ?? [])]} />}
            </button>
          </li>
        );
      })}
    </ul>
  );
}

export interface ColumnDatum {
  id: string;
  /** Axis label (shown for the first and last column only). */
  label: string;
  value: number;
  tooltip: string[];
}

/** Vertical columns along a time axis (e.g. voyages per day). Integer counts. */
export function ColumnChart({ data, ariaLabel, height = 120 }: { data: ColumnDatum[]; ariaLabel: string; height?: number }) {
  const [hover, setHover] = useState<string | null>(null);
  if (data.length === 0) return null;
  const max = Math.max(1, ...data.map((d) => d.value));
  const ticks = max <= 4 ? Array.from({ length: max + 1 }, (_, i) => i) : [0, Math.round(max / 2), max];

  return (
    <div aria-label={ariaLabel} role="group">
      <div className="flex gap-2">
        {/* y-axis ticks */}
        <div className="relative w-5 shrink-0 font-mono text-[10px] tabular-nums text-mist" style={{ height }}>
          {ticks.map((t) => (
            <span key={t} className="absolute right-0 -translate-y-1/2" style={{ top: `${(1 - t / max) * 100}%` }}>
              {t}
            </span>
          ))}
        </div>
        <div className="relative min-w-0 flex-1" style={{ height }}>
          {ticks.map((t) => (
            <div key={t} className="absolute inset-x-0 border-t border-line" style={{ top: `${(1 - t / max) * 100}%` }} aria-hidden />
          ))}
          <div className="absolute inset-0 flex items-end gap-[2px]">
            {data.map((d) => {
              const on = hover === d.id;
              return (
                <button
                  key={d.id}
                  type="button"
                  onPointerEnter={() => setHover(d.id)}
                  onPointerLeave={() => setHover((h) => (h === d.id ? null : h))}
                  onFocus={() => setHover(d.id)}
                  onBlur={() => setHover((h) => (h === d.id ? null : h))}
                  aria-label={d.tooltip.join(' · ')}
                  className="relative flex h-full min-w-0 flex-1 cursor-default items-end justify-center"
                >
                  {d.value > 0 && (
                    <span
                      className={cx('w-full max-w-[22px] rounded-t-[4px] transition-colors', on ? BAR_HOVER : BAR)}
                      style={{ height: `${(d.value / max) * 100}%` }}
                    />
                  )}
                  {on && <Tooltip lines={d.tooltip} />}
                </button>
              );
            })}
          </div>
        </div>
      </div>
      <div className="ml-7 mt-1.5 flex justify-between font-mono text-[10px] text-mist">
        <span>{data[0].label}</span>
        {data.length > 1 && <span>{data[data.length - 1].label}</span>}
      </div>
    </div>
  );
}

function Tooltip({ lines }: { lines: string[] }) {
  return (
    <span
      role="tooltip"
      className="pointer-events-none absolute bottom-full left-1/2 z-20 mb-1.5 w-max max-w-[240px] -translate-x-1/2 rounded-md border border-line-strong bg-white px-2.5 py-1.5 text-left text-[11px] leading-snug text-navy shadow-lg shadow-navy/10"
    >
      <span className="block font-semibold">{lines[0]}</span>
      {lines.slice(1).map((l) => (
        <span key={l} className="block text-slateblue">
          {l}
        </span>
      ))}
    </span>
  );
}
