'use client';

import { useActionState } from 'react';
import Link from 'next/link';
import { ArrowLeft, ArrowRight } from 'lucide-react';
import { forgotPasswordAction } from '@/app/actions';
import { FormError, FormSuccess, PortalLayout } from '@/components/portal-layout';
import { SubmitButton } from '@/components/submit-button';
import type { FormState } from '@/lib/types';

export function ForgotPasswordPage({ defaultEmail }: { defaultEmail: string }) {
  const [state, action] = useActionState<FormState, FormData>(forgotPasswordAction, {});
  const stage = state.stage ?? 'request';
  const email = state.values?.email ?? defaultEmail;
  const done = Boolean(state.done);

  return (
    <PortalLayout>
      <div className="form-kicker">Accès au compte</div>
      <h1>{stage === 'request' ? 'Réinitialiser le mot de passe' : 'Choisir un nouveau mot de passe'}</h1>
      <p className="form-intro">
        {stage === 'request'
          ? 'Nous vous enverrons un code à usage unique pour retrouver l’accès à votre compte.'
          : 'Saisissez le code reçu par e-mail et définissez un nouveau mot de passe.'}
      </p>
      {state.error && <FormError>{state.error}</FormError>}
      {state.success && <FormSuccess>{state.success}</FormSuccess>}
      <form action={action} noValidate key={stage}>
        <input type="hidden" name="stage" value={stage} />
        {stage === 'request' ? (
          <>
            <div className="field">
              <label htmlFor="reset-email">Adresse e-mail</label>
              <input id="reset-email" name="email" data-testid="input-email" type="email" autoComplete="email" required defaultValue={email} placeholder="vous@exemple.com" />
            </div>
            <SubmitButton>Recevoir un code <ArrowRight size={17} /></SubmitButton>
          </>
        ) : (
          <>
            <input type="hidden" name="email" value={email} />
            <div className="field">
              <label htmlFor="reset-code">Code reçu</label>
              <input id="reset-code" name="code" data-testid="input-code" inputMode="numeric" maxLength={6} pattern="[0-9]{6}" required placeholder="6 chiffres" />
            </div>
            <div className="field">
              <label htmlFor="new-password">Nouveau mot de passe</label>
              <input id="new-password" name="new_password" data-testid="input-new-password" type="password" autoComplete="new-password" minLength={8} required placeholder="8 caractères minimum" />
            </div>
            <SubmitButton>Enregistrer le nouveau mot de passe <ArrowRight size={17} /></SubmitButton>
          </>
        )}
      </form>
      <p className="form-foot">
        <Link href="/login" className="text-link" data-testid="link-login">
          {done ? 'Aller à la connexion' : <><ArrowLeft size={14} style={{ verticalAlign: 'middle' }} /> Retour à la connexion</>}
        </Link>
      </p>
    </PortalLayout>
  );
}
