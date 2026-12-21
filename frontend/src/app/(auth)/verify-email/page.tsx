import type { Metadata } from 'next';
import { PortalLayout } from '@/components/portal-layout';
import { VerifyForm } from '@/components/forms/verify-form';
import { getPending } from '@/lib/session';

export const metadata: Metadata = { title: 'Vérifier mon adresse' };

export default async function VerifyEmailPage() {
  const { email, emailSent } = await getPending();
  return (
    <PortalLayout>
      <div className="form-kicker">Étape 02 · Vérification</div>
      <h1>Vérifiez votre adresse</h1>
      <p className="form-intro">Saisissez le code à six chiffres envoyé par e-mail pour sécuriser votre compte.</p>
      <VerifyForm pendingEmail={email} emailSent={emailSent} />
    </PortalLayout>
  );
}
