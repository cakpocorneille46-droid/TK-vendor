import type { Metadata } from 'next';
import { redirect } from 'next/navigation';
import { logoutAction } from '@/app/actions';
import { FormError, PortalLayout } from '@/components/portal-layout';
import { DashboardShell } from '@/components/dashboard/shell';
import { Overview } from '@/components/dashboard/overview';
import { mediaUrl } from '@/lib/django';
import { errorMessage } from '@/lib/errors';
import { fetchProfile, requireToken } from '@/lib/session';

export const metadata: Metadata = { title: 'Espace de gestion' };

export default async function DashboardPage() {
  const token = await requireToken();
  const res = await fetchProfile(token);

  if (!res.ok) {
    return (
      <PortalLayout>
        <div className="form-kicker">Votre espace</div>
        <h1>Votre profil n’est pas disponible</h1>
        <p className="form-intro">Nous n’avons pas pu confirmer votre inscription.</p>
        <FormError>{errorMessage(res.data)}</FormError>
        <form action={logoutAction}>
          <button className="primary-button" type="submit" data-testid="button-logout">Se déconnecter</button>
        </form>
      </PortalLayout>
    );
  }
  if (!res.data.profile_status.is_complete) redirect('/profile/setup');

  const { profile, user } = res.data;
  const prenom = (profile.prenom ?? '').trim();
  const nom = (profile.nom ?? '').trim();
  const short = prenom ? `${prenom}${nom ? ` ${nom[0].toUpperCase()}.` : ''}` : user.email.split('@')[0];
  const initials = ((prenom[0] ?? '') + (nom[0] ?? '') || user.email.slice(0, 2)).toUpperCase();

  return (
    <DashboardShell user={{ name: [prenom, nom].filter(Boolean).join(' '), short, initials, photoUrl: mediaUrl(profile.photo_url) }}>
      <Overview holder={short} />
    </DashboardShell>
  );
}
