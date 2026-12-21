import type { Metadata } from 'next';
import { ForgotPasswordPage } from '@/components/forms/forgot-form';
import { getPending } from '@/lib/session';

export const metadata: Metadata = { title: 'Mot de passe oublié' };

export default async function Page() {
  const { email } = await getPending();
  return <ForgotPasswordPage defaultEmail={email} />;
}
