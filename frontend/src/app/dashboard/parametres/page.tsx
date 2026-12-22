import type { Metadata } from 'next';
import Link from 'next/link';
import { AccountForm, PasswordForm } from '@/components/dashboard/account-forms';
import { Title } from '@/components/dashboard/title';
import { fetchProfile, requireToken } from '@/lib/session';

export const metadata: Metadata = { title: 'Paramètres' };

export default async function SettingsPage() {
  const res = await fetchProfile(await requireToken());
  if (!res.ok) throw new Error('Profil indisponible');
  return (
    <main className="pg">
      <Title title="Paramètres" text={res.data.user.email} />
      <section className="r2 eq">
        <div className="cd"><div className="hd"><h2>Votre profil</h2><Link className="btn s" href="/profile/photo">Changer la photo</Link></div><AccountForm profile={res.data.profile} /></div>
        <div className="cd"><h2>Mot de passe</h2><PasswordForm /></div>
      </section>
    </main>
  );
}
