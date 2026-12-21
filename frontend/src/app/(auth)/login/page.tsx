import type { Metadata } from 'next';
import { PortalLayout } from '@/components/portal-layout';
import { LoginForm } from '@/components/forms/login-form';
import { getPending } from '@/lib/session';

export const metadata: Metadata = { title: 'Connexion' };

export default async function LoginPage() {
  const { email } = await getPending();
  return (
    <PortalLayout>
      <div className="form-kicker">Bon retour</div>
      <h1>Connectez-vous à votre espace</h1>
      <p className="form-intro">Retrouvez votre parcours opérateur là où vous l’avez laissé.</p>
      <LoginForm defaultEmail={email} />
    </PortalLayout>
  );
}
