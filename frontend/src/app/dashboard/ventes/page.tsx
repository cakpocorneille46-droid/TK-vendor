import type { Metadata } from 'next';
import { Pager } from '@/components/dashboard/pager';
import { SalesRows } from '@/components/dashboard/sales-rows';
import { Title } from '@/components/dashboard/title';
import { load, one, pageNumber, query, zoneContext, type SearchParams } from '@/lib/dashboard';
import { dateTime, number } from '@/lib/format';
import type { Page, Sale, WaitingOrder } from '@/lib/types';

export const metadata: Metadata = { title: 'Ventes' };
const DATE = /^\d{4}-\d{2}-\d{2}$/;

export default async function SalesPage({ searchParams }: { searchParams: SearchParams }) {
  const raw = await searchParams;
  const page = pageNumber(raw.page);
  const filters = {
    search: one(raw.search).slice(0, 50),
    start: DATE.test(one(raw.start)) ? one(raw.start) : '',
    end: DATE.test(one(raw.end)) ? one(raw.end) : '',
  };
  const { zone } = await zoneContext();
  const [sales, waiting] = await Promise.all([
    load<Page<Sale>>(`/v1/sales/${query({ ...filters, zone: zone?.public_id, page })}`),
    load<WaitingOrder[]>('/v1/sales/waiting/'),
  ]);
  return (
    <main className="pg">
      <Title title="Ventes" text={`${number(sales.count)} vente${sales.count > 1 ? 's' : ''} · ${zone?.name ?? 'Toutes les zones'}`}>
        <a className="btn" href={`/dashboard/export${query(filters)}`} download>Exporter (CSV)</a>
      </Title>
      {waiting.length > 0 && (
        <section className="cd">
          <h2>Payés, en attente d’un ticket</h2>
          <p className="mu">Ajoutez des tickets de la bonne durée : la livraison se fera toute seule en une minute.</p>
          <div className="sv"><table className="tx"><thead><tr><th>Référence</th><th>Payé le</th><th>Zone</th><th>Tarif</th><th>Client</th></tr></thead>
            <tbody>{waiting.map((o) => <tr key={o.public_ref}><td className="mono">{o.public_ref}</td><td className="mu">{dateTime(o.paid_at)}</td><td>{o.zone_name}</td><td>{o.plan_name}</td><td>{o.customer_phone}</td></tr>)}</tbody></table></div>
        </section>
      )}
      <section className="cd">
        <form className="flt">
          <label>Référence<input name="search" defaultValue={filters.search} placeholder="Ex. K7MP…" /></label>
          <label>Du<input type="date" name="start" defaultValue={filters.start} /></label>
          <label>Au<input type="date" name="end" defaultValue={filters.end} /></label>
          <button className="btn">Filtrer</button>
        </form>
        {sales.results.length ? <SalesRows sales={sales.results} /> : <p className="empty">Aucune vente ne correspond.</p>}
        <Pager path="/dashboard/ventes" page={page} size={25} count={sales.count} params={filters} />
      </section>
    </main>
  );
}
