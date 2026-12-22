import 'server-only';
import { cookies } from 'next/headers';
import { redirect } from 'next/navigation';
import { cache } from 'react';
import { ACCESS_COOKIE, ACCESS_MAX_AGE, PENDING_COOKIE, REFRESH_COOKIE, REFRESH_MAX_AGE, cookieOptions as base } from './constants';
import { django } from './django';
import type { OperatorProfileResult } from './types';

export async function saveSession(access: string, refresh: string) {
  const jar = await cookies();
  jar.set(ACCESS_COOKIE, access, { ...base, maxAge: ACCESS_MAX_AGE });
  jar.set(REFRESH_COOKIE, refresh, { ...base, maxAge: REFRESH_MAX_AGE });
  jar.delete(PENDING_COOKIE);
}

export async function clearSession() {
  const jar = await cookies();
  jar.delete(ACCESS_COOKIE);
  jar.delete(REFRESH_COOKIE);
  jar.delete(PENDING_COOKIE);
}

export async function setPending(email: string, emailSent = true) {
  const jar = await cookies();
  jar.set(PENDING_COOKIE, JSON.stringify({ email: email.trim(), emailSent }), {
    ...base,
    maxAge: 60 * 60,
  });
}

export async function getPending(): Promise<{ email: string; emailSent: boolean | null }> {
  const raw = (await cookies()).get(PENDING_COOKIE)?.value;
  if (!raw) return { email: '', emailSent: null };
  try {
    const parsed = JSON.parse(raw) as { email?: string; emailSent?: boolean };
    return { email: parsed.email ?? '', emailSent: parsed.emailSent ?? null };
  } catch {
    return { email: '', emailSent: null };
  }
}

export async function requireToken() {
  const token = (await cookies()).get(ACCESS_COOKIE)?.value;
  if (!token) redirect('/login');
  return token;
}

/** Profil de l'opérateur connecté (une seule requête par page). Un 401 nettoie la session. */
export const fetchProfile = cache(async (token: string) => {
  const res = await django<OperatorProfileResult>('/v1/accounts/profile/me/', { token });
  if (res.status === 401) redirect('/session/expired');
  return res;
});
