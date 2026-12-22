import type { Metadata } from 'next';
import { redirect } from 'next/navigation';
import { FormError, PortalLayout } from '@/components/portal-layout';
import { PhotoForm } from '@/components/forms/photo-form';
import { mediaUrl } from '@/lib/django';
import { errorMessage } from '@/lib/errors';
import { fetchProfile, requireToken } from '@/lib/session';

export const metadata: Metadata = { title: 'Photo de profil' };

export default async function ProfilePhotoPage() {
  const token = await requireToken();
  const res = await fetchProfile(token);

  if (!res.ok) {
    return (
      <PortalLayout>
        <div className="form-kicker">Connexion</div>
        <h1>Impossible de charger cette étape</h1>
        <p className="form-intro">Le service n’a pas pu récupérer votre profil.</p>
        <FormError>{errorMessage(res.data)}</FormError>
      </PortalLayout>
    );
  }
  // L'étape photo ne vient qu'après le profil.
  if (!res.data.profile_status.is_complete) redirect('/profile/setup');

  const p = res.data.profile;
  const initials = ((p.first_name?.[0] ?? '') + (p.last_name?.[0] ?? '') || res.data.user.email.slice(0, 2)).toUpperCase();
  return (
    <PortalLayout>
      <div className="form-kicker">Étape 04 · Photo de profil</div>
      <h1>Ajoutez votre photo</h1>
      <p className="form-intro">
        Une photo aide vos clients et notre équipe à vous reconnaître. C’est facultatif : vous pourrez l’ajouter plus tard depuis votre espace.
      </p>
      <PhotoForm initials={initials} currentUrl={mediaUrl(p.photo_url)} />
    </PortalLayout>
  );
}
