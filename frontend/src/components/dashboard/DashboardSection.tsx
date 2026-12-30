import type { ReactNode } from 'react';
import { cx } from '../../lib/cx';

/** A titled dashboard section: small-caps eyebrow, serif title, hairline rule. */
export function DashboardSection({
  eyebrow,
  title,
  aside,
  children,
  className,
}: {
  eyebrow: string;
  title: string;
  aside?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={cx('min-w-0', className)} aria-label={title}>
      <header className="flex flex-wrap items-end justify-between gap-x-4 gap-y-1 border-b border-navy/15 pb-3">
        <div>
          <p className="text-[10px] font-semibold uppercase tracking-[0.24em] text-sunset-ink">{eyebrow}</p>
          <h2 className="mt-1 font-serif text-[22px] font-semibold leading-tight text-navy">{title}</h2>
        </div>
        {aside && <div className="shrink-0 text-xs text-mist">{aside}</div>}
      </header>
      {children}
    </section>
  );
}

/** Faint compass rose used as a quiet nautical ornament. Decorative only. */
export function CompassRose({ className }: { className?: string }) {
  const ticks = Array.from({ length: 32 }, (_, i) => i * 11.25);
  return (
    <svg viewBox="0 0 200 200" className={className} aria-hidden>
      <g fill="none" stroke="currentColor">
        <circle cx="100" cy="100" r="92" strokeWidth="0.8" />
        <circle cx="100" cy="100" r="84" strokeWidth="0.5" />
        <circle cx="100" cy="100" r="34" strokeWidth="0.5" />
        {ticks.map((a) => (
          <line
            key={a}
            x1="100"
            y1={a % 90 === 0 ? 8 : a % 45 === 0 ? 12 : 16}
            x2="100"
            y2="20"
            strokeWidth={a % 45 === 0 ? 1 : 0.5}
            transform={`rotate(${a} 100 100)`}
          />
        ))}
      </g>
      <g fill="currentColor">
        {[0, 90, 180, 270].map((a) => (
          <path key={a} d="M100 22 L108 100 L100 92 L92 100 Z" opacity={a === 0 ? 0.9 : 0.55} transform={`rotate(${a} 100 100)`} />
        ))}
        {[45, 135, 225, 315].map((a) => (
          <path key={a} d="M100 48 L104 100 L100 96 L96 100 Z" opacity={0.4} transform={`rotate(${a} 100 100)`} />
        ))}
        <text x="100" y="6" textAnchor="middle" fontSize="9" fontFamily="var(--font-serif)" dominantBaseline="hanging">
          N
        </text>
      </g>
    </svg>
  );
}
