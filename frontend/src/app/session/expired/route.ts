import { NextResponse, type NextRequest } from 'next/server';
import { ACCESS_COOKIE, PENDING_COOKIE, REFRESH_COOKIE } from '@/lib/constants';

// Session refusée par Django (401) : on supprime les cookies puis retour à la connexion.
export function GET(request: NextRequest) {
  const response = NextResponse.redirect(new URL('/login', request.url));
  for (const name of [ACCESS_COOKIE, REFRESH_COOKIE, PENDING_COOKIE]) response.cookies.delete(name);
  return response;
}
