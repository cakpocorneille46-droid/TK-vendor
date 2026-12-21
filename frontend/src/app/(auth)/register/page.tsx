import type { Metadata } from 'next';
import { PortalLayout } from '@/components/portal-layout';
import { RegisterForm } from '@/components/forms/register-form';

export const metadata: Metadata = { title: 'Créer un compte' };

export default function RegisterPage() {
  return (
    <PortalLayout>
      <div className="form-kicker">Commencer</div>
      <h1>Créez votre compte opérateur</h1>
      <p className="form-intro">Quelques informations suffisent pour démarrer. Vous confirmerez votre adresse avant de renseigner votre profil.</p>
      <RegisterForm />
    </PortalLayout>
  );
}
