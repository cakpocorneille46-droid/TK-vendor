'use client';

import { changePasswordAction, saveAccountAction } from '@/app/dashboard/actions';
import type { OperatorProfile } from '@/lib/types';
import { ActionForm } from './ui';

export function AccountForm({ profile }: { profile: OperatorProfile }) {
  return (
    <ActionForm action={saveAccountAction} submit="Enregistrer" keep>{(values) => {
      const v = { first_name: profile.first_name, last_name: profile.last_name, phone: profile.phone, ...values };
      return (
        <>
          <div className="two">
            <label>Prénom<input name="first_name" required autoComplete="given-name" defaultValue={v.first_name} /></label>
            <label>Nom<input name="last_name" required autoComplete="family-name" defaultValue={v.last_name} /></label>
          </div>
          <label>Téléphone<input name="phone" type="tel" required autoComplete="tel" defaultValue={v.phone} /></label>
        </>
      );
    }}</ActionForm>
  );
}

export function PasswordForm() {
  return (
    <ActionForm action={changePasswordAction} submit="Changer le mot de passe">{() => (
      <>
        <label>Mot de passe actuel<input name="old_password" type="password" required autoComplete="current-password" /></label>
        <label>Nouveau mot de passe<input name="new_password" type="password" required minLength={8} autoComplete="new-password" /></label>
      </>
    )}</ActionForm>
  );
}
