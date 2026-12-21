import type { Metadata } from 'next';
import { redirect } from 'next/navigation';
import { FormError, PortalLayout } from '@/components/portal-layout';
import { ProfileForm } from '@/components/forms/profile-form';
import { django } from '@/lib/django';
import { errorMessage } from '@/lib/errors';
import { fetchProfile, requireToken } from '@/lib/session';
import type { Country } from '@/lib/types';

// Accepte une liste simple ou paginée, et les noms de champs FR ou EN.
function normalizeCountries(data: unknown): Country[] {
  const raw = Array.isArray(data) ? data : (data as { results?: unknown[] })?.results ?? [];
  return (raw as Record<string, unknown>[])
    .filter((c) => c && c.id != null)
    .map((c) => ({
      id: Number(c.id),
      code: String(c.code ?? ''),
      nom: String(c.nom ?? c.name ?? c.code ?? c.id),
      devise: String(c.devise ?? c.currency ?? c.currency_code ?? ''),
      langue: String(c.langue ?? c.language ?? ''),
    }));
}

export const metadata: Metadata = { title: 'Profil opérateur' };

export default async function ProfileSetupPage() {
  const token = await requireToken();
  const [profile, countries] = await Promise.all([
    fetchProfile(token),
    django<unknown>('/v1/core/countries/', { token }),
  ]);

  if (!profile.ok || !countries.ok) {
    return (
      <PortalLayout>
        <div className="form-kicker">Connexion</div>
        <h1>Impossible de charger le formulaire</h1>
        <p className="form-intro">Le service n’a pas pu récupérer les informations de profil ou la liste des pays.</p>
        <FormError>{errorMessage(profile.ok ? countries.data : profile.data)}</FormError>
      </PortalLayout>
    );
  }
  if (profile.data.profile_status.is_complete) redirect('/dashboard');

  const p = profile.data.profile;
  return (
    <PortalLayout>
      <div className="form-kicker">Étape 03 · Profil opérateur</div>
      <h1>Faisons connaissance</h1>
      <p className="form-intro">Ces informations permettront de rattacher votre activité WiFi à votre profil opérateur.</p>
      <ProfileForm
        email={profile.data.user.email}
        countries={normalizeCountries(countries.data)}
        defaults={{ prenom: p.prenom ?? '', nom: p.nom ?? '', telephone: p.telephone ?? '', pays: (p.country ?? p.pays) == null ? '' : String(p.country ?? p.pays) }}
      />
    </PortalLayout>
  );
}
