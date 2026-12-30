import { useState } from 'react';
import type { FormEvent } from 'react';
import { ArrowUpDown, ChevronDown, Fuel, Info, Navigation, RotateCcw, Ship, Sliders, Square } from 'lucide-react';
import { CoordinateFieldset } from './CoordinateFieldset';
import { SelectField, TextField } from '../ui/Field';
import { Button, Callout } from '../ui/primitives';
import { cx } from '../../lib/cx';
import { ENGINE_TYPES, FUEL_TYPES, ICE_CLASSES, VESSEL_TYPES } from '../../types/api';
import type { RefinementLevel } from '../../types/api';
import { VESSEL_TYPE_LABELS } from '../../lib/eta';
import { ENGINE_TYPE_LABELS, FUEL_TYPE_LABELS } from '../../lib/fuel';
import type { FieldErrors, PlannerField, PlannerFormValues } from '../../lib/validation';
import { ROUTE_PRESETS } from '../../data/presets';
import type { RoutePreset } from '../../data/presets';
import type { PickTarget } from '../map/VoyageMap';

interface Props {
  values: PlannerFormValues;
  errors: FieldErrors;
  onChange: (field: PlannerField, value: string | number) => void;
  onSetPoint: (target: PickTarget, lat: number, lon: number) => void;
  onSwap: () => void;
  onApplyPreset: (p: RoutePreset) => void;
  onReset: () => void;
  onSubmit: () => void;
  onCancel: () => void;
  isPlanning: boolean;
  pickTarget: PickTarget | null;
  onPickTarget: (t: PickTarget | null) => void;
  backendOffline: boolean;
}

const REFINEMENT_OPTIONS: { level: RefinementLevel; label: string; detail: string }[] = [
  { level: 1, label: 'Coarse', detail: 'Fastest' },
  { level: 2, label: 'Medium', detail: 'Balanced' },
  { level: 3, label: 'High', detail: 'Most detailed, slowest' },
];

export function RoutePlannerForm({
  values,
  errors,
  onChange,
  onSetPoint,
  onSwap,
  onApplyPreset,
  onReset,
  onSubmit,
  onCancel,
  isPlanning,
  pickTarget,
  onPickTarget,
  backendOffline,
}: Props) {
  const hasCharacteristics = !!(
    values.dwt ||
    values.powerKw ||
    values.draftM ||
    values.breadthM ||
    values.maxSpeedKnots ||
    values.iceClass ||
    values.engineType ||
    values.fuelType ||
    values.grossTonnage ||
    values.teuCapacity
  );
  const [showVesselDetails, setShowVesselDetails] = useState(hasCharacteristics);
  const errorCount = Object.keys(errors).length;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!isPlanning) onSubmit();
  };

  const field = (f: PlannerField) => (e: { target: { value: string } }) => onChange(f, e.target.value);

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-5" aria-busy={isPlanning}>
      {/* Presets */}
      <div>
        <p className="mb-2 text-[11px] font-medium uppercase tracking-wider text-mist">Example voyages</p>
        <div className="flex flex-wrap gap-1.5">
          {ROUTE_PRESETS.map((p) => (
            <button
              key={p.id}
              type="button"
              disabled={isPlanning}
              onClick={() => onApplyPreset(p)}
              title={p.description}
              className="rounded-md border border-line bg-wash px-2 py-1 text-[11px] text-slateblue transition-colors hover:border-sunset/70 hover:text-navy disabled:opacity-50"
            >
              {p.name}
            </button>
          ))}
        </div>
      </div>

      {/* Coordinates */}
      <section className="space-y-4 rounded-md border border-line bg-white p-4">
        <CoordinateFieldset
          kind="origin"
          lat={values.originLat}
          lon={values.originLon}
          errors={errors}
          onChange={onChange}
          onSetBoth={(lat, lon) => onSetPoint('origin', lat, lon)}
          picking={pickTarget === 'origin'}
          onTogglePick={() => onPickTarget(pickTarget === 'origin' ? null : 'origin')}
          disabled={isPlanning}
        />
        <div className="relative flex items-center">
          <div className="h-px flex-1 bg-navy/10" />
          <button
            type="button"
            onClick={onSwap}
            disabled={isPlanning}
            className="mx-2 grid h-7 w-7 place-items-center rounded-full border border-line-strong bg-wash text-mist hover:text-sunset-ink disabled:opacity-50"
            aria-label="Swap origin and destination"
            title="Swap origin and destination"
          >
            <ArrowUpDown className="h-3.5 w-3.5" />
          </button>
          <div className="h-px flex-1 bg-navy/10" />
        </div>
        <CoordinateFieldset
          kind="destination"
          lat={values.destLat}
          lon={values.destLon}
          errors={errors}
          onChange={onChange}
          onSetBoth={(lat, lon) => onSetPoint('destination', lat, lon)}
          picking={pickTarget === 'destination'}
          onTogglePick={() => onPickTarget(pickTarget === 'destination' ? null : 'destination')}
          disabled={isPlanning}
        />
      </section>

      {/* Vessel */}
      <fieldset className="relative space-y-4 rounded-md border border-line bg-white p-4" disabled={isPlanning}>
        <legend className="sr-only">Vessel</legend>
        <p className="flex items-center gap-2 text-sm font-medium text-navy">
          <Ship className="h-4 w-4 text-sunset-ink" aria-hidden /> Vessel
        </p>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <SelectField label="Vessel type" required value={values.vesselType} error={errors.vesselType} onChange={field('vesselType')}>
            <option value="">Select…</option>
            {VESSEL_TYPES.map((t) => (
              <option key={t} value={t}>
                {VESSEL_TYPE_LABELS[t]}
              </option>
            ))}
          </SelectField>
          <TextField
            label="Speed"
            unit="kn"
            inputMode="decimal"
            placeholder="ML / default"
            value={values.speedKnots}
            error={errors.speedKnots}
            onChange={field('speedKnots')}
          />
        </div>
        {values.speedKnots.trim() !== '' && !errors.speedKnots && (
          <Callout tone="info" icon={Info}>
            With a speed entered, the backend uses the baseline formula (distance ÷ your speed) instead of the ML model.
            Leave it empty to request an ML prediction.
          </Callout>
        )}

        <div className="rounded-lg border border-line">
          <button
            type="button"
            onClick={() => setShowVesselDetails((s) => !s)}
            aria-expanded={showVesselDetails}
            className="flex w-full items-center justify-between px-3 py-2.5 text-left text-xs text-slateblue hover:text-navy"
          >
            <span>
              Vessel characteristics
              <span className="ml-2 text-mist">optional · ML ETA and fuel estimate</span>
            </span>
            <ChevronDown className={cx('h-4 w-4 transition-transform', showVesselDetails && 'rotate-180')} aria-hidden />
          </button>
          {showVesselDetails && (
            <div className="space-y-3 border-t border-line p-3">
              <p className="text-[11px] leading-relaxed text-mist">
                The full ML model is used only when DWT, engine power, draft, breadth and max speed are all given; otherwise
                the basic model is used. The fuel estimate needs engine power and max speed. Nothing is filled in for you.
              </p>
              <div className="grid grid-cols-2 gap-3">
                <TextField label="DWT" unit="t" inputMode="decimal" value={values.dwt} error={errors.dwt} onChange={field('dwt')} />
                <TextField
                  label="Engine power"
                  unit="kW"
                  inputMode="decimal"
                  value={values.powerKw}
                  error={errors.powerKw}
                  hint="Installed main engine; needed for fuel"
                  onChange={field('powerKw')}
                />
                <TextField label="Draft" unit="m" inputMode="decimal" value={values.draftM} error={errors.draftM} onChange={field('draftM')} />
                <TextField label="Breadth" unit="m" inputMode="decimal" value={values.breadthM} error={errors.breadthM} onChange={field('breadthM')} />
                <TextField
                  label="Max speed"
                  unit="kn"
                  inputMode="decimal"
                  value={values.maxSpeedKnots}
                  error={errors.maxSpeedKnots}
                  hint="Listed maximum (not service speed); needed for fuel"
                  onChange={field('maxSpeedKnots')}
                />
                <SelectField label="Ice class" value={values.iceClass} error={errors.iceClass} onChange={field('iceClass')} hint="Finnish-Swedish">
                  <option value="">None</option>
                  {ICE_CLASSES.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </SelectField>
              </div>
              <TextField
                label="Planned departure"
                type="datetime-local"
                value={values.departureTime}
                error={errors.departureTime}
                hint="Local time. Defaults to now on the server; the model uses the month."
                onChange={field('departureTime')}
                className="font-sans"
              />

              {/* Fuel-estimate inputs (engine power and max speed are above) */}
              <div className="space-y-3 border-t border-line pt-3">
                <p className="flex items-center gap-1.5 text-xs font-medium text-navy">
                  <Fuel className="h-3.5 w-3.5 text-sunset-ink" aria-hidden /> Fuel estimate details
                </p>
                <p className="text-[11px] leading-relaxed text-mist">
                  Optional. Engine and fuel type narrow the fuel-consumption range. Auxiliary-engine fuel is included only when
                  the ship's size is known: DWT (cargo ships and tankers), gross tonnage (passenger and ro-ro) or TEU capacity
                  (container ships).
                </p>
                <div className="grid grid-cols-2 gap-3">
                  <SelectField label="Engine type" value={values.engineType} error={errors.engineType} onChange={field('engineType')}>
                    <option value="">Not specified</option>
                    {ENGINE_TYPES.map((t) => (
                      <option key={t} value={t}>
                        {ENGINE_TYPE_LABELS[t]}
                      </option>
                    ))}
                  </SelectField>
                  <SelectField label="Fuel type" value={values.fuelType} error={errors.fuelType} onChange={field('fuelType')}>
                    <option value="">Not specified</option>
                    {FUEL_TYPES.map((t) => (
                      <option key={t} value={t}>
                        {FUEL_TYPE_LABELS[t]}
                      </option>
                    ))}
                  </SelectField>
                  <TextField
                    label="Gross tonnage"
                    unit="GT"
                    inputMode="decimal"
                    value={values.grossTonnage}
                    error={errors.grossTonnage}
                    hint="Passenger and ro-ro ships"
                    onChange={field('grossTonnage')}
                  />
                  <TextField
                    label="TEU capacity"
                    unit="TEU"
                    inputMode="decimal"
                    value={values.teuCapacity}
                    error={errors.teuCapacity}
                    hint="Container ships"
                    onChange={field('teuCapacity')}
                  />
                </div>
              </div>
            </div>
          )}
        </div>
      </fieldset>

      {/* Routing */}
      <fieldset className="relative space-y-3 rounded-md border border-line bg-white p-4" disabled={isPlanning}>
        <legend className="sr-only">Routing</legend>
        <p className="flex items-center gap-2 text-sm font-medium text-navy">
          <Sliders className="h-4 w-4 text-sunset-ink" aria-hidden /> Refinement level
        </p>
        <div className="grid grid-cols-3 gap-1.5" role="radiogroup" aria-label="Refinement level">
          {REFINEMENT_OPTIONS.map((o) => (
            <button
              key={o.level}
              type="button"
              role="radio"
              aria-checked={values.refinementLevel === o.level}
              onClick={() => onChange('refinementLevel', o.level)}
              className={cx(
                'rounded-lg border px-2 py-2 text-left transition-colors',
                values.refinementLevel === o.level
                  ? 'border-sunset/90 bg-sunset/15 text-navy'
                  : 'border-line bg-wash text-mist hover:text-navy',
              )}
            >
              <span className="block text-xs font-medium">
                {o.level} · {o.label}
              </span>
              <span className="block text-[10px] text-mist">{o.detail}</span>
            </button>
          ))}
        </div>
        <p className="text-[11px] text-mist">Higher levels refine the route on finer regional grids around the coarse path.</p>
      </fieldset>

      {/* Actions */}
      <div className="sticky bottom-0 -mx-4 space-y-2 border-t border-line bg-white px-4 pb-4 pt-3 lg:-mx-5 lg:px-5">
        {errorCount > 0 && (
          <p className="text-xs text-brick" role="alert">
            Fix {errorCount} highlighted field{errorCount > 1 ? 's' : ''} before generating the route.
          </p>
        )}
        {backendOffline && !isPlanning && (
          <p className="text-xs text-amber-ink">The backend is not reachable. Start the FastAPI server, then try again.</p>
        )}
        <div className="flex gap-2">
          {isPlanning ? (
            <>
              <Button variant="primary" className="flex-1" loading disabled>
                Computing route & ETA…
              </Button>
              <Button variant="secondary" icon={Square} onClick={onCancel}>
                Cancel
              </Button>
            </>
          ) : (
            <>
              <Button type="submit" variant="primary" icon={Navigation} className="flex-1">
                Generate route
              </Button>
              <Button variant="ghost" icon={RotateCcw} onClick={onReset} title="Clear the form and the current route">
                Reset
              </Button>
            </>
          )}
        </div>
        {isPlanning && (
          <p className="text-xs text-mist" role="status">
            Looking for up to three different routes and their ETA and fuel. Long routes can take up to a minute; sea conditions
            then load in the background.
          </p>
        )}
      </div>
    </form>
  );
}
