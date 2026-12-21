'use client';

import { useActionState, useState } from 'react';
import { useFormStatus } from 'react-dom';
import Link from 'next/link';
import { ArrowLeft, ArrowRight, Mail } from 'lucide-react';
import { verifyAction } from '@/app/actions';
import { FormError, FormSuccess } from '@/components/portal-layout';
import { SubmitButton } from '@/components/submit-button';
import type { FormState } from '@/lib/types';

function ResendButton({ disabled }: { disabled: boolean }) {
  const { pending, data } = useFormStatus();
  const resending = pending && data?.get('intent') === 'resend';
  return (
    <button type="submit" name="intent" value="resend" formNoValidate className="text-link" disabled={disabled || pending} data-testid="button-resend-code">
      {resending ? 'Envoi…' : 'Renvoyer le code'}
    </button>
  );
}

export function VerifyForm({ pendingEmail, emailSent }: { pendingEmail: string; emailSent: boolean | null }) {
  const [state, action] = useActionState<FormState, FormData>(verifyAction, {});
  const [typedEmail, setTypedEmail] = useState('');
  const email = pendingEmail || state.values?.email || typedEmail;

  return (
    <form action={action} noValidate>
      <div className="steps" aria-label="Étape 2 sur 3"><span className="step done" /><span className="step active" /><span className="step" /></div>
      {pendingEmail ? (
        <>
          <input type="hidden" name="email" value={pendingEmail} />
          <div className="profile-summary">
            <span className="summary-icon"><Mail size={18} /></span>
            <div className="summary-copy">
              <strong>{emailSent === false ? 'Compte créé — code à renvoyer' : 'Code envoyé à'}</strong>
              <span data-testid="text-pending-email">{pendingEmail}</span>
            </div>
          </div>
        </>
      ) : (
        <div className="field">
          <label htmlFor="verify-email">Adresse e-mail</label>
          <input id="verify-email" name="email" data-testid="input-email" type="email" autoComplete="email" required value={typedEmail} onChange={(e) => setTypedEmail(e.target.value)} placeholder="vous@exemple.com" />
        </div>
      )}
      {emailSent === false && <FormError>Votre compte est créé, mais l’envoi du code a échoué. Utilisez « Renvoyer le code » pour réessayer.</FormError>}
      {state.error && <FormError>{state.error}</FormError>}
      {state.success && <FormSuccess>{state.success}</FormSuccess>}
      <div className="field">
        <label htmlFor="verify-code">Code de vérification</label>
        <input id="verify-code" name="code" data-testid="input-code" className="otp-input" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} required placeholder="••••••" />
        <span className="field-hint">Le code contient 6 chiffres.</span>
      </div>
      <SubmitButton>Confirmer mon adresse <ArrowRight size={17} /></SubmitButton>
      <p className="form-foot">Vous n’avez rien reçu ? <ResendButton disabled={!email} /></p>
      <p className="form-foot"><Link href="/register" className="text-link" data-testid="link-register-back"><ArrowLeft size={14} style={{ verticalAlign: 'middle' }} /> Modifier l’adresse</Link></p>
    </form>
  );
}
