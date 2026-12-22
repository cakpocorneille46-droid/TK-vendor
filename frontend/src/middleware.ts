import { NextResponse, type NextRequest } from 'next/server';
import { ACCESS_COOKIE, ACCESS_MAX_AGE, REFRESH_COOKIE, REFRESH_MAX_AGE, cookieOptions } from '@/lib/constants';

type Renewed = { access: string; refresh: string } | 'refused' | 'unavailable';

/*
 * Chaque renouvellement annule l'ancien jeton. Plusieurs requêtes simultanées (plusieurs
 * onglets, préchargements) doivent donc partager le même résultat, sinon les suivantes
 * seraient déconnectées. On garde ce résultat quelques secondes en mémoire.
 */
const SHARED_FOR = 30_000;
const renewals = new Map<string, Promise<Renewed>>();

function renew(refresh: string, request: NextRequest) {
  let pending = renewals.get(refresh);
  if (!pending) {
    pending = callDjango(refresh, request);
    renewals.set(refresh, pending);
    setTimeout(() => renewals.delete(refresh), SHARED_FOR);
  }
  return pending;
}

async function callDjango(refresh: string, request: NextRequest): Promise<Renewed> {
  const base = (process.env.DJANGO_API_URL?.trim() || 'http://127.0.0.1:8000').replace(/\/+$/, '');
  const headers: Record<string, string> = { 'content-type': 'application/json' };
  const visitor = request.headers.get('x-forwarded-for')?.split(',').pop()?.trim();
  if (visitor) headers['x-forwarded-for'] = visitor;
  if (process.env.NODE_ENV === 'production') headers['x-forwarded-proto'] = 'https';
  try {
    const res = await fetch(`${base}/api/v1/accounts/auth/token/refresh/`, {
      method: 'POST', headers, body: JSON.stringify({ refresh }), cache: 'no-store', redirect: 'manual',
    });
    if (res.status === 401) return 'refused';
    if (!res.ok) return 'unavailable';
    return (await res.json()) as { access: string; refresh: string };
  } catch {
    return 'unavailable';
  }
}

/** Le jeton est-il encore valable au moins 60 secondes ? Django reste seul à le vérifier vraiment. */
function isFresh(token?: string) {
  try {
    const part = token!.split('.')[1].replace(/-/g, '+').replace(/_/g, '/');
    return (JSON.parse(atob(part)) as { exp: number }).exp * 1000 > Date.now() + 60_000;
  } catch {
    return false;
  }
}

// Pages réservées aux opérateurs connectés. La session est renouvelée sans qu'ils le voient.
export async function middleware(request: NextRequest) {
  if (isFresh(request.cookies.get(ACCESS_COOKIE)?.value)) return NextResponse.next();

  const refresh = request.cookies.get(REFRESH_COOKIE)?.value;
  const result = refresh ? await renew(refresh, request) : 'refused';
  if (result === 'refused') {
    const response = NextResponse.redirect(new URL('/login', request.url), 303);
    response.cookies.delete(ACCESS_COOKIE);
    response.cookies.delete(REFRESH_COOKIE);
    return response;
  }
  // Backend injoignable : on garde la session, la page affichera l'erreur.
  if (result === 'unavailable') return NextResponse.next();

  // Le nouveau jeton sert à la page en cours (requête) et aux suivantes (navigateur).
  request.cookies.set(ACCESS_COOKIE, result.access);
  request.cookies.set(REFRESH_COOKIE, result.refresh);
  const response = NextResponse.next({ request: { headers: new Headers(request.headers) } });
  response.cookies.set(ACCESS_COOKIE, result.access, { ...cookieOptions, maxAge: ACCESS_MAX_AGE });
  response.cookies.set(REFRESH_COOKIE, result.refresh, { ...cookieOptions, maxAge: REFRESH_MAX_AGE });
  return response;
}

export const config = { matcher: ['/dashboard/:path*', '/profile/:path*'] };
