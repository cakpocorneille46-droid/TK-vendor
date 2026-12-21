'use client';

import { useActionState } from 'react';
import Link from 'next/link';
import { ArrowRight } from 'lucide-react';
import { loginAction } from '@/app/actions';
import { FormError } from '@/components/portal-layout';
import { SubmitButton } from '@/components/submit-button';
import type { FormState } from '@/lib/types';

export function LoginForm({ defaultEmail }: { defaultEmail: string }) {
  const [state, action] = useActionState<FormState, FormData>(loginAction, {});
  return (
    <>
      {state.error && <FormError>{state.error}</FormError>}
      <form action={action} noValidate>
        <div className="field">
          <label htmlFor="login-email">Adresse e-mail</label>
          <input id="login-email" name="email" data-testid="input-email" type="email" autoComplete="email" required defaultValue={state.values?.email ?? defaultEmail} placeholder="vous@exemple.com" />
        </div>
        <div className="field">
          <label htmlFor="login-password">Mot de passe <Link href="/forgot-password" className="text-link" data-testid="link-forgot-password">Oublié ?</Link></label>
          <input id="login-password" name="password" data-testid="input-password" type="password" autoComplete="current-password" required placeholder="Votre mot de passe" />
        </div>
        <SubmitButton>Se connecter <ArrowRight size={17} /></SubmitButton>
      </form>
      <p className="form-foot">Pas encore de compte ? <Link href="/register" className="text-link" data-testid="link-register">Créer un compte</Link></p>
    </>
  );
}
