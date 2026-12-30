import { cx } from '../../lib/cx';

/**
 * The ship from the VoyageIQ logo as a standalone, transparent vector:
 * traced from the logo artwork (bow rising to the right, accommodation block
 * and bridge aft, mast and forward mast), without the poster background,
 * the curved "NAVIGATE SMARTER" text or the "VOYAGE IQ" wordmark.
 * The viewBox keeps the logo's proportions; size it by width only.
 */
export const SHIP_ASPECT = 420 / 220;

export function ShipIllustration({ className, title }: { className?: string; title?: string }) {
  const navy = 'var(--color-navy)';
  const cream = 'var(--color-logo-cream)';
  return (
    <svg
      viewBox="0 0 420 220"
      className={cx('block h-auto overflow-visible', className)}
      role={title ? 'img' : undefined}
      aria-label={title}
      aria-hidden={title ? undefined : true}
    >
      <g fill={navy}>
        {/* Masts and funnel */}
        <rect x="162" y="12" width="4.5" height="56" />
        <rect x="150" y="42" width="39" height="4" />
        <rect x="155" y="55" width="25" height="3" />
        <rect x="132" y="45" width="17" height="23" />
        <rect x="373" y="39" width="3.5" height="60" />
        {/* Accommodation block, bridge deck and the step down to the hull */}
        <rect x="60" y="84" width="45" height="114" />
        <path d="M104 67 L270 67 L277 77 L261 91 L104 96 Z" />
        <path d="M104 95 L240 95 L216 120 L104 140 Z" />
        {/* Hull: low stern, sheer line rising to a raked bow */}
        <path d="M13 189 L30 150 L393 96 L407 92 L398 130 Q386 176 366 216 L18 213 Z" />
      </g>
      <g fill={cream}>
        {/* Windows of the accommodation block */}
        {[100, 112, 124, 136, 148, 160, 172].map((y) => (
          <g key={y}>
            <rect x="66" y={y} width="12" height="5" />
            <rect x="84" y={y} width="14" height="5" />
          </g>
        ))}
        {/* Light catching the bow flare, as in the logo */}
        <path d="M188 151 L389 100 L386 106 L196 153 Z" />
      </g>
    </svg>
  );
}
