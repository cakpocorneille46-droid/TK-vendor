const TZ = 'Africa/Porto-Novo';
const NBSP = '\u00a0';

/** 12500 -> « 12 500 » */
export const number = (n: number) => n.toLocaleString('fr-FR').replace(/[\u202f\u00a0]/g, NBSP);
export const currencyLabel = (code: string) => (code === 'XOF' || code === 'XAF' ? 'FCFA' : code);
export const money = (n: number, currency: string) => `${number(n)}${NBSP}${currencyLabel(currency)}`;

export const dateTime = (iso: string) =>
  new Date(iso).toLocaleString('fr-FR', { timeZone: TZ, day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });

/** Une date sans heure (« 2026-10-13 ») : ne dépend d'aucun fuseau. */
export const day = (date: string, options: Intl.DateTimeFormatOptions = { day: 'numeric', month: 'short' }) =>
  new Date(`${date}T12:00:00Z`).toLocaleDateString('fr-FR', { timeZone: 'UTC', ...options });

const UNITS: [number, string][] = [[7 * 24 * 60, 'semaine'], [24 * 60, 'jour'], [60, 'heure'], [1, 'minute']];

/** 90 -> « 1 heure 30 minutes » */
export function duration(minutes: number) {
  const parts: string[] = [];
  let rest = minutes;
  for (const [size, name] of UNITS) {
    const count = Math.floor(rest / size);
    rest %= size;
    if (count) parts.push(`${count} ${name}${count > 1 ? 's' : ''}`);
  }
  return parts.join(' ');
}

/** « 12.00 » (commission) -> « 88 % » (part de l'exploitant) */
export const percent = (value: number) => `${value.toLocaleString('fr-FR', { maximumFractionDigits: 2 })}${NBSP}%`;

export const NETWORK_COLORS: Record<string, string> = { MTN: '#f5ce52', MOOV: '#5b8fc7', CELTIIS: '#c98a63' };
const NETWORK_NAMES: Record<string, string> = { MTN: 'MTN', MOOV: 'Moov', CELTIIS: 'Celtiis' };
export const networkName = (code: string) => NETWORK_NAMES[code] ?? (code || 'Inconnu');
