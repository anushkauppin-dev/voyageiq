export const KM_PER_NM = 1.852;

export function isNum(v: unknown): v is number {
  return typeof v === 'number' && Number.isFinite(v);
}

export function fmtNumber(v: number | null | undefined, digits = 1): string {
  if (!isNum(v)) return '—';
  return v.toLocaleString(undefined, { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

export function fmtInt(v: number | null | undefined): string {
  if (!isNum(v)) return '—';
  return Math.round(v).toLocaleString();
}

export function kmToNm(km: number): number {
  return km / KM_PER_NM;
}

/** 37.4 h → "1 d 13 h 24 min"; under a day → "5 h 59 min" */
export function fmtDuration(hours: number | null | undefined): string {
  if (!isNum(hours)) return '—';
  const totalMin = Math.round(hours * 60);
  const d = Math.floor(totalMin / 1440);
  const h = Math.floor((totalMin % 1440) / 60);
  const m = totalMin % 60;
  if (d > 0) return `${d} d ${h} h`;
  if (h > 0) return `${h} h ${m} min`;
  return `${m} min`;
}

export function fmtCoord(c: { lat: number; lon: number }, digits = 3): string {
  const ns = c.lat >= 0 ? 'N' : 'S';
  const ew = c.lon >= 0 ? 'E' : 'W';
  return `${Math.abs(c.lat).toFixed(digits)}° ${ns}, ${Math.abs(c.lon).toFixed(digits)}° ${ew}`;
}

export function fmtDateTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
}

export function titleCase(s: string): string {
  return s.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
}
