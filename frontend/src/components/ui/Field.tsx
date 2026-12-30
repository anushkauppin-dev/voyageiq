import { useId } from 'react';
import type { InputHTMLAttributes, ReactNode, SelectHTMLAttributes } from 'react';
import { cx } from '../../lib/cx';

interface FieldShellProps {
  label: string;
  required?: boolean;
  hint?: ReactNode;
  error?: string;
  unit?: string;
  children: (id: string, describedBy: string | undefined) => ReactNode;
}

function FieldShell({ label, required, hint, error, children }: FieldShellProps) {
  const id = useId();
  const msgId = `${id}-msg`;
  return (
    <div className="min-w-0">
      <label htmlFor={id} className="mb-1 flex items-center gap-1.5 text-xs font-medium text-slateblue">
        {label}
        {required ? (
          <span className="text-sunset-ink" aria-label="required">
            *
          </span>
        ) : (
          <span className="rounded bg-navy/5 px-1 py-px text-[10px] font-normal text-mist">optional</span>
        )}
      </label>
      {children(id, error || hint ? msgId : undefined)}
      {error ? (
        <p id={msgId} className="mt-1 text-[11px] text-brick">
          {error}
        </p>
      ) : hint ? (
        <p id={msgId} className="mt-1 text-[11px] text-mist">
          {hint}
        </p>
      ) : null}
    </div>
  );
}

const inputBase =
  'h-9 w-full rounded-lg border bg-white px-2.5 text-sm text-navy placeholder:text-mist transition-colors focus:outline-none focus:ring-2 disabled:opacity-60';
const okBorder = 'border-line-input focus:border-navy focus:ring-sunset/50';
const errBorder = 'border-brick/60 focus:border-brick focus:ring-brick/25';

interface TextFieldProps extends Omit<InputHTMLAttributes<HTMLInputElement>, 'id'> {
  label: string;
  required?: boolean;
  hint?: ReactNode;
  error?: string;
  unit?: string;
}

export function TextField({ label, required, hint, error, unit, className, ...input }: TextFieldProps) {
  return (
    <FieldShell label={label} required={required} hint={hint} error={error}>
      {(id, describedBy) => (
        <div className="relative">
          <input
            id={id}
            aria-invalid={!!error}
            aria-describedby={describedBy}
            className={cx(inputBase, error ? errBorder : okBorder, unit && 'pr-10', 'font-mono tabular-nums', className)}
            {...input}
          />
          {unit && <span className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-[11px] text-mist">{unit}</span>}
        </div>
      )}
    </FieldShell>
  );
}

interface SelectFieldProps extends Omit<SelectHTMLAttributes<HTMLSelectElement>, 'id'> {
  label: string;
  required?: boolean;
  hint?: ReactNode;
  error?: string;
  children: ReactNode;
}

export function SelectField({ label, required, hint, error, className, children, ...select }: SelectFieldProps) {
  return (
    <FieldShell label={label} required={required} hint={hint} error={error}>
      {(id, describedBy) => (
        <select
          id={id}
          aria-invalid={!!error}
          aria-describedby={describedBy}
          className={cx(inputBase, error ? errBorder : okBorder, 'pr-8', className)}
          {...select}
        >
          {children}
        </select>
      )}
    </FieldShell>
  );
}
