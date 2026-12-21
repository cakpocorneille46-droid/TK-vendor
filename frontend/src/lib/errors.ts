/** Transforme une réponse d'erreur Django/DRF en message lisible. */
export function errorMessage(body: unknown, fallback = 'Une erreur est survenue. Réessayez.') {
  if (!body || typeof body !== 'object') return fallback;
  const parts = Object.entries(body as Record<string, unknown>)
    .filter(([key]) => key !== 'ok' && key !== 'status' && key !== 'code' && key !== 'redirect')
    .map(([key, value]) => {
      const text = Array.isArray(value) ? value.join(' ') : typeof value === 'string' ? value : '';
      if (!text) return '';
      return key === 'detail' || key === 'error' || key === 'message' ? text : `${key} : ${text}`;
    })
    .filter(Boolean);
  return parts.length ? parts.join(' — ') : fallback;
}
