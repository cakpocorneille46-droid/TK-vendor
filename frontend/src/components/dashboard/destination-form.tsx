'use client';

import { saveDestinationAction } from '@/app/dashboard/actions';
import { networkName } from '@/lib/format';
import type { Balance } from '@/lib/types';
import { ActionForm } from './ui';

export function DestinationForm({ balance }: { balance: Balance }) {
  return (
    <ActionForm action={saveDestinationAction} submit="Enregistrer ce compte">{(v) => (
      <>
        <label>Réseau<select name="network" defaultValue={v.network ?? balance.destination?.network}>{balance.networks.map((n) => <option key={n} value={n}>{networkName(n)}</option>)}</select></label>
        <label>Numéro Mobile Money<input name="phone" type="tel" required defaultValue={v.phone} placeholder="01 90 00 00 00" /></label>
        <label>Votre mot de passe Ticket+<input name="password" type="password" required autoComplete="current-password" /></label>
      </>
    )}</ActionForm>
  );
}
