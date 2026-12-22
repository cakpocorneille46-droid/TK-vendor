import type { Metadata } from 'next';
import Link from 'next/link';
import { NewPlan, PlanTools } from '@/components/dashboard/plan-forms';
import { Title } from '@/components/dashboard/title';
import { load, loadBalance, requireZone } from '@/lib/dashboard';
import { currencyLabel, duration, money, number } from '@/lib/format';
import type { Plan, StockLine } from '@/lib/types';

export const metadata: Metadata = { title: 'Tarifs' };

export default async function PlansPage() {
  const zone = await requireZone();
  const [plans, stock, balance] = await Promise.all([
    load<Plan[]>(`/v1/catalog/zones/${zone.public_id}/plans/`), load<StockLine[]>(`/v1/catalog/zones/${zone.public_id}/stock/`), loadBalance(),
  ]);
  const orphans = stock.filter((l) => l.without_plan && l.available > 0);
  const rate = Number(balance.commission_rate);
  return (
    <main className="pg">
      <Title title="Tarifs" text={zone.name} />
      {orphans.length > 0 && (
        <p className="warn"><span><b>Des tickets ne sont pas en vente</b> car aucun tarif ne correspond à leur durée : {orphans.map((l) => `${number(l.available)} de ${duration(l.duration)}`).join(', ')}. Ajoutez le tarif manquant.</span></p>
      )}
      <section className="r2">
        <div className="cd">
          <h2>Vos tarifs</h2>
          {plans.length ? plans.map((plan) => (
            <div className="it" key={plan.id}>
              <div className="hd">
                <div className="t"><b>{plan.name}</b><span>{duration(plan.duration)} · votre part {money(plan.price - Math.round((plan.price * rate) / 100), balance.currency)}</span></div>
                <div className="end"><b>{money(plan.price, balance.currency)}</b><span className={`sx${!plan.is_active ? ' n' : plan.stock ? '' : ' w'}`}>{!plan.is_active ? 'Hors vente' : plan.stock ? `${number(plan.stock)} en stock` : 'Épuisé'}</span></div>
              </div>
              <PlanTools key={`${plan.name}${plan.price}${plan.duration}`} zone={zone.public_id} plan={plan} currency={currencyLabel(balance.currency)} />
            </div>
          )) : <p className="empty">Aucun tarif. Ajoutez le premier, puis <Link href="/dashboard/tickets">importez vos tickets</Link>.</p>}
        </div>
        <div className="cd"><h2>Ajouter un tarif</h2><NewPlan zone={zone.public_id} currency={currencyLabel(balance.currency)} /></div>
      </section>
    </main>
  );
}
