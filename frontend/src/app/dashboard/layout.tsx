import type { ReactNode } from 'react';
import { redirect } from 'next/navigation';
import '@fontsource-variable/inter';
import './dashboard.css';
import { logoutAction } from '@/app/actions';
import { DashboardShell } from '@/components/dashboard/shell';
import { FormError, PortalLayout } from '@/components/portal-layout';
import { load, zoneContext } from '@/lib/dashboard';
import { mediaUrl } from '@/lib/django';
import { errorMessage } from '@/lib/errors';
import { fetchProfile, requireToken } from '@/lib/session';

// Commun à toutes les pages : session, profil complet, zones et notifications.
export default async function DashboardLayout({ children }: { children: ReactNode }) {
  const res = await fetchProfile(await requireToken());
  if (!res.ok) {
    return (
      <PortalLayout>
        <div className="form-kicker">Votre espace</div>
        <h1>Votre espace n’est pas disponible</h1>
        <p className="form-intro">Nous n’avons pas pu charger votre profil. Rechargez la page dans un instant.</p>
        <FormError>{errorMessage(res.data)}</FormError>
        <form action={logoutAction}><button className="primary-button" type="submit" data-testid="button-logout">Se déconnecter</button></form>
      </PortalLayout>
    );
  }
  if (!res.data.profile_status.is_complete) redirect('/profile/setup');

  const [{ zones, zone }, { unread }] = await Promise.all([
    zoneContext(), load<{ unread: number }>('/v1/sales/notifications/unread_count/'),
  ]);
  const { profile, user } = res.data;
  const first = (profile.first_name ?? '').trim();
  const last = (profile.last_name ?? '').trim();
  const short = first ? `${first}${last ? ` ${last[0].toUpperCase()}.` : ''}` : user.email.split('@')[0];
  const initials = ((first[0] ?? '') + (last[0] ?? '') || user.email.slice(0, 2)).toUpperCase();
  return (
    <DashboardShell user={{ short, initials, photoUrl: mediaUrl(profile.photo_url) }} zones={zones} zone={zone} unread={unread} support={process.env.SUPPORT_CONTACT?.trim() ?? ''}>
      {children}
    </DashboardShell>
  );
}
