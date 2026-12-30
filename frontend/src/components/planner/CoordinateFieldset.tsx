import { Anchor, Crosshair } from 'lucide-react';
import { TextField } from '../ui/Field';
import { cx } from '../../lib/cx';
import { PortSearch } from './PortSearch';
import { placeLabel, placeLabelFor, rememberPlaceLabel } from '../../services/portSearch';
import type { FieldErrors, PlannerField } from '../../lib/validation';

interface Props {
  kind: 'origin' | 'destination';
  lat: string;
  lon: string;
  errors: FieldErrors;
  onChange: (field: PlannerField, value: string) => void;
  onSetBoth: (lat: number, lon: number) => void;
  picking: boolean;
  onTogglePick: () => void;
  disabled?: boolean;
}

export function CoordinateFieldset({ kind, lat, lon, errors, onChange, onSetBoth, picking, onTogglePick, disabled }: Props) {
  const isOrigin = kind === 'origin';
  const latField: PlannerField = isOrigin ? 'originLat' : 'destLat';
  const lonField: PlannerField = isOrigin ? 'originLon' : 'destLon';
  const title = isOrigin ? 'Origin' : 'Destination';
  // Name of the searched place, shown only while the coordinates still match it.
  const selectedLabel = placeLabelFor(lat, lon);

  return (
    <fieldset className="space-y-2.5" disabled={disabled}>
      <div className="flex items-center justify-between gap-2">
        <legend className="flex items-center gap-2 text-sm font-medium text-navy">
          <span className={cx('h-2.5 w-2.5 rounded-full', isOrigin ? 'bg-origin' : 'bg-destination')} aria-hidden />
          {title}
        </legend>
        <button
          type="button"
          onClick={onTogglePick}
          aria-pressed={picking}
          className={cx(
            'flex h-7 items-center gap-1 rounded-md border px-2 text-[11px] transition-colors',
            picking ? 'border-sunset-600 bg-sunset/20 text-sunset-ink' : 'border-line text-mist hover:text-navy',
          )}
          title={`Pick ${kind} on the map`}
        >
          <Crosshair className="h-3.5 w-3.5" aria-hidden />
          Map
        </button>
      </div>
      <PortSearch
        kind={kind}
        disabled={disabled}
        onSelect={(p) => {
          rememberPlaceLabel(p.lat, p.lon, placeLabel(p));
          onSetBoth(p.lat, p.lon);
        }}
      />
      {selectedLabel && (
        <p className="flex items-center gap-1.5 text-[11px] text-slateblue">
          <Anchor className="h-3 w-3 shrink-0 text-sunset-ink" aria-hidden />
          <span className="truncate">
            <span className="text-mist">Selected:</span> {selectedLabel}
          </span>
        </p>
      )}
      <div className="grid grid-cols-2 gap-2.5">
        <TextField
          label="Latitude"
          required
          inputMode="decimal"
          placeholder={isOrigin ? '55.375' : '54.09'}
          value={lat}
          unit="°"
          error={errors[latField]}
          hint="−90 to 90"
          onChange={(e) => onChange(latField, e.target.value)}
        />
        <TextField
          label="Longitude"
          required
          inputMode="decimal"
          placeholder={isOrigin ? '13.157' : '12.1'}
          value={lon}
          unit="°"
          error={errors[lonField]}
          hint="−180 to 180"
          onChange={(e) => onChange(lonField, e.target.value)}
        />
      </div>
      {selectedLabel && (
        <p className="text-[10px] leading-snug text-mist">
          Listed port position. The backend snaps it to the nearest navigable water and rejects it if no sea route connects.
        </p>
      )}
    </fieldset>
  );
}
