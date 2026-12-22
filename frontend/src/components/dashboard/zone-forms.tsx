'use client';

import { deleteZoneAction, saveZoneAction, toggleZoneAction } from '@/app/dashboard/actions';
import type { Zone } from '@/lib/types';
import { ActionButton, ActionForm, CopyButton } from './ui';

function ZoneFields({ zone, values }: { zone?: Zone; values: Record<string, string> }) {
  const v = { name: zone?.name, city: zone?.city, area: zone?.area, ...values };
  return (
    <>
      <label>Nom<input name="name" required maxLength={100} defaultValue={v.name} placeholder="Akpakpa Wi-Fi" /></label>
      <div className="two">
        <label>Ville<input name="city" required maxLength={100} defaultValue={v.city} placeholder="Cotonou" /></label>
        <label>Quartier<input name="area" required maxLength={100} defaultValue={v.area} placeholder="Akpakpa" /></label>
      </div>
    </>
  );
}

export function NewZone() {
  return <ActionForm action={saveZoneAction} submit="Créer la zone">{(values) => <ZoneFields values={values} />}</ActionForm>;
}

export function ZoneTools({ zone }: { zone: Zone }) {
  const hidden = { zone: zone.public_id };
  const button = `<a href="${zone.purchase_url}" style="display:block;padding:14px;border-radius:8px;background:#185c43;color:#fff;font:700 16px sans-serif;text-align:center;text-decoration:none">Acheter un ticket</a>`;
  return (
    <>
      <div className="row">
        <a className="btn s" href={zone.purchase_url} target="_blank" rel="noopener noreferrer">Voir la page de vente</a>
        <CopyButton value={zone.purchase_url} label="Copier le lien" />
        <CopyButton value={button} label="Copier le bouton" />
        <ActionButton action={toggleZoneAction} hidden={{ ...hidden, active: String(!zone.is_active) }}>{zone.is_active ? 'Fermer la vente' : 'Ouvrir la vente'}</ActionButton>
      </div>
      <details><summary>Modifier ou supprimer</summary>
        <ActionForm action={saveZoneAction} hidden={hidden} submit="Enregistrer">{(values) => <ZoneFields zone={zone} values={values} />}</ActionForm>
        <ActionButton action={deleteZoneAction} hidden={hidden} className="btn s dg"
          confirm={`Supprimer « ${zone.name} », ses tarifs et tous ses tickets ? C’est définitif. L’historique des ventes et votre solde sont conservés.`}>Supprimer cette zone</ActionButton>
      </details>
    </>
  );
}
