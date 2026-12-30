import type { CSSProperties, ReactNode } from 'react';
import { CloudSun, Route as RouteIcon, ShieldCheck, TriangleAlert, Waves } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import { findChokepoint } from '../../data/chokepoints';
import type { ChokepointRef } from '../../data/chokepoints';
import { SAMPLE_ROUTE, SAMPLE_VOYAGE } from '../../data/sampleVoyage';
import { cx } from '../../lib/cx';

/**
 * Floating cards and the capability strip of the landing hero.
 *
 * Route and alert figures come from SAMPLE_VOYAGE (a captured VoyageIQ engine
 * run); the only assumption is the stated 14 kn speed used for the duration.
 * Ocean conditions are illustrative and labelled as such: the landing page has
 * no live weather.
 */

const KM_PER_NM = 1.852;
const ASSUMED_SPEED_KN = 14;
const distanceNm = SAMPLE_VOYAGE.totalDistanceKm / KM_PER_NM;
const durationDays = distanceNm / ASSUMED_SPEED_KN / 24;
const int = new Intl.NumberFormat('en-GB', { maximumFractionDigits: 0 });

/** Traversed chokepoints in the order the route passes them. */
const CHOKEPOINTS_IN_ORDER = SAMPLE_VOYAGE.traversedChokepoints
  .map((n) => findChokepoint(n))
  .filter((c): c is ChokepointRef => c !== undefined)
  .map((c) => {
    let best = 0;
    let bestD = Infinity;
    SAMPLE_ROUTE.forEach(([lon, lat], i) => {
      const d = (lat - c.lat) ** 2 + (lon - c.lon) ** 2;
      if (d < bestD) {
        bestD = d;
        best = i;
      }
    });
    return { c, i: best };
  })
  .sort((a, b) => a.i - b.i)
  .map(({ c }) => c);

function Card({
  icon: Icon,
  title,
  badge,
  subtitle,
  note,
  children,
  className,
  style,
}: {
  icon: LucideIcon;
  title: string;
  badge?: string;
  subtitle?: string;
  note: string;
  children: ReactNode;
  className?: string;
  style?: CSSProperties;
}) {
  return (
    <article
      className={cx(
        'relative overflow-hidden rounded-xl border border-white/80 bg-white/[0.86] px-4 pb-3 pt-3.5 lg:[@media(max-height:860px)]:pb-1.5 lg:[@media(max-height:860px)]:pt-2.5 shadow-[0_10px_30px_-14px_rgb(25_54_75/0.45)] backdrop-blur-md',
        className,
      )}
      style={style}
    >
      <span className="absolute inset-x-0 top-0 h-[2px] bg-sunset" aria-hidden />
      <header className="flex items-center gap-2.5">
        <span className="grid h-7 w-7 shrink-0 place-items-center rounded-md bg-navy text-sail">
          <Icon className="h-3.5 w-3.5" aria-hidden />
        </span>
        <div className="min-w-0">
          <h3 className="text-[10.5px] font-semibold uppercase tracking-[0.18em] text-navy">{title}</h3>
          {subtitle && <p className="truncate text-[11px] text-mist">{subtitle}</p>}
        </div>
        {badge && (
          <span className="ml-auto shrink-0 rounded-full bg-sunset/15 px-2 py-0.5 text-[9.5px] font-semibold uppercase tracking-[0.12em] text-sunset-ink">
            {badge}
          </span>
        )}
      </header>
      <dl className="mt-2.5 divide-y divide-line/80">{children}</dl>
      <p className="mt-2 text-[10.5px] leading-snug text-mist lg:[@media(max-height:860px)]:hidden">{note}</p>
    </article>
  );
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-3 py-1.5 text-[12.5px] lg:[@media(max-height:860px)]:py-1">
      <dt className="shrink-0 text-mist">{label}</dt>
      <dd className="text-right font-semibold tabular-nums text-navy">{children}</dd>
    </div>
  );
}

/** The three floating cards. `visible` starts their staggered entrance. */
export function HeroCards({ visible, className }: { visible: boolean; className?: string }) {
  const enter = (i: number): { className: string; style?: CSSProperties } =>
    visible ? { className: 'viq-rise', style: { animationDelay: `${0.9 + i * 0.18}s` } } : { className: 'opacity-0' };

  return (
    <div className={cx('grid gap-3', className)}>
      <Card
        icon={CloudSun}
        title="Ocean conditions"
        badge="Sample"
        note="Illustrative values, not live. The planner shows real conditions along your route."
        {...enter(0)}
      >
        <Row label="Wind">14 kn · NE</Row>
        <Row label="Wave height">1.6 m</Row>
        <Row label="Visibility">Good · 10+ nm</Row>
      </Card>

      <Card
        icon={RouteIcon}
        title="Route summary"
        subtitle={`${SAMPLE_VOYAGE.originName} → ${SAMPLE_VOYAGE.destinationName}`}
        note={`From a captured VoyageIQ engine run. Duration assumes a steady ${ASSUMED_SPEED_KN} kn.`}
        {...enter(1)}
      >
        <Row label="Route status">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-1.5 w-1.5 rounded-full bg-origin" aria-hidden />
            Route found
          </span>
        </Row>
        <Row label="Distance">
          {int.format(SAMPLE_VOYAGE.totalDistanceKm)} km · {int.format(distanceNm)} nm
        </Row>
        <Row label="Duration">≈ {Math.round(durationDays)} days</Row>
      </Card>

      <Card
        icon={TriangleAlert}
        title="Maritime alerts"
        subtitle={`${SAMPLE_VOYAGE.originName} → ${SAMPLE_VOYAGE.destinationName}`}
        note="Chokepoints and checks as reported by the routing engine."
        {...enter(2)}
      >
        <div className="py-1.5">
          <div className="flex items-baseline justify-between text-[12.5px]">
            <dt className="text-mist">Chokepoints</dt>
            <dd className="font-semibold text-navy">{CHOKEPOINTS_IN_ORDER.length} on route</dd>
          </div>
          <ul className="mt-1.5 flex flex-wrap gap-1" aria-label="Chokepoints in order">
            {CHOKEPOINTS_IN_ORDER.map((c) => (
              <li key={c.key} className="inline-flex items-center gap-1 rounded bg-wash px-1.5 py-0.5 text-[10.5px] font-medium text-slateblue">
                <span className="h-1.5 w-1.5 rotate-45 bg-choke" aria-hidden />
                {c.shortName}
              </li>
            ))}
          </ul>
        </div>
        <Row label="Restrictions">Suez Canal transit</Row>
        <Row label="Risk indicators">
          {CHOKEPOINTS_IN_ORDER.length} narrow passages · {SAMPLE_VOYAGE.warnings.length} warnings
        </Row>
      </Card>
    </div>
  );
}

const CAPABILITIES: { icon: LucideIcon; title: string; body: string }[] = [
  { icon: RouteIcon, title: 'A* Maritime Routing Engine', body: 'Navigable routes over a global water graph' },
  { icon: Waves, title: 'Environmental Route Analysis', body: 'Wind, wave and current snapshots along the route' },
  { icon: ShieldCheck, title: 'Voyage Risk Analysis', body: 'Chokepoints, land checks and warnings' },
];

/** Compact capability strip along the bottom of the hero, with the basemap credit. */
export function CapabilityStrip({ visible }: { visible: boolean }) {
  return (
    <div
      className={cx('relative z-10 border-t border-white/70 bg-white/70 backdrop-blur-md', visible ? 'viq-rise' : 'opacity-0')}
      style={visible ? { animationDelay: '1.4s' } : undefined}
    >
      <div className="flex flex-col gap-3 px-6 py-3 sm:px-10 lg:flex-row lg:items-center lg:gap-8 lg:px-16">
        <ul className="grid gap-3 sm:grid-cols-3 lg:flex lg:gap-10">
          {CAPABILITIES.map((c) => (
            <li key={c.title} className="flex items-center gap-2.5">
              <span className="grid h-8 w-8 shrink-0 place-items-center rounded-md bg-sail text-navy ring-1 ring-navy/10">
                <c.icon className="h-4 w-4" aria-hidden />
              </span>
              <span className="leading-tight">
                <span className="block text-[12.5px] font-semibold text-navy">{c.title}</span>
                <span className="block text-[11px] text-mist">{c.body}</span>
              </span>
            </li>
          ))}
        </ul>
        <p className="text-[10px] leading-snug text-mist lg:ml-auto lg:text-right">
          Basemap © Esri — GEBCO, NOAA, National Geographic, Garmin
          <br />
          Sample route: captured VoyageIQ engine output, not live data
        </p>
      </div>
    </div>
  );
}
