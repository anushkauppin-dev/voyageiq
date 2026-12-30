import type { ButtonHTMLAttributes, ReactNode } from 'react';
import { Loader2 } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import { cx } from '../../lib/cx';

/* ------------------------------------------------------------------ */

interface CardProps {
  title?: ReactNode;
  subtitle?: ReactNode;
  icon?: LucideIcon;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  bodyClassName?: string;
}

export function Card({ title, subtitle, icon: Icon, actions, children, className, bodyClassName }: CardProps) {
  return (
    <section className={cx('min-w-0 rounded-lg border border-line bg-white', className)}>
      {(title || actions) && (
        <header className="flex items-start justify-between gap-3 border-b border-line px-4 py-3">
          <div className="flex min-w-0 items-start gap-2.5">
            {Icon && <Icon className="mt-0.5 h-4 w-4 shrink-0 text-sunset-ink" aria-hidden />}
            <div className="min-w-0">
              {title && <h2 className="text-[17px] font-semibold leading-snug text-navy">{title}</h2>}
              {subtitle && <p className="mt-0.5 text-xs text-mist">{subtitle}</p>}
            </div>
          </div>
          {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
        </header>
      )}
      <div className={cx('p-4', bodyClassName)}>{children}</div>
    </section>
  );
}

/* ------------------------------------------------------------------ */

interface StatProps {
  label: string;
  value: ReactNode;
  unit?: string;
  hint?: ReactNode;
  icon?: LucideIcon;
  tone?: 'default' | 'accent';
}

export function Stat({ label, value, unit, hint, icon: Icon, tone = 'default' }: StatProps) {
  return (
    <div className={cx('rounded-lg border border-line bg-white p-4', tone === 'accent' && 'border-t-[3px] border-t-sunset')}>
      <div className="flex items-center gap-2 text-[11px] font-medium uppercase tracking-wider text-mist">
        {Icon && <Icon className="h-3.5 w-3.5 text-sunset-ink" aria-hidden />}
        {label}
      </div>
      <div className="mt-2 flex items-baseline gap-1.5">
        <span className={cx('font-mono text-2xl font-semibold tabular-nums', tone === 'accent' ? 'text-sunset-ink' : 'text-navy')}>
          {value}
        </span>
        {unit && <span className="text-sm text-mist">{unit}</span>}
      </div>
      {hint && <div className="mt-1 text-xs text-mist">{hint}</div>}
    </div>
  );
}

/* ------------------------------------------------------------------ */

export type BadgeTone = 'neutral' | 'sea' | 'success' | 'warning' | 'danger' | 'violet';

const BADGE_TONES: Record<BadgeTone, string> = {
  neutral: 'border-line-strong bg-navy/5 text-slateblue',
  sea: 'border-sunset/60 bg-sunset/15 text-sunset-ink',
  success: 'border-kelp/40 bg-kelp/10 text-kelp',
  warning: 'border-amber-ink/40 bg-amber-ink/10 text-amber-ink',
  danger: 'border-brick/40 bg-brick/10 text-brick',
  violet: 'border-navy bg-navy text-white',
};

export function Badge({ tone = 'neutral', children, className }: { tone?: BadgeTone; children: ReactNode; className?: string }) {
  return (
    <span
      className={cx(
        'inline-flex items-center gap-1 whitespace-nowrap rounded-md border px-1.5 py-0.5 text-[11px] font-medium',
        BADGE_TONES[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}

/* ------------------------------------------------------------------ */

type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger' | 'inverse';

const BUTTON_VARIANTS: Record<ButtonVariant, string> = {
  primary:
    'bg-sunset text-navy hover:bg-sunset-600 disabled:bg-navy/20 disabled:text-mist shadow-sm shadow-navy/10',
  secondary: 'border border-navy bg-white text-navy hover:bg-navy/5 disabled:opacity-50',
  ghost: 'text-slateblue hover:bg-navy/5 hover:text-navy disabled:opacity-50',
  danger: 'border border-brick/40 bg-brick/10 text-brick hover:bg-brick/20 disabled:opacity-50',
  /** For navy / slate surfaces. */
  inverse: 'border border-white/60 text-white hover:bg-white/10 disabled:opacity-50',
};

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: 'sm' | 'md';
  icon?: LucideIcon;
  loading?: boolean;
}

export function Button({ variant = 'secondary', size = 'md', icon: Icon, loading, className, children, disabled, ...rest }: ButtonProps) {
  return (
    <button
      type="button"
      {...rest}
      disabled={disabled || loading}
      className={cx(
        'inline-flex items-center justify-center gap-2 rounded-lg font-medium transition-colors disabled:cursor-not-allowed',
        size === 'sm' ? 'h-8 px-2.5 text-xs' : 'h-10 px-4 text-sm',
        BUTTON_VARIANTS[variant],
        className,
      )}
    >
      {loading ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : Icon ? <Icon className="h-4 w-4" aria-hidden /> : null}
      {children}
    </button>
  );
}

/* ------------------------------------------------------------------ */

export function EmptyState({
  icon: Icon,
  title,
  children,
  action,
}: {
  icon: LucideIcon;
  title: string;
  children?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-10 text-center">
      <div className="mb-3 rounded-full border border-line bg-wash p-3">
        <Icon className="h-5 w-5 text-mist" aria-hidden />
      </div>
      <p className="text-sm font-medium text-navy">{title}</p>
      {children && <div className="mt-1 max-w-sm text-xs text-mist">{children}</div>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

/* ------------------------------------------------------------------ */

export function Callout({
  tone,
  icon: Icon,
  title,
  children,
}: {
  tone: 'info' | 'warning' | 'danger' | 'success';
  icon: LucideIcon;
  title?: ReactNode;
  children?: ReactNode;
}) {
  const tones = {
    info: 'border-cream bg-cream/60 text-sunset-ink',
    warning: 'border-amber-ink/30 bg-amber-ink/5 text-amber-ink',
    danger: 'border-brick/30 bg-brick/5 text-brick',
    success: 'border-kelp/30 bg-kelp/5 text-kelp',
  } as const;
  return (
    <div className={cx('flex gap-2.5 rounded-lg border p-3', tones[tone])} role={tone === 'danger' ? 'alert' : undefined}>
      <Icon className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
      <div className="min-w-0 text-xs leading-relaxed">
        {title && <p className="font-semibold">{title}</p>}
        {children && <div className="text-slateblue">{children}</div>}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */

/** Label/value row used in detail lists. */
export function KV({ label, children, mono = false }: { label: ReactNode; children: ReactNode; mono?: boolean }) {
  return (
    <div className="flex items-start justify-between gap-4 py-2 text-sm">
      <dt className="shrink-0 text-mist">{label}</dt>
      <dd className={cx('min-w-0 text-right text-navy', mono && 'font-mono tabular-nums')}>{children}</dd>
    </div>
  );
}

export function KVList({ children }: { children: ReactNode }) {
  return <dl className="divide-y divide-line">{children}</dl>;
}

export function ProgressBar() {
  return (
    <div className="h-0.5 w-full overflow-hidden bg-navy/5" role="progressbar" aria-label="Computing route">
      <div className="viq-progress h-full w-2/5 bg-sunset" />
    </div>
  );
}

