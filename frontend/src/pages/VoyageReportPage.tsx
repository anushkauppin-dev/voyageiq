import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { ArrowLeft, Printer } from 'lucide-react';
import logoUrl from '../assets/voyageiq-logo.jpg';
import { useVoyage } from '../state/VoyageContext';
import type { VoyageRecord } from '../state/voyageStorage';
import type { RouteETARequest, RouteETAResponse } from '../types/api';
import { ReportMap } from '../components/report/ReportMap';
import type { ReportMapStatus } from '../components/report/ReportMap';
import { placeName, usePortIndex } from '../lib/voyagePlaces';
import { ENV_FIELDS, envSummary } from '../lib/voyageMetrics';
import { fmtDegMin, waypointRows } from '../lib/reportGeo';
import { DISTANCE_BASIS_LABELS, ETA_KIND_META, FALLBACK_REASON_LABELS, SPEED_SOURCE_LABELS, etaKind, labelOr, vesselLabel } from '../lib/eta';
import { ENGINE_TYPE_LABELS, FUEL_SCOPE_LABELS, FUEL_TYPE_LABELS, fuelState, fuelUnavailableMeta } from '../lib/fuel';
import { fmtDateTime, fmtDuration, fmtInt, fmtNumber, isNum, kmToNm, titleCase } from '../lib/format';
import { LIMITATION_LABEL, routingLimitations, routeOptionName, routeValidation, ROUTE_VALIDATION_META, validationSentence } from '../lib/routeOptions';

/** How long the report waits for port names before it is considered ready anyway. */
const NAMES_TIMEOUT_MS = 3000;

/**
 * Captain's Voyage Report: a print layout for one stored voyage, saved as a
 * PDF through the browser's print dialog ("Save as PDF"). It sits outside the
 * application layout, so the sidebar, header and buttons are never printed.
 *
 * Every value comes from the stored voyage (the backend's /route/eta response
 * and the request the user made). Missing optional values are shown as not
 * provided / not available; nothing is filled in.
 */
export function VoyageReportPage() {
  const { id = '' } = useParams();
  const [params, setParams] = useSearchParams();
  const { history, saved, current } = useVoyage();
  const rec: VoyageRecord | undefined = useMemo(
    () => history.find((h) => h.id === id) ?? saved.find((s) => s.record.id === id)?.record,
    [history, saved, id],
  );
  const [generatedAt] = useState(() => new Date());

  // Port names (the planner selection, else the nearest listed port).
  const index = usePortIndex(!!rec);
  const [namesTimedOut, setNamesTimedOut] = useState(false);
  useEffect(() => {
    const t = window.setTimeout(() => setNamesTimedOut(true), NAMES_TIMEOUT_MS);
    return () => window.clearTimeout(t);
  }, []);

  const [mapStatus, setMapStatus] = useState<ReportMapStatus>('loading');
  const onMapStatus = useCallback((s: ReportMapStatus) => setMapStatus(s), []);
  const ready = !!rec && mapStatus !== 'loading' && (index !== null || namesTimedOut);
  // Weather still loading for the open voyage: don't auto-print a report that says "pending".
  const awaitingWeather = !!rec && rec.id === current?.id && rec.response.weather_status === 'pending';

  // The PDF file name defaults to the document title.
  useEffect(() => {
    const previous = document.title;
    document.title = rec ? `VoyageIQ Captain's Voyage Report ${rec.id}` : "VoyageIQ Captain's Voyage Report";
    return () => {
      document.title = previous;
    };
  }, [rec]);

  // Opened with ?print=1 (the "Download" button): open the print dialog once everything has loaded.
  // The flag is removed first (so a reload doesn't print again); the timer is only cancelled if the page closes.
  const printed = useRef(false);
  const printTimer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(printTimer.current), []);
  useEffect(() => {
    if (!ready || awaitingWeather || printed.current || params.get('print') !== '1') return;
    printed.current = true;
    setParams({}, { replace: true });
    printTimer.current = window.setTimeout(() => window.print(), 300);
  }, [ready, awaitingWeather, params, setParams]);

  if (!rec) {
    return (
      <div className="mx-auto max-w-xl px-6 py-16 text-center">
        <h1 className="font-serif text-2xl font-semibold text-navy">Voyage not found</h1>
        <p className="mt-2 text-sm text-slateblue">
          This report needs a voyage stored in this browser (Voyage History or Saved Routes). It may have been removed.
        </p>
        <Link to="/history" className="mt-6 inline-flex items-center gap-1.5 text-sm font-semibold text-navy underline decoration-sunset decoration-2 underline-offset-4">
          Open Voyage History
        </Link>
      </div>
    );
  }

  const { request: req, response: r } = rec;
  const o = placeName(req.origin, index);
  const d = placeName(req.destination, index);
  const originName = o.name ?? 'Origin';
  const destinationName = d.name ?? 'Destination';

  return (
    <div className="viq-report-screen min-h-screen bg-[#eef0f2] py-6 print:bg-white print:py-0">
      {/* Toolbar: screen only */}
      <div className="mx-auto mb-4 flex w-[182mm] max-w-full flex-wrap items-center justify-between gap-3 px-2 print:hidden">
        <Link to="/voyage" className="inline-flex items-center gap-1.5 text-sm font-medium text-navy hover:text-sunset-ink">
          <ArrowLeft className="h-4 w-4" aria-hidden /> Back to Voyage Analysis
        </Link>
        <div className="flex items-center gap-3">
          <span className="text-xs text-mist" aria-live="polite">
            {!ready ? 'Preparing report…' : awaitingWeather ? 'Weather is still loading; printing now shows it as pending.' : 'Choose "Save as PDF" as the destination in the print dialog.'}
          </span>
          <button
            type="button"
            onClick={() => window.print()}
            disabled={!ready}
            className="inline-flex h-9 items-center gap-2 rounded-lg bg-sunset px-4 text-sm font-semibold text-navy hover:bg-sunset-600 disabled:opacity-50"
          >
            <Printer className="h-4 w-4" aria-hidden /> Save as PDF / Print
          </button>
        </div>
      </div>

      <article className="viq-report mx-auto w-[182mm] max-w-full bg-white px-[8mm] py-[8mm] text-[10.5pt] leading-snug text-navy shadow-sm print:w-auto print:p-0 print:shadow-none">
        {/* Heading */}
        <header className="flex items-start justify-between gap-6 border-b-2 border-navy pb-3">
          <div className="flex items-center gap-3">
            <img src={logoUrl} alt="" width={44} height={44} className="h-11 w-11 rounded" />
            <div>
              <p className="text-[8pt] font-semibold uppercase tracking-[0.2em] text-sunset-ink">VoyageIQ</p>
              <h1 className="font-serif text-[19pt] font-semibold leading-tight">Captain&rsquo;s Voyage Report</h1>
            </div>
          </div>
          <dl className="text-right text-[8.5pt] leading-relaxed">
            <div>
              <dt className="inline text-mist">Report generated </dt>
              <dd className="inline font-medium">{fmtDateTime(generatedAt.toISOString())}</dd>
            </div>
            <div>
              <dt className="inline text-mist">Voyage ID </dt>
              <dd className="inline font-mono font-medium">{r.voyage_id}</dd>
            </div>
            <div>
              <dt className="inline text-mist">Route calculated </dt>
              <dd className="inline font-medium">{fmtDateTime(rec.createdAt)}</dd>
            </div>
          </dl>
        </header>
        <p className="mt-2 rounded border border-navy/20 bg-[#f6f7f8] px-3 py-1.5 text-[8.5pt] text-slateblue print:bg-transparent">
          Voyage-planning aid. Not for navigation. Does not replace official nautical charts, navigational publications, weather services or the
          captain&rsquo;s professional judgement.
        </p>

        <Sources r={r} />

        {/* 1. Overview */}
        <Section n={1} title="Voyage overview">
          <Grid>
            <Field label="Origin" value={originName} sub={`${fmtDegMin(req.origin.lat, 'lat')} ${fmtDegMin(req.origin.lon, 'lon')}${placeNote(o.source)}`} />
            <Field
              label="Destination"
              value={destinationName}
              sub={`${fmtDegMin(req.destination.lat, 'lat')} ${fmtDegMin(req.destination.lon, 'lon')}${placeNote(d.source)}`}
            />
            <Field label="Vessel type" value={vesselLabel(r.vessel_type)} />
            <Field label="Departure" value={req.departure_time ? fmtDateTime(req.departure_time) : 'Not specified'} />
            <Field
              label="Selected route"
              value={`${routeValidation(r) === 'passed' ? 'VoyageIQ sea route' : 'VoyageIQ sea route (not validated)'}${
                rec.options && rec.options.routes.length > 1
                  ? ` · ${routeOptionName(rec.options.selected)} of ${rec.options.routes.length}: ${rec.options.routes[rec.options.selected]?.route_option.label ?? ''}`
                  : ''
              }`}
              sub={`Generated by the backend A* routing engine · ${r.coordinates.length} waypoints · refinement level ${r.refinement_level_reached} of ${req.refinement_level ?? r.refinement_level_reached} · ${ROUTE_VALIDATION_META[routeValidation(r)].long.toLowerCase()}`}
            />
          </Grid>
          {routingLimitations(rec).map((t) => (
            <p key={t} className="mt-2 rounded border border-[#b4534a]/50 px-3 py-1.5 text-[9pt] text-[#8a2f27]">
              <strong>{LIMITATION_LABEL}.</strong> {t}
            </p>
          ))}
          {routeValidation(r) !== 'passed' && (
            <p className="mt-2 rounded border border-[#b4534a]/50 px-3 py-1.5 text-[9pt] text-[#8a2f27]">
              <strong>Not a validated route.</strong> This route {validationSentence(r)}, so VoyageIQ does not recommend it. Do
              not rely on it for voyage planning. Warnings from the routing engine are listed under Operational notes and limitations.
            </p>
          )}
          <Sub title="Vessel particulars">
            <Particulars req={req} />
          </Sub>
        </Section>

        {/* 2. Route */}
        <Section n={2} title="Route information">
          <RouteInfo req={req} r={r} />
        </Section>

        {/* 3. Map */}
        <Section n={3} title="Route map" keepTogether>
          {mapStatus === 'failed' ? (
            <p className="text-[9pt] text-slateblue">
              The map could not be loaded completely (basemap tiles unavailable), so it is left out of this report. The waypoint list in section 6
              describes the full route.
            </p>
          ) : (
            <figure>
              <div className={mapStatus === 'ready' ? '' : 'opacity-40'}>
                <ReportMap
                  coordinates={r.coordinates}
                  originName={originName}
                  destinationName={destinationName}
                  chokepoints={r.traversed_chokepoints}
                  onStatus={onMapStatus}
                />
              </div>
              <figcaption className="mt-1 text-[8pt] text-mist">
                Route as calculated by VoyageIQ (orange), origin (green) and destination (red){r.traversed_chokepoints.length ? ', chokepoint regions (yellow)' : ''}.
                Basemap © Esri, GEBCO, NOAA, National Geographic. Not a navigational chart.
              </figcaption>
            </figure>
          )}
        </Section>

        {/* 4. Fuel */}
        <Section n={4} title="Fuel information">
          <Fuel r={r} />
        </Section>

        {/* 5. Environment */}
        <Section n={5} title="Environmental conditions">
          <Environment r={r} calculatedAt={rec.createdAt} />
        </Section>

        {/* 6. Waypoints */}
        <Section n={6} title="Waypoints">
          <Waypoints r={r} />
        </Section>

        {/* 7. Notes */}
        <Section n={7} title="Operational notes and limitations">
          <Notes r={r} />
        </Section>
      </article>
    </div>
  );
}

/* ------------------------------------------------------------------ */

function placeNote(source: 'selected' | 'nearest' | null): string {
  if (source === 'selected') return ' · port chosen in the planner';
  if (source === 'nearest') return ' · nearest listed port to the requested point';
  return '';
}

function Section({ n, title, children, keepTogether }: { n: number; title: string; children: ReactNode; keepTogether?: boolean }) {
  return (
    <section className={`viq-report-section mt-5 ${keepTogether ? 'viq-keep' : ''}`} aria-labelledby={`rep-${n}`}>
      <h2 id={`rep-${n}`} className="viq-report-h2 mb-2 flex items-baseline gap-2 border-b border-navy/25 pb-1 font-serif text-[13pt] font-semibold">
        <span className="font-mono text-[10pt] text-sunset-ink">{n}.</span> {title}
      </h2>
      {children}
    </section>
  );
}

function Sub({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="viq-keep mt-3">
      <h3 className="mb-1 text-[8pt] font-semibold uppercase tracking-[0.14em] text-slateblue">{title}</h3>
      {children}
    </div>
  );
}

function Grid({ children }: { children: ReactNode }) {
  return <dl className="grid grid-cols-2 gap-x-6 gap-y-2">{children}</dl>;
}

function Field({ label, value, sub }: { label: string; value: ReactNode; sub?: ReactNode }) {
  return (
    <div className="viq-keep">
      <dt className="text-[8pt] uppercase tracking-[0.1em] text-mist">{label}</dt>
      <dd className="font-medium">{value}</dd>
      {sub && <dd className="text-[8.5pt] text-slateblue">{sub}</dd>}
    </div>
  );
}

function Table({ head, rows, numeric = [] }: { head: string[]; rows: ReactNode[][]; numeric?: number[] }) {
  return (
    <table className="viq-report-table w-full border-collapse text-[9pt]">
      <thead>
        <tr className="border-b border-navy/40">
          {head.map((h, i) => (
            <th key={h} className={`py-1 pr-2 text-[7.5pt] font-semibold uppercase tracking-[0.08em] text-slateblue ${numeric.includes(i) ? 'text-right' : 'text-left'}`}>
              {h}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((row, i) => (
          <tr key={i} className="border-b border-navy/10">
            {row.map((cell, j) => (
              <td key={j} className={`py-[3px] pr-2 align-top ${numeric.includes(j) ? 'text-right font-mono tabular-nums' : ''}`}>
                {cell}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function List({ items }: { items: string[] }) {
  return (
    <ul className="list-disc space-y-0.5 pl-5 text-[9pt]">
      {items.map((t, i) => (
        <li key={i}>{t}</li>
      ))}
    </ul>
  );
}

/* ------------------------------------------------------------------ */

function Particulars({ req }: { req: RouteETARequest }) {
  const rows: [string, string | null][] = [
    ['Deadweight', isNum(req.dwt) ? `${fmtInt(req.dwt)} t` : null],
    ['Main engine power', isNum(req.power_kw) ? `${fmtInt(req.power_kw)} kW` : null],
    ['Maximum speed', isNum(req.vessel_max_speed_knots) ? `${fmtNumber(req.vessel_max_speed_knots, 1)} kn` : null],
    ['Draught', isNum(req.draft_m) ? `${fmtNumber(req.draft_m, 1)} m` : null],
    ['Beam', isNum(req.breadth_m) ? `${fmtNumber(req.breadth_m, 1)} m` : null],
    ['Ice class', req.ice_class ?? null],
    ['Engine type', req.engine_type ? ENGINE_TYPE_LABELS[req.engine_type] : null],
    ['Fuel type', req.fuel_type ? FUEL_TYPE_LABELS[req.fuel_type] : null],
    ['Gross tonnage', isNum(req.gross_tonnage) ? fmtInt(req.gross_tonnage) : null],
    ['TEU capacity', isNum(req.teu_capacity) ? fmtInt(req.teu_capacity) : null],
  ];
  const given = rows.filter((x): x is [string, string] => x[1] !== null);
  if (given.length === 0) return <p className="text-[9pt] text-slateblue">No vessel particulars were entered for this voyage.</p>;
  return (
    <>
      <Table head={['Particular', 'Value']} rows={given.map(([k, v]) => [k, v])} numeric={[1]} />
      <p className="mt-1 text-[8pt] text-mist">As entered in the planner. Particulars not entered are not listed.</p>
    </>
  );
}

/** How each part of the report was produced: route, ETA, fuel and environment come from different sources. */
function Sources({ r }: { r: RouteETAResponse }) {
  const kind = etaKind(r);
  const eta =
    kind === 'ml'
      ? 'Predicted by the ML ETA model for the generated route.'
      : kind === 'user_speed'
        ? 'Calculated from the speed entered in the planner (ML model not used).'
        : 'Calculated with the baseline fallback (ML model not used).';
  const fuel = isNum(r.fuel_consumption_tonnes) ? 'Estimated by the engineering fuel estimator (not an ML model).' : 'Not estimated for this voyage.';
  return (
    <section aria-label="How this report was produced" className="viq-keep mt-2 text-[8.5pt] text-slateblue">
      <h2 className="mb-1 text-[8pt] font-semibold uppercase tracking-[0.14em]">How this report was produced</h2>
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5">
        <dt className="font-semibold text-navy">Route</dt>
        <dd>Generated by the backend routing engine (water snapping, A* search, regional refinement, land checks). Not generated by ML.</dd>
        <dt className="font-semibold text-navy">ETA</dt>
        <dd>{eta}</dd>
        <dt className="font-semibold text-navy">Fuel</dt>
        <dd>{fuel}</dd>
        <dt className="font-semibold text-navy">Environment</dt>
        <dd>
          {r.weather_status === 'pending'
            ? 'Still loading when this report was prepared.'
            : r.weather_status === 'unavailable'
              ? 'No conditions could be obtained from Open-Meteo for this route.'
              : `${r.weather_status === 'partial' ? 'Partial snapshot' : 'Snapshot'} from Open-Meteo; not a forecast.`}
        </dd>
      </dl>
    </section>
  );
}

function RouteInfo({ req, r }: { req: RouteETARequest; r: RouteETAResponse }) {
  const kind = etaKind(r);
  const meta = ETA_KIND_META[kind];
  const arrival = req.departure_time && isNum(r.eta_hours) ? new Date(new Date(req.departure_time).getTime() + r.eta_hours * 3600_000).toISOString() : null;
  return (
    <>
      <Grid>
        <Field label="Total route distance" value={`${fmtNumber(r.total_distance_km, 1)} km · ${fmtNumber(kmToNm(r.total_distance_km), 1)} nm`} />
        <Field label="Estimated travel time" value={`${fmtDuration(r.eta_hours)} (${fmtNumber(r.eta_hours, 1)} h)`} sub={meta.label} />
        <Field
          label="Average speed over the route"
          value={isNum(r.speed_knots) ? `${fmtNumber(r.speed_knots, 1)} kn` : 'Not available'}
          sub={labelOr(SPEED_SOURCE_LABELS, r.speed_source)}
        />
        <Field
          label="Planned speed"
          value={isNum(req.speed_knots) ? `${fmtNumber(req.speed_knots, 1)} kn` : 'Not entered'}
          sub={isNum(req.speed_knots) ? 'User-provided' : 'No planned speed was given; the speed above was estimated'}
        />
        {arrival && <Field label="Estimated arrival" value={fmtDateTime(arrival)} sub="Departure + estimated travel time" />}
      </Grid>
      <Sub title="How the ETA was obtained">
        <List
          items={[
            meta.description,
            `Distance basis: ${labelOr(DISTANCE_BASIS_LABELS, r.eta_distance_basis)}${isNum(r.eta_distance_km) ? ` (${fmtNumber(r.eta_distance_km, 1)} km)` : ''}.`,
            ...(r.prediction_source === 'ml' && r.model_version ? [`ETA model ${r.model_version}${r.model_variant ? ` (${r.model_variant} variant)` : ''}.`] : []),
            ...(r.fallback_reason ? [labelOr(FALLBACK_REASON_LABELS, r.fallback_reason)] : []),
            'Weather was not used in the ETA.',
          ]}
        />
      </Sub>
      <Sub title="Chokepoints and straits on the route">
        {r.traversed_chokepoints.length ? (
          <List items={r.traversed_chokepoints} />
        ) : (
          <p className="text-[9pt] text-slateblue">The routing engine reported no chokepoint regions on this route.</p>
        )}
      </Sub>
    </>
  );
}

function Fuel({ r }: { r: RouteETAResponse }) {
  const state = fuelState(r);
  if (state === 'not_recorded') return <p className="text-[9pt] text-slateblue">No fuel information is stored with this voyage.</p>;
  if (state === 'unavailable') {
    const m = fuelUnavailableMeta(r.fuel_unavailable_reason);
    return (
      <>
        <p className="text-[9pt]">
          <strong>No fuel estimate:</strong> {m.title}.
        </p>
        {m.action && <p className="mt-1 text-[9pt] text-slateblue">{m.action}</p>}
        {!!r.fuel_warnings?.length && (
          <div className="mt-2">
            <List items={r.fuel_warnings} />
          </div>
        )}
      </>
    );
  }
  const u = r.fuel_uncertainty;
  const range = (x: [number, number] | null | undefined) => (x ? `${fmtNumber(x[0], 1)} – ${fmtNumber(x[1], 1)} t` : null);
  const rows: [string, string | null][] = [
    ['Estimated fuel consumption', isNum(r.fuel_consumption_tonnes) ? `${fmtNumber(r.fuel_consumption_tonnes, 1)} t` : null],
    ['Range (method assumptions)', range(u?.assumption_range_tonnes)],
    ['Range (incl. typical ETA error)', range(u?.range_including_eta_error_tonnes)],
    ['Main engine', isNum(r.fuel_main_engine_tonnes) ? `${fmtNumber(r.fuel_main_engine_tonnes, 1)} t` : null],
    ['Auxiliary engines', isNum(r.fuel_auxiliary_tonnes) ? `${fmtNumber(r.fuel_auxiliary_tonnes, 1)} t` : null],
    ['Per nautical mile', isNum(r.fuel_consumption_per_nm) ? `${fmtNumber(r.fuel_consumption_per_nm, 1)} kg/nm` : null],
    ['Per hour', isNum(r.fuel_consumption_per_hour) ? `${fmtNumber(r.fuel_consumption_per_hour, 0)} kg/h` : null],
    ['Average speed used', isNum(r.fuel_average_speed_knots_used) ? `${fmtNumber(r.fuel_average_speed_knots_used, 1)} kn` : null],
    ['Duration used', isNum(r.fuel_duration_hours_used) ? `${fmtNumber(r.fuel_duration_hours_used, 1)} h` : null],
    ['Scope', r.fuel_scope ? labelOr(FUEL_SCOPE_LABELS, r.fuel_scope) : null],
  ];
  return (
    <>
      <p className="mb-2 rounded border border-sunset/50 px-3 py-1.5 text-[8.5pt]">
        <strong>Engineering estimate.</strong> Calculated from engine power, speed and route distance. It is not measured consumption and not a
        trained ML prediction, and it has not been validated against measured fuel records. Weather is not included.
      </p>
      {(r.fuel_estimation_method || r.fuel_model_version) && (
        <p className="mb-2 text-[8.5pt] text-slateblue">
          Method: {r.fuel_estimation_method ?? '—'}
          {r.fuel_model_version ? ` (${r.fuel_model_version})` : ''}
        </p>
      )}
      <Table head={['Item', 'Value']} rows={rows.filter((x) => x[1] !== null).map(([k, v]) => [k, v])} numeric={[1]} />
      {r.fuel_outside_calibration_range && (
        <p className="mt-1 text-[8.5pt] text-brick">Outside the region the estimate was calibrated on; treat it as less reliable.</p>
      )}
      {!!r.fuel_assumptions?.length && (
        <Sub title="Assumptions">
          <List items={r.fuel_assumptions} />
        </Sub>
      )}
      {!!r.fuel_warnings?.length && (
        <Sub title="Limitations and warnings">
          <List items={r.fuel_warnings} />
        </Sub>
      )}
    </>
  );
}

function Environment({ r, calculatedAt }: { r: RouteETAResponse; calculatedAt: string }) {
  const s = envSummary(r);
  const rows = ENV_FIELDS.map((f) => {
    const v = s[f.key];
    return [f.label, isNum(v) ? `${f.directional && v > 0 ? '+' : ''}${fmtNumber(v, f.digits)} ${f.unit}` : 'Not available'];
  });
  return (
    <>
      <p className="mb-2 text-[8.5pt] text-slateblue">
        Open-Meteo conditions requested for the route calculated on {fmtDateTime(calculatedAt)}, averaged over the
        segments that returned data. These are not forecasts for the voyage and are not guaranteed future conditions. Along-route values: +
        with the direction of travel, − against it.
      </p>
      <Table head={['Measure', 'Route average']} rows={rows} numeric={[1]} />
      <p className="mt-1 text-[8pt] text-mist">Weather data status: {titleCase(r.weather_status ?? 'unknown')}. Values not returned by the service are marked “Not available”.</p>
      {Object.entries(r.weather_sources ?? {}).map(([name, src]) => (
        <p key={name} className="text-[8pt] text-mist">
          {titleCase(name)} coverage: {src.segments_with_data ?? '?'} of {r.total_segments} route segments.
        </p>
      ))}
      {!!r.weather_warnings?.length && (
        <Sub title="Weather data notes">
          <List items={r.weather_warnings} />
        </Sub>
      )}
    </>
  );
}

function Waypoints({ r }: { r: RouteETAResponse }) {
  const rows = waypointRows(r.coordinates);
  return (
    <>
      <Table
        head={['#', 'Latitude', 'Longitude', 'Course to next', 'Leg', 'Cumulative']}
        numeric={[0, 3, 4, 5]}
        rows={rows.map((w, i) => [
          i === 0 ? '1 (dep.)' : i === rows.length - 1 ? `${w.index} (arr.)` : w.index,
          <span key="lat" className="font-mono">{fmtDegMin(w.lat, 'lat')}</span>,
          <span key="lon" className="font-mono">{fmtDegMin(w.lon, 'lon')}</span>,
          w.courseToNext === null ? '—' : `${String(Math.round(w.courseToNext) % 360).padStart(3, '0')}° T`,
          w.legNmToNext === null ? '—' : `${fmtNumber(w.legNmToNext, 1)} nm`,
          `${fmtNumber(w.cumulativeNm, 1)} nm`,
        ])}
      />
      <p className="mt-1 text-[8pt] text-mist">
        Waypoints are the route points returned by the routing engine; the first and last are the origin and destination after snapping to
        navigable water. Courses (initial great-circle, degrees true) and leg distances are calculated for this report from the waypoint
        coordinates on a spherical Earth, so their sum can differ slightly from the route distance above.
      </p>
    </>
  );
}

function Notes({ r }: { r: RouteETAResponse }) {
  const routeWarnings = r.warnings ?? [];
  return (
    <>
      <Sub title="Warnings returned for this route">
        {routeWarnings.length ? <List items={routeWarnings} /> : <p className="text-[9pt] text-slateblue">The routing engine returned no warnings.</p>}
      </Sub>
      {!!r.eta_notes?.length && (
        <Sub title="ETA notes">
          <List items={r.eta_notes} />
        </Sub>
      )}
      <Sub title="Limitations">
        <List
          items={[
            'The route is generated by the backend routing engine, not by machine learning. Where ML is used, it only predicts the ETA.',
            'The route is calculated on a simplified global water geometry. Water depth, under-keel clearance, traffic separation schemes, ice, navigational warnings, security areas and port regulations are not considered.',
            'The Panama Canal is not navigable in the routing data.',
            'The ETA is an estimate at a constant average speed. Port time, canal waiting, traffic and weather routing are not included.',
            'Environmental values are a snapshot from the time of calculation, not a forecast.',
          ]}
        />
      </Sub>
      <p className="viq-keep mt-4 border-t-2 border-navy pt-2 text-[9pt] font-medium">
        VoyageIQ is a voyage-planning aid. It does not replace official nautical charts, navigational publications, weather services or the
        captain&rsquo;s professional judgement, and must not be used for navigation.
      </p>
    </>
  );
}
