import 'server-only';
import { headers as requestHeaders } from 'next/headers';

export type DjangoResult<T> = { ok: boolean; status: number; data: T };

export function djangoOrigin() {
  const configured =
    process.env.DJANGO_API_URL?.trim() ||
    (process.env.NODE_ENV === 'development' ? 'http://127.0.0.1:8000' : '');
  return configured.replace(/\/+$/, '');
}

/**
 * Appelle le backend Django depuis le serveur Next.js (jamais depuis le navigateur).
 * `path` commence par /v1/... ; le préfixe /api est ajouté ici.
 */
export async function django<T = Record<string, unknown>>(
  path: string,
  options: { method?: string; body?: unknown; formData?: FormData; token?: string } = {},
): Promise<DjangoResult<T>> {
  const base = djangoOrigin();
  if (!base) {
    return {
      ok: false,
      status: 503,
      data: { error: 'Le backend Django n’est pas configuré. Ajoutez son adresse dans DJANGO_API_URL.' } as T,
    };
  }
  const headers: Record<string, string> = { accept: 'application/json' };
  // Pour un envoi de fichier (FormData), on laisse fetch écrire lui-même l'en-tête multipart.
  if (options.body !== undefined) headers['content-type'] = 'application/json';
  // Django limite les essais par adresse : on lui transmet celle du visiteur, telle que
  // notre propre proxy l'a notée (dernière valeur), et le protocole d'origine.
  const incoming = await requestHeaders();
  const visitor = incoming.get('x-forwarded-for')?.split(',').pop()?.trim();
  if (visitor) headers['x-forwarded-for'] = visitor;
  if (process.env.NODE_ENV === 'production') headers['x-forwarded-proto'] = 'https';
  if (options.token) headers.authorization = `Bearer ${options.token}`;

  try {
    const res = await fetch(`${base}/api${path}`, {
      method: options.method ?? 'GET',
      headers,
      body: options.formData ?? (options.body !== undefined ? JSON.stringify(options.body) : undefined),
      cache: 'no-store',
      redirect: 'manual',
    });
    const text = await res.text();
    let data: unknown = {};
    try {
      data = text ? JSON.parse(text) : {};
    } catch {
      data = { error: 'Réponse inattendue du backend.' };
    }
    return { ok: res.ok, status: res.status, data: data as T };
  } catch {
    return {
      ok: false,
      status: 502,
      data: { error: 'Le backend Django est temporairement injoignable.' } as T,
    };
  }
}

/** Adresse affichable d'un fichier du backend (le backend peut renvoyer un chemin relatif comme /media/...). */
export function mediaUrl(path?: string | null) {
  if (!path) return null;
  if (/^https?:\/\//i.test(path)) return path;
  // En production, l'adresse interne du backend n'est pas joignable par le navigateur.
  const origin = process.env.DJANGO_PUBLIC_URL?.trim().replace(/\/+$/, '') || djangoOrigin();
  return `${origin}${path.startsWith('/') ? '' : '/'}${path}`;
}
