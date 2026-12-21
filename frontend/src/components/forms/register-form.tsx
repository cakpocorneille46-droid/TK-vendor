'use client';

import { useActionState } from 'react';
import Link from 'next/link';
import { ArrowRight } from 'lucide-react';
import { registerAction } from '@/app/actions';
import { FormError } from '@/components/portal-layout';
import { SubmitButton } from '@/components/submit-button';
import type { FormState } from '@/lib/types';

export function RegisterForm() {
  const [state, action] = useActionState<FormState, FormData>(registerAction, {});
  return (
    <>
      {state.error && <FormError>{state.error}</FormError>}
      <form action={action} noValidate>
        <div className="field">
          <label htmlFor="register-email">Adresse e-mail</label>
          <input id="register-email" name="email" data-testid="input-email" type="email" autoComplete="email" required defaultValue={state.values?.email} placeholder="vous@exemple.com" />
        </div>
        <div className="field">
          <label htmlFor="register-password">Mot de passe</label>
          <input id="register-password" name="password" data-testid="input-password" type="password" autoComplete="new-password" minLength={8} required placeholder="8 caractères minimum" />
          <span className="field-hint">Choisissez au moins 8 caractères.</span>
        </div>
        <SubmitButton>Créer mon compte <ArrowRight size={17} /></SubmitButton>
      </form>
      <p className="form-foot">Vous avez déjà un compte ? <Link href="/login" className="text-link" data-testid="link-login">Se connecter</Link></p>
    </>
  );
}
