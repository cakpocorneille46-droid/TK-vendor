export const ACCESS_COOKIE = 'wifi_access';
export const REFRESH_COOKIE = 'wifi_refresh';
export const PENDING_COOKIE = 'wifi_pending';
export const ZONE_COOKIE = 'wifi_zone';

export const ACCESS_MAX_AGE = 60 * 15;
export const REFRESH_MAX_AGE = 60 * 60 * 24 * 7; // comme REFRESH_TOKEN_LIFETIME côté Django

export const cookieOptions = {
  httpOnly: true,
  sameSite: 'lax' as const,
  secure: process.env.NODE_ENV === 'production',
  path: '/',
};
