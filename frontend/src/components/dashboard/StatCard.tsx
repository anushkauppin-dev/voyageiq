import type { ReactNode } from 'react';
import type { LucideIcon } from 'lucide-react';

/** Dashboard statistic: icon, large serif figure, label and a one-line source note. */
export function StatCard({ icon: Icon, label, value, note }: { icon: LucideIcon; label: string; value: ReactNode; note: ReactNode }) {
  return (
    <div className="group relative border border-navy/10 bg-white px-5 pb-5 pt-6 transition-all duration-300 hover:-translate-y-0.5 hover:border-navy/20 hover:shadow-[0_14px_30px_-22px_rgb(25_54_75/0.55)]">
      {/* Hairline that warms to sunset on hover */}
      <span className="absolute inset-x-0 top-0 h-[2px] bg-navy/10 transition-colors duration-300 group-hover:bg-sunset" aria-hidden />
      <div className="flex items-center justify-between">
        <p className="text-[10px] font-semibold uppercase tracking-[0.22em] text-slateblue">{label}</p>
        <span className="grid h-8 w-8 place-items-center rounded-full border border-navy/15 text-sunset-ink transition-colors duration-300 group-hover:border-sunset/60">
          <Icon className="h-4 w-4" strokeWidth={1.6} aria-hidden />
        </span>
      </div>
      <div className="mt-4 font-serif text-[40px] font-semibold leading-none tabular-nums text-navy">{value}</div>
      <p className="mt-3 border-t border-dashed border-navy/10 pt-2.5 text-[11px] leading-snug text-mist">{note}</p>
    </div>
  );
}
