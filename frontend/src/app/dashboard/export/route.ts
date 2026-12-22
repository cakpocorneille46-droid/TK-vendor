import { NextResponse, type NextRequest } from 'next/server';
import { cookies } from 'next/headers';
import { ACCESS_COOKIE, ZONE_COOKIE } from '@/lib/constants';
import { djangoOrigin } from '@/lib/django';

// Relaie l'export du backend : le navigateur ne connaît ni son adresse ni le jeton.
export async function GET(request: NextRequest) {
  const jar = await cookies();
  const params = new URLSearchParams();
  for (const key of ['search', 'start', 'end']) {
    const value = request.nextUrl.searchParams.get(key);
    if (value) params.set(key, value);
  }
  const zone = jar.get(ZONE_COOKIE)?.value;
  if (zone) params.set('zone', zone);
  const headers: Record<string, string> = { authorization: `Bearer ${jar.get(ACCESS_COOKIE)?.value ?? ''}` };
  if (process.env.NODE_ENV === 'production') headers['x-forwarded-proto'] = 'https';
  const res = await fetch(`${djangoOrigin()}/api/v1/sales/export/?${params}`, { headers, cache: 'no-store', redirect: 'manual' }).catch(() => null);
  if (!res?.ok) return new NextResponse('L’export a échoué. Revenez en arrière et réessayez.', { status: 502, headers: { 'content-type': 'text/plain; charset=utf-8' } });
  return new NextResponse(res.body, {
    headers: { 'content-type': 'text/csv; charset=utf-8', 'content-disposition': 'attachment; filename="ventes.csv"' },
  });
}
