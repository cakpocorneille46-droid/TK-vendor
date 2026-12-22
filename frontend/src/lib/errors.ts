const MESSAGE_KEYS = ['detail', 'error', 'message', 'non_field_errors'];
const FIELD_LABELS: Record<string, string> = {
  first_name: 'Prénom', last_name: 'Nom', phone: 'Téléphone', country: 'Pays', photo: 'Photo',
  email: 'E-mail', password: 'Mot de passe', new_password: 'Nouveau mot de passe', old_password: 'Mot de passe actuel',
  name: 'Nom', city: 'Ville', area: 'Quartier', duration: 'Durée', price: 'Prix', code: 'Code',
  username: 'Identifiant', file: 'Fichier', amount: 'Montant', network: 'Réseau',
};

/** Nom lisible d'un champ de l'API. */
export const fieldLabel = (key: string) => FIELD_LABELS[key] ?? key;

/** Transforme une réponse d'erreur Django/DRF en message lisible. */
export function errorMessage(body: unknown, fallback = 'Une erreur est survenue. Réessayez.') {
  if (!body || typeof body !== 'object') return fallback;
  const parts = Object.entries(body as Record<string, unknown>)
    .filter(([key, value]) => key !== 'ok' && key !== 'status' && !(key === 'code' && typeof value === 'string') && key !== 'redirect')
    .map(([key, value]) => {
      const text = Array.isArray(value) ? value.join(' ') : typeof value === 'string' ? value : '';
      if (!text) return '';
      return MESSAGE_KEYS.includes(key) ? text : `${fieldLabel(key)} : ${text}`;
    })
    .filter(Boolean);
  return parts.length ? parts.join(' — ') : fallback;
}
