/** Traffic-light status shared by the dashboard sections. */
export type StatusLevel = 'ok' | 'warn' | 'fail' | 'idle';

export const STATUS_STYLE: Record<StatusLevel, { dot: string; text: string; chip: string }> = {
  ok: { dot: 'bg-origin', text: 'text-kelp', chip: 'border-kelp/25 bg-kelp/5 text-kelp' },
  warn: { dot: 'bg-choke', text: 'text-amber-ink', chip: 'border-amber-ink/25 bg-amber-ink/5 text-amber-ink' },
  fail: { dot: 'bg-destination', text: 'text-brick', chip: 'border-brick/25 bg-brick/5 text-brick' },
  idle: { dot: 'bg-line-strong', text: 'text-mist', chip: 'border-line-strong bg-white text-mist' },
};
