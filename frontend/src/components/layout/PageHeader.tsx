import type { ReactNode } from 'react';

/** Title block for application pages: eyebrow, serif title, short description, optional actions. */
export function PageHeader({
  eyebrow,
  title,
  children,
  actions,
}: {
  eyebrow: string;
  title: string;
  children?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <header className="flex flex-col gap-4 border-b border-navy/15 pb-6 md:flex-row md:items-end md:justify-between">
      <div className="min-w-0">
        <p className="flex items-center gap-2 text-[10px] font-semibold uppercase tracking-[0.26em] text-sunset-ink">
          <span className="h-px w-8 bg-sunset" aria-hidden />
          {eyebrow}
        </p>
        <h1 className="mt-3 font-serif text-[clamp(1.7rem,3vw,2.4rem)] font-semibold leading-tight text-navy">{title}</h1>
        {children && <div className="mt-2 max-w-3xl text-sm leading-relaxed text-slateblue">{children}</div>}
      </div>
      {actions && <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}
