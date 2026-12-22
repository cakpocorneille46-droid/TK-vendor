'use client';

import { deletePlanAction, savePlanAction, togglePlanAction } from '@/app/dashboard/actions';
import type { Plan } from '@/lib/types';
import { ActionButton, ActionForm } from './ui';

const UNITS: [number, string][] = [[10080, 'semaines'], [1440, 'jours'], [60, 'heures'], [1, 'minutes']];

function PlanFields({ plan, values, currency }: { plan?: Plan; values: Record<string, string>; currency: string }) {
  const unit = plan ? UNITS.find(([size]) => plan.duration % size === 0)![0] : 60;
  const v = { name: plan?.name, amount: plan && plan.duration / unit, unit, price: plan?.price, ...values };
  return (
    <>
      <label>Nom affiché au client<input name="name" required maxLength={100} defaultValue={v.name} placeholder="1 heure" /></label>
        <label>Durée<span className="dur2"><input name="amount" type="number" min={1} required defaultValue={v.amount} placeholder="1" />
          <select name="unit" aria-label="Unité" defaultValue={v.unit}>{UNITS.map(([size, name]) => <option key={size} value={size}>{name}</option>)}</select></span></label>
        <label>Prix ({currency})<input name="price" type="number" min={1} required defaultValue={v.price} placeholder="200" /></label>
    </>
  );
}

export function NewPlan({ zone, currency }: { zone: string; currency: string }) {
  return <ActionForm action={savePlanAction} hidden={{ zone }} submit="Ajouter le tarif">{(values) => <PlanFields values={values} currency={currency} />}</ActionForm>;
}

export function PlanTools({ zone, plan, currency }: { zone: string; plan: Plan; currency: string }) {
  const hidden = { zone, plan: plan.id };
  return (
    <details><summary>Modifier</summary>
      <ActionForm action={savePlanAction} hidden={hidden} submit="Enregistrer" keep>{(values) => <PlanFields plan={plan} values={values} currency={currency} />}</ActionForm>
      <div className="row">
        <ActionButton action={togglePlanAction} hidden={{ ...hidden, active: String(!plan.is_active) }}>{plan.is_active ? 'Retirer de la vente' : 'Remettre en vente'}</ActionButton>
        <ActionButton action={deletePlanAction} hidden={hidden} className="btn s dg" confirm={`Supprimer le tarif « ${plan.name} » ? Les tickets de cette durée restent dans votre stock, mais ne seront plus en vente.`}>Supprimer</ActionButton>
      </div>
    </details>
  );
}
