'use server';

import { cookies } from 'next/headers';
import { redirect } from 'next/navigation';
import { revalidatePath } from 'next/cache';
import { ZONE_COOKIE, cookieOptions } from '@/lib/constants';
import { django } from '@/lib/django';
import { errorMessage } from '@/lib/errors';
import { duration } from '@/lib/format';
import { requireToken, saveSession } from '@/lib/session';
import type { FormState, ImportLineError, Zone } from '@/lib/types';

const text = (data: FormData, key: string) => String(data.get(key) ?? '').trim();
// Les identifiants viennent du navigateur : ils ne doivent pas pouvoir changer l'adresse appelée.
const id = (data: FormData, key: string) => encodeURIComponent(text(data, key));

async function send<T = Record<string, unknown>>(path: string, method: string, body?: unknown, formData?: FormData) {
  const res = await django<T>(path, { method, body, formData, token: await requireToken() });
  if (res.status === 401) redirect('/session/expired');
  return res;
}

const refresh = () => revalidatePath('/dashboard', 'layout');

async function save(path: string, method: string, body: Record<string, unknown> | undefined, success: string, data?: FormData): Promise<FormState> {
  const res = await send(path, method, body);
  if (!res.ok) {
    const values = data && Object.fromEntries([...data].filter((e): e is [string, string] => typeof e[1] === 'string' && !/password/.test(e[0])));
    return { error: errorMessage(res.data), values };
  }
  refresh();
  return { success, done: true };
}

// ─── Zones ────────────────────────────────────────────────────────────────

async function rememberZone(zone: string) {
  const jar = await cookies();
  if (zone) jar.set(ZONE_COOKIE, zone, { ...cookieOptions, maxAge: 60 * 60 * 24 * 365 });
  else jar.delete(ZONE_COOKIE);
}

export async function selectZoneAction(data: FormData) {
  await rememberZone(text(data, 'zone'));
  refresh();
}

export async function saveZoneAction(_: FormState, data: FormData): Promise<FormState> {
  const zone = id(data, 'zone');
  const body = { name: text(data, 'name'), city: text(data, 'city'), area: text(data, 'area') };
  if (zone) return save(`/v1/catalog/zones/${zone}/`, 'PATCH', body, 'Zone modifiée.', data);
  const res = await send<Zone>('/v1/catalog/zones/', 'POST', body);
  if (!res.ok) return { error: errorMessage(res.data), values: body };
  await rememberZone(res.data.public_id);
  refresh();
  redirect('/dashboard/tarifs');
}

export async function toggleZoneAction(_: FormState, data: FormData) {
  const on = text(data, 'active') === 'true';
  return save(`/v1/catalog/zones/${id(data, 'zone')}/`, 'PATCH', { is_active: on }, on ? 'Page de vente ouverte.' : 'Page de vente fermée.');
}

export async function deleteZoneAction(_: FormState, data: FormData) {
  return save(`/v1/catalog/zones/${id(data, 'zone')}/?confirm=true`, 'DELETE', undefined, 'Zone supprimée.');
}

// ─── Tarifs ───────────────────────────────────────────────────────────────

export async function savePlanAction(_: FormState, data: FormData): Promise<FormState> {
  const plan = id(data, 'plan');
  const amount = Number(text(data, 'amount'));
  const unit = Number(text(data, 'unit'));
  const price = Number(text(data, 'price'));
  if (!Number.isInteger(amount * unit) || amount * unit <= 0 || !Number.isInteger(price) || price <= 0) {
    return { error: 'La durée et le prix doivent être des nombres supérieurs à zéro.', values: Object.fromEntries(data) as Record<string, string> };
  }
  const base = `/v1/catalog/zones/${id(data, 'zone')}/plans/`;
  const body = { name: text(data, 'name'), duration: amount * unit, price };
  return save(plan ? `${base}${plan}/` : base, plan ? 'PATCH' : 'POST', body, plan ? 'Tarif modifié.' : 'Tarif ajouté.', data);
}

export async function togglePlanAction(_: FormState, data: FormData) {
  const on = text(data, 'active') === 'true';
  return save(`/v1/catalog/zones/${id(data, 'zone')}/plans/${id(data, 'plan')}/`, 'PATCH', { is_active: on }, on ? 'Tarif remis en vente.' : 'Tarif retiré de la vente.');
}

export async function deletePlanAction(_: FormState, data: FormData) {
  return save(`/v1/catalog/zones/${id(data, 'zone')}/plans/${id(data, 'plan')}/`, 'DELETE', undefined, 'Tarif supprimé.');
}

// ─── Tickets ──────────────────────────────────────────────────────────────

type ImportReport = {
  imported: number;
  duplicates: { already_in_zone: number; repeated_in_file: number };
  by_duration: { duration: number; without_plan: boolean }[];
};
export type ImportState = FormState & { lines?: ImportLineError[] };

export async function importTicketsAction(_: ImportState, data: FormData): Promise<ImportState> {
  const file = data.get('file');
  if (!(file instanceof File) || !file.size) return { error: 'Choisissez le fichier CSV exporté de Mikhmon.' };
  const body = new FormData();
  body.append('file', file, file.name);
  const res = await send<Record<string, unknown>>(`/v1/catalog/zones/${id(data, 'zone')}/tickets/import/`, 'POST', undefined, body);
  if (!res.ok) {
    const { errors, ...rest } = res.data;
    return { error: errorMessage(rest), lines: Array.isArray(errors) ? (errors as ImportLineError[]) : undefined };
  }
  refresh();
  const { imported, duplicates, by_duration: durations } = res.data as unknown as ImportReport;
  const skipped = duplicates.already_in_zone + duplicates.repeated_in_file;
  const unsold = durations.filter((d) => d.without_plan).map((d) => duration(d.duration));
  return {
    done: true,
    success: [
      `${imported} ticket${imported > 1 ? 's' : ''} ajouté${imported > 1 ? 's' : ''}.`,
      skipped ? `${skipped} déjà présent${skipped > 1 ? 's' : ''}, ignoré${skipped > 1 ? 's' : ''}.` : '',
      unsold.length ? `Pas encore en vente, faute de tarif : ${unsold.join(', ')}.` : '',
    ].filter(Boolean).join(' '),
  };
}

export async function addTicketAction(_: FormState, data: FormData): Promise<FormState> {
  const code = text(data, 'code');
  return save(`/v1/catalog/zones/${id(data, 'zone')}/tickets/`, 'POST', {
    code, username: text(data, 'username') || code, duration: Number(text(data, 'duration')),
  }, 'Ticket ajouté.', data);
}

export async function deleteTicketAction(_: FormState, data: FormData) {
  return save(`/v1/catalog/zones/${id(data, 'zone')}/tickets/${id(data, 'ticket')}/`, 'DELETE', undefined, 'Ticket supprimé.');
}

// ─── Retraits ─────────────────────────────────────────────────────────────

export async function requestPayoutAction(_: FormState, data: FormData): Promise<FormState> {
  const amount = Number(text(data, 'amount').replace(/\D/g, ''));
  if (!amount) return { error: 'Indiquez le montant à retirer.' };
  return save('/v1/payouts/', 'POST', { amount, idempotency_key: text(data, 'key') }, 'Votre demande de retrait est enregistrée.', data);
}

export async function saveDestinationAction(_: FormState, data: FormData): Promise<FormState> {
  return save('/v1/payouts/destination/', 'PUT', {
    network: text(data, 'network'), phone: text(data, 'phone'), password: String(data.get('password') ?? ''),
  }, 'Compte de retrait enregistré.', data);
}

// ─── Compte ───────────────────────────────────────────────────────────────

export async function readNotificationsAction() {
  await send('/v1/sales/notifications/read_all/', 'POST');
  refresh();
}

export async function saveAccountAction(_: FormState, data: FormData): Promise<FormState> {
  return save('/v1/accounts/profile/me/', 'PATCH', {
    first_name: text(data, 'first_name'), last_name: text(data, 'last_name'), phone: text(data, 'phone'),
  }, 'Profil enregistré.', data);
}

export async function changePasswordAction(_: FormState, data: FormData): Promise<FormState> {
  const res = await send<{ access?: string; refresh?: string }>('/v1/accounts/auth/change_password/', 'POST', {
    old_password: String(data.get('old_password') ?? ''), new_password: String(data.get('new_password') ?? ''),
  });
  if (!res.ok) return { error: errorMessage(res.data) };
  // Les autres sessions sont fermées ; celle-ci continue avec de nouveaux jetons.
  if (res.data.access && res.data.refresh) await saveSession(res.data.access, res.data.refresh);
  return { success: 'Mot de passe modifié. Vos autres sessions sont fermées.', done: true };
}
