import 'server-only';
import { cache } from 'react';
import { cookies } from 'next/headers';
import { redirect } from 'next/navigation';
import { ZONE_COOKIE } from './constants';
import { django } from './django';
import { errorMessage } from './errors';
import { requireToken } from './session';
import type { Balance, Zone } from './types';

/** Lecture d'une donnée du backend pour une page. Une panne affiche la page d'erreur. */
export async function load<T>(path: string): Promise<T> {
  const res = await django<T>(path, { token: await requireToken() });
  if (res.status === 401) redirect('/session/expired');
  if (!res.ok) throw new Error(errorMessage(res.data));
  return res.data;
}

export const loadZones = cache(() => load<Zone[]>('/v1/catalog/zones/'));
export const loadBalance = cache(() => load<Balance>('/v1/payouts/balance/'));

/** Les zones et celle choisie dans l'en-tête (null = toutes). */
export async function zoneContext() {
  const [zones, jar] = await Promise.all([loadZones(), cookies()]);
  const chosen = jar.get(ZONE_COOKIE)?.value;
  return { zones, zone: zones.find((z) => z.public_id === chosen) ?? null };
}

/** Pour les pages qui concernent une seule zone (tarifs, tickets) : la première par défaut. */
export async function requireZone() {
  const { zones, zone } = await zoneContext();
  if (!zones.length) redirect('/dashboard/zones');
  return zone ?? zones[0];
}

export const query = (params: Record<string, string | number | undefined | null>) => {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) if (value != null && value !== '') search.set(key, String(value));
  const text = search.toString();
  return text ? `?${text}` : '';
};

export type SearchParams = Promise<Record<string, string | string[] | undefined>>;
export const one = (value: string | string[] | undefined) => (Array.isArray(value) ? value[0] : value) ?? '';
export const pageNumber = (value: string | string[] | undefined) => Math.max(1, Number.parseInt(one(value), 10) || 1);
