'use client';

import { useActionState } from 'react';
import { ArrowRight, Check, MapPin, UserRound } from 'lucide-react';
import { logoutAction, updateProfileAction } from '@/app/actions';
import { FormError } from '@/components/portal-layout';
import { SubmitButton } from '@/components/submit-button';
import type { Country, FormState } from '@/lib/types';

type Defaults = { first_name: string; last_name: string; phone: string; country: string };

export function ProfileForm({ email, countries, defaults }: { email: string; countries: Country[]; defaults: Defaults }) {
  const [state, action] = useActionState<FormState, FormData>(updateProfileAction, {});
  const v = { ...defaults, ...state.values };
  return (
    <>
      <div className="steps" aria-label="Étape 3 sur 4"><span className="step done" /><span className="step done" /><span className="step active" /><span className="step" /></div>
      <div className="profile-summary">
        <span className="summary-icon"><UserRound size={18} /></span>
        <div className="summary-copy"><strong>Votre compte est vérifié</strong><span>{email}</span></div>
        <span style={{ color: '#397548', marginLeft: 'auto' }}><Check size={18} /></span>
      </div>
      {state.error && <FormError>{state.error}</FormError>}
      <form action={action} noValidate>
        <div className="field"><label htmlFor="profile-prenom">Prénom</label><input id="profile-prenom" name="first_name" data-testid="input-prenom" autoComplete="given-name" required defaultValue={v.first_name} placeholder="Votre prénom" /></div>
        <div className="field"><label htmlFor="profile-nom">Nom</label><input id="profile-nom" name="last_name" data-testid="input-nom" autoComplete="family-name" required defaultValue={v.last_name} placeholder="Votre nom" /></div>
        <div className="field"><label htmlFor="profile-telephone">Téléphone</label><input id="profile-telephone" name="phone" data-testid="input-telephone" type="tel" autoComplete="tel" required defaultValue={v.phone} placeholder="+229 01 00 00 00 00" /><span className="field-hint">Indiquez un numéro joignable pour votre activité.</span></div>
        <div className="field">
          <label htmlFor="profile-pays"><span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}><MapPin size={14} /> Pays d’activité</span></label>
          <select id="profile-pays" name="country" data-testid="select-pays" required defaultValue={v.country}>
            <option value="">Choisir un pays</option>
            {countries.map((c) => <option key={c.id} value={String(c.id)}>{`${c.name} · ${c.currency}`}</option>)}
          </select>
          {countries.length === 0 && <span className="field-hint">Aucun pays disponible pour le moment.</span>}
        </div>
        <SubmitButton>Enregistrer mon profil <ArrowRight size={17} /></SubmitButton>
      </form>
      <form action={logoutAction}>
        <p className="form-foot"><button type="submit" className="text-link" data-testid="link-logout">Se déconnecter</button></p>
      </form>
    </>
  );
}
