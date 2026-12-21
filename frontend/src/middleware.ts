import { NextResponse, type NextRequest } from 'next/server';
import { ACCESS_COOKIE } from '@/lib/constants';

// Pages réservées aux opérateurs connectés : sans cookie, retour à /login.
export function middleware(request: NextRequest) {
  if (!request.cookies.has(ACCESS_COOKIE)) {
    return NextResponse.redirect(new URL('/login', request.url));
  }
  return NextResponse.next();
}

export const config = { matcher: ['/dashboard/:path*', '/profile/:path*'] };
